"""SMTP session state machine (RFC 5321).

Handles the full command dialogue for a single inbound SMTP connection:
EHLO/HELO, STARTTLS, MAIL FROM, RCPT TO, DATA, RSET, NOOP, VRFY, QUIT.

The session progresses through a strict state machine
(CONNECTED -> GREETED -> MAIL -> RCPT -> DATA) and publishes accepted
messages to the Kafka ``mail.inbound`` topic.
"""

from __future__ import annotations

import asyncio
import base64
import enum
import logging
import re
import ssl
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import redis.asyncio as aioredis
from aiokafka import AIOKafkaProducer
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mail_common.kafka import publish
from mail_common.schemas.message import MessageEnvelope
from smtp_inbound.pipelining import PipelineBuffer
from smtp_inbound.recipient import ResolvedRecipient, resolve_recipient

if TYPE_CHECKING:
    from smtp_inbound.main import SmtpInboundConfig

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Address parsing
# ---------------------------------------------------------------------------

# Matches <addr> or addr in MAIL FROM / RCPT TO parameters
_ADDR_RE = re.compile(r"<([^>]*)>|(\S+)")

# Matches optional SIZE=nnn parameter in MAIL FROM
_SIZE_PARAM_RE = re.compile(r"\bSIZE=(\d+)", re.IGNORECASE)


def _parse_address(argument: str) -> str | None:
    """Extract a bare email address from an SMTP command argument.

    Handles both ``<user@example.com>`` and ``user@example.com`` forms.
    Returns ``None`` on parse failure.
    """
    m = _ADDR_RE.search(argument)
    if not m:
        return None
    addr = m.group(1) if m.group(1) is not None else m.group(2)
    return addr.strip() if addr else ""


def _validate_address_syntax(address: str) -> bool:
    """Minimal RFC 5321 address syntax check.

    Allows the null sender (``<>`` = empty string) for bounce messages.
    """
    if address == "":
        return True  # null sender (bounces)
    return "@" in address and len(address) <= 256


# ---------------------------------------------------------------------------
# Session state enum
# ---------------------------------------------------------------------------


class SessionState(enum.Enum):
    """SMTP session state machine states."""

    CONNECTED = "CONNECTED"
    GREETED = "GREETED"
    MAIL = "MAIL"
    RCPT = "RCPT"
    DATA = "DATA"


# Commands that must NOT be pipelined (RFC 2920 §3.1)
NON_PIPELINEABLE = frozenset({"EHLO", "HELO", "DATA", "STARTTLS", "QUIT", "NOOP"})


class SmtpInboundSession:
    """State machine for a single SMTP inbound connection.

    Created by :class:`SmtpServer` per accepted TCP connection.
    """

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        session_id: str,
        config: SmtpInboundConfig,
        kafka_producer: AIOKafkaProducer,
        session_factory: async_sessionmaker[AsyncSession],
        redis: aioredis.Redis,
        ssl_context: ssl.SSLContext | None = None,
    ) -> None:
        self._reader = reader
        self._writer = writer
        self.session_id = session_id
        self._config = config
        self._kafka_producer = kafka_producer
        self._session_factory = session_factory
        self._redis = redis
        self._ssl_context = ssl_context

        self._state = SessionState.CONNECTED
        self._peer = writer.get_extra_info("peername")
        self._tls_active = False
        self._closed = False

        # Transaction state (reset on RSET / new MAIL FROM)
        self._helo_domain: str = ""
        self._mail_from: str | None = None
        self._rcpt_to: list[ResolvedRecipient] = []
        self._declared_size: int = 0

        self._pipeline = PipelineBuffer()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def run(self) -> None:
        """Send the banner and process commands until QUIT or disconnect."""
        await self._send(f"220 {self._config.mail_hostname} ESMTP")

        while not self._closed:
            line = await self._read_line()
            if line is None:
                break  # client disconnected

            # Pipeline: may contain multiple commands separated by CRLF
            commands = self._pipeline.split_commands(line)
            responses: list[str] = []

            for cmd_line in commands:
                verb, argument = self._parse_command(cmd_line)
                response = await self._dispatch(verb, argument)
                if response is not None:
                    responses.append(response)

                # Flush on non-pipelineable commands
                if verb.upper() in NON_PIPELINEABLE and responses:
                    await self._send_many(responses)
                    responses = []

            # Flush any remaining pipelined responses
            if responses:
                await self._send_many(responses)

    async def close(self) -> None:
        """Close the underlying transport if still open."""
        if self._closed:
            return
        self._closed = True
        try:
            if not self._writer.is_closing():
                self._writer.close()
                await self._writer.wait_closed()
        except (ConnectionError, OSError):
            pass

    # ------------------------------------------------------------------
    # Command dispatch
    # ------------------------------------------------------------------

    async def _dispatch(self, verb: str, argument: str) -> str | None:
        """Dispatch an SMTP command verb to its handler.

        Returns the response line(s) as a string, or ``None`` if the
        handler wrote directly (e.g. DATA).
        """
        handler = {
            "EHLO": self._handle_ehlo,
            "HELO": self._handle_helo,
            "STARTTLS": self._handle_starttls,
            "MAIL": self._handle_mail,
            "RCPT": self._handle_rcpt,
            "DATA": self._handle_data,
            "RSET": self._handle_rset,
            "NOOP": self._handle_noop,
            "QUIT": self._handle_quit,
            "VRFY": self._handle_vrfy,
        }.get(verb.upper())

        if handler is None:
            return "500 5.5.1 Unrecognized command"

        return await handler(argument)

    # ------------------------------------------------------------------
    # EHLO / HELO
    # ------------------------------------------------------------------

    async def _handle_ehlo(self, argument: str) -> str:
        if not argument:
            return "501 5.5.4 EHLO requires a domain argument"

        self._helo_domain = argument
        self._reset_transaction()
        self._state = SessionState.GREETED

        hostname = self._config.mail_hostname
        lines = [
            f"250-{hostname} Hello {argument}",
            f"250-SIZE {self._config.smtp_max_message_size}",
            "250-8BITMIME",
            "250-ENHANCEDSTATUSCODES",
            "250-PIPELINING",
        ]

        if self._ssl_context is not None and not self._tls_active:
            lines.append("250-STARTTLS")

        lines.append("250 OK")
        return "\r\n".join(lines)

    async def _handle_helo(self, argument: str) -> str:
        if not argument:
            return "501 5.5.4 HELO requires a domain argument"

        self._helo_domain = argument
        self._reset_transaction()
        self._state = SessionState.GREETED

        return f"250 {self._config.mail_hostname} Hello {argument}"

    # ------------------------------------------------------------------
    # STARTTLS
    # ------------------------------------------------------------------

    async def _handle_starttls(self, _argument: str) -> str | None:
        if self._tls_active:
            return "503 5.5.1 TLS already active"
        if self._ssl_context is None:
            return "454 4.7.0 TLS not available"
        if self._state == SessionState.CONNECTED:
            return "503 5.5.1 Send EHLO/HELO first"

        # Send ready response before upgrading
        await self._send("220 2.0.0 Ready to start TLS")

        # Perform the TLS handshake
        try:
            transport = self._writer.transport
            protocol = transport.get_protocol()  # type: ignore[union-attr]

            loop = asyncio.get_running_loop()
            new_transport = await loop.start_tls(
                transport,  # type: ignore[arg-type]
                protocol,
                self._ssl_context,
                server_side=True,
            )

            # Replace reader/writer with the TLS-wrapped transport
            self._writer._transport = new_transport  # type: ignore[attr-defined]
            self._tls_active = True

            # RFC 3207: reset state after STARTTLS — client must re-issue EHLO
            self._state = SessionState.CONNECTED
            self._reset_transaction()
            self._helo_domain = ""

            logger.info(
                "STARTTLS upgrade complete",
                extra={"session_id": self.session_id},
            )
        except (ssl.SSLError, ConnectionError, OSError) as exc:
            logger.warning(
                "STARTTLS handshake failed: %s",
                exc,
                extra={"session_id": self.session_id},
            )
            self._closed = True

        return None  # response already sent

    # ------------------------------------------------------------------
    # MAIL FROM
    # ------------------------------------------------------------------

    async def _handle_mail(self, argument: str) -> str:
        if self._state == SessionState.CONNECTED:
            return "503 5.5.1 Send EHLO/HELO first"

        # Ensure we're parsing MAIL FROM:
        upper = argument.upper()
        if not upper.startswith("FROM:"):
            return "501 5.5.4 Syntax: MAIL FROM:<address>"

        rest = argument[5:].strip()
        address = _parse_address(rest)
        if address is None:
            return "501 5.5.4 Syntax: MAIL FROM:<address>"

        if not _validate_address_syntax(address):
            return "501 5.1.7 Bad sender address syntax"

        # Already in a transaction?
        if self._mail_from is not None:
            return "503 5.5.1 Nested MAIL command"

        # Check SIZE parameter
        size_match = _SIZE_PARAM_RE.search(rest)
        if size_match:
            declared = int(size_match.group(1))
            if declared > self._config.smtp_max_message_size:
                return f"552 5.3.4 Message too large; limit is {self._config.smtp_max_message_size}"
            self._declared_size = declared

        self._mail_from = address
        self._state = SessionState.MAIL

        logger.debug(
            "MAIL FROM:<%s>",
            address,
            extra={"session_id": self.session_id},
        )
        return f"250 2.1.0 Sender <{address}> OK"

    # ------------------------------------------------------------------
    # RCPT TO
    # ------------------------------------------------------------------

    async def _handle_rcpt(self, argument: str) -> str:
        if self._state not in (SessionState.MAIL, SessionState.RCPT):
            return "503 5.5.1 Send MAIL FROM first"

        upper = argument.upper()
        if not upper.startswith("TO:"):
            return "501 5.5.4 Syntax: RCPT TO:<address>"

        rest = argument[3:].strip()
        address = _parse_address(rest)
        if address is None or not _validate_address_syntax(address):
            return "501 5.1.3 Bad recipient address syntax"

        # Max recipients check
        if len(self._rcpt_to) >= self._config.smtp_max_recipients:
            return "452 4.5.3 Too many recipients"

        # Resolve recipient: mailbox, alias, or catch-all
        resolved = await self._resolve_rcpt(address)
        if resolved is None:
            return f"550 5.1.1 Recipient <{address}> not found — relay denied"

        self._rcpt_to.append(resolved)
        self._state = SessionState.RCPT

        logger.debug(
            "RCPT TO:<%s> resolved to mailbox %s",
            address,
            resolved.mailbox_id,
            extra={"session_id": self.session_id},
        )
        return f"250 2.1.5 Recipient <{address}> OK"

    async def _resolve_rcpt(self, address: str) -> ResolvedRecipient | None:
        """Look up a recipient via DB / cache."""
        async with self._session_factory() as db_session:
            return await resolve_recipient(
                address=address,
                db_session=db_session,
                redis=self._redis,
            )

    # ------------------------------------------------------------------
    # DATA
    # ------------------------------------------------------------------

    async def _handle_data(self, _argument: str) -> str | None:
        if self._state != SessionState.RCPT:
            return "503 5.5.1 Send RCPT TO first"

        await self._send("354 Start mail input; end with <CRLF>.<CRLF>")

        # Read message body
        body_lines: list[bytes] = []
        total_size = 0
        max_size = self._config.smtp_max_message_size

        while True:
            raw_line = await self._read_raw_line()
            if raw_line is None:
                # Client disconnected during DATA
                self._closed = True
                return None

            # SMTP Smuggling prevention: reject bare LF (no preceding CR)
            # A conforming line ends with \r\n. If we find \n without \r
            # anywhere in the raw data (other than the trailing \r\n), reject.
            stripped = raw_line.rstrip(b"\r\n")
            if b"\n" in stripped:
                await self._send(
                    "500 5.5.2 Syntax error: bare LF detected (SMTP smuggling rejected)"
                )
                self._reset_transaction()
                self._state = SessionState.GREETED
                return None

            # End of data marker
            if raw_line == b".\r\n":
                break

            # Dot-unstuffing (RFC 5321 §4.5.2)
            if raw_line.startswith(b".."):
                raw_line = raw_line[1:]

            total_size += len(raw_line)
            if total_size > max_size:
                # Consume remaining data before responding with error
                await self._discard_until_dot()
                self._reset_transaction()
                self._state = SessionState.GREETED
                return f"552 5.3.4 Message too large; limit is {max_size}"

            body_lines.append(raw_line)

        raw_message = b"".join(body_lines)
        message_id = uuid.uuid4().hex

        # Build envelope and publish to Kafka
        envelope = MessageEnvelope(
            sender=self._mail_from or "",
            recipients=[
                {
                    "address": r.address,
                    "mailbox_id": str(r.mailbox_id),
                    "folder": "INBOX",
                }
                for r in self._rcpt_to
            ],
            sender_ip=self._peer[0] if self._peer else "",
            helo_domain=self._helo_domain,
        )

        kafka_payload = {
            "message_id": message_id,
            "envelope": envelope.model_dump(),
            "raw": base64.b64encode(raw_message).decode("ascii"),
            "size": len(raw_message),
            "received_at": datetime.now(UTC).isoformat(),
        }

        # Use the first recipient's domain as partition key
        partition_key = self._rcpt_to[0].domain if self._rcpt_to else "unknown"

        try:
            await publish(
                self._kafka_producer,
                "mail.inbound",
                key=partition_key,
                data=kafka_payload,
            )
        except Exception:
            logger.exception(
                "Failed to publish to Kafka",
                extra={"session_id": self.session_id, "message_id": message_id},
            )
            self._reset_transaction()
            self._state = SessionState.GREETED
            return "451 4.3.0 Temporary internal error — try again later"

        logger.info(
            "Message queued: id=%s from=<%s> rcpt_count=%d size=%d",
            message_id,
            self._mail_from,
            len(self._rcpt_to),
            len(raw_message),
            extra={"session_id": self.session_id, "message_id": message_id},
        )

        self._reset_transaction()
        self._state = SessionState.GREETED

        return f"250 2.0.0 OK queued as {message_id}"

    async def _discard_until_dot(self) -> None:
        """Read and discard DATA lines until the final dot terminator."""
        while True:
            raw = await self._read_raw_line()
            if raw is None or raw == b".\r\n":
                break

    # ------------------------------------------------------------------
    # RSET / NOOP / QUIT / VRFY
    # ------------------------------------------------------------------

    async def _handle_rset(self, _argument: str) -> str:
        self._reset_transaction()
        if self._state not in (SessionState.CONNECTED,):
            self._state = SessionState.GREETED
        return "250 2.0.0 OK"

    async def _handle_noop(self, _argument: str) -> str:
        return "250 2.0.0 OK"

    async def _handle_quit(self, _argument: str) -> str | None:
        await self._send(f"221 2.0.0 {self._config.mail_hostname} closing connection")
        self._closed = True
        return None

    async def _handle_vrfy(self, _argument: str) -> str:
        # Disabled for security (information disclosure)
        return "252 2.5.2 Cannot verify user; try RCPT TO"

    # ------------------------------------------------------------------
    # Transaction state
    # ------------------------------------------------------------------

    def _reset_transaction(self) -> None:
        """Clear envelope state (sender, recipients, declared size)."""
        self._mail_from = None
        self._rcpt_to = []
        self._declared_size = 0

    # ------------------------------------------------------------------
    # I/O helpers
    # ------------------------------------------------------------------

    async def _send(self, line: str) -> None:
        """Send a single response line terminated with CRLF."""
        if self._closed:
            return
        self._writer.write(f"{line}\r\n".encode())
        await self._writer.drain()

    async def _send_many(self, lines: list[str]) -> None:
        """Send multiple response lines in a single write."""
        if self._closed or not lines:
            return
        payload = "".join(f"{line}\r\n" for line in lines)
        self._writer.write(payload.encode())
        await self._writer.drain()

    async def _read_line(self) -> str | None:
        """Read a single CRLF-terminated line from the client.

        Returns ``None`` on EOF / disconnect.
        """
        try:
            data = await self._reader.readline()
        except (ConnectionError, OSError):
            return None

        if not data:
            return None

        return data.decode("utf-8", errors="replace").rstrip("\r\n")

    async def _read_raw_line(self) -> bytes | None:
        """Read a raw CRLF-terminated line (for DATA phase).

        Returns ``None`` on EOF / disconnect.
        """
        try:
            data = await self._reader.readline()
        except (ConnectionError, OSError):
            return None

        if not data:
            return None

        return data

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_command(line: str) -> tuple[str, str]:
        """Split a command line into (verb, argument).

        Example: ``"MAIL FROM:<a@b.com> SIZE=1024"`` -> ``("MAIL", "FROM:<a@b.com> SIZE=1024")``
        """
        parts = line.split(None, 1)
        if not parts:
            return ("", "")
        verb = parts[0].upper()
        argument = parts[1] if len(parts) > 1 else ""
        return (verb, argument)
