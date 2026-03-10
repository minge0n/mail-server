"""Authenticated SMTP session state machine for outbound submission.

Handles the full command dialogue for a single submission connection:
EHLO/HELO, STARTTLS, AUTH (PLAIN/LOGIN), MAIL FROM, RCPT TO, DATA,
RSET, NOOP, QUIT.

State machine:
- Port 587: CONNECTED → GREETED → TLS_ESTABLISHED → GREETED_TLS → AUTHENTICATED
- Port 465: CONNECTED → GREETED_TLS → AUTHENTICATED
- After AUTH: AUTHENTICATED → MAIL → RCPT → DATA → AUTHENTICATED (loop)

AUTH is mandatory before MAIL FROM. MAIL FROM requires RBAC ``mail:send``
permission on the sender mailbox.
"""

from __future__ import annotations

import asyncio
import base64
import enum
import logging
import re
import ssl
import uuid
from typing import TYPE_CHECKING, Any

import redis.asyncio as aioredis
from aiokafka import AIOKafkaProducer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mail_common.models.domain import Domain
from mail_common.models.message import Message, MessageDirection, MessageStatus
from mail_common.models.queue import OutboundMessage, OutboundStatus
from mail_common.rate_limiter import (
    RateLimiter,
    SMTP_CONNECTION_LIMIT,
    SMTP_CONNECTION_WINDOW,
    SMTP_MAILBOX_MESSAGE_LIMIT,
    SMTP_MAILBOX_MESSAGE_WINDOW,
    SMTP_USER_MESSAGE_LIMIT,
    SMTP_USER_MESSAGE_WINDOW,
    _smtp_ip_connections_key,
    _smtp_mailbox_messages_key,
    _smtp_user_messages_key,
)

if TYPE_CHECKING:
    from smtp_outbound.main import SmtpOutboundConfig

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Address parsing
# ---------------------------------------------------------------------------

_ADDR_RE = re.compile(r"<([^>]*)>|(\S+)")
_SIZE_PARAM_RE = re.compile(r"\bSIZE=(\d+)", re.IGNORECASE)


def _parse_address(argument: str) -> str | None:
    """Extract a bare email address from an SMTP command argument."""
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
# Session state
# ---------------------------------------------------------------------------


class SessionState(enum.Enum):
    """SMTP submission session states."""

    CONNECTED = "CONNECTED"
    GREETED = "GREETED"
    TLS_ESTABLISHED = "TLS_ESTABLISHED"
    GREETED_TLS = "GREETED_TLS"
    AUTHENTICATED = "AUTHENTICATED"
    MAIL = "MAIL"
    RCPT = "RCPT"
    DATA = "DATA"


# Commands that must NOT be pipelined (RFC 2920 §3.1)
NON_PIPELINEABLE = frozenset({"EHLO", "HELO", "DATA", "STARTTLS", "QUIT", "NOOP", "AUTH"})


class SmtpOutboundSession:
    """State machine for a single SMTP submission connection.

    Requires TLS (via STARTTLS on 587, or implicit on 465) and AUTH
    before accepting mail for outbound delivery.
    """

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        session_id: str,
        config: SmtpOutboundConfig,
        kafka_producer: AIOKafkaProducer,
        session_factory: async_sessionmaker[AsyncSession],
        redis: aioredis.Redis,
        ssl_context: ssl.SSLContext | None = None,
        *,
        implicit_tls: bool = False,
        rate_limiter: RateLimiter | None = None,
    ) -> None:
        self._reader = reader
        self._writer = writer
        self.session_id = session_id
        self._config = config
        self._kafka_producer = kafka_producer
        self._session_factory = session_factory
        self._redis = redis
        self._ssl_context = ssl_context
        self._implicit_tls = implicit_tls
        self._rate_limiter = rate_limiter

        # TLS is already active on port 465 (implicit TLS)
        self._tls_active = implicit_tls
        self._state = SessionState.CONNECTED
        self._peer = writer.get_extra_info("peername")
        self._closed = False

        # Auth state
        self._authenticated_user_id: str | None = None
        self._authenticated_username: str | None = None

        # AUTH LOGIN multi-step state
        self._auth_login_username: str | None = None

        # Transaction state (reset on RSET / new MAIL FROM)
        self._helo_domain: str = ""
        self._mail_from: str | None = None
        self._rcpt_to: list[dict[str, Any]] = []
        self._declared_size: int = 0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def run(self) -> None:
        """Send the banner and process commands until QUIT or disconnect."""
        # Connection-level rate check before sending the greeting
        if not await self._check_connection_rate():
            return

        await self._send(f"220 {self._config.mail_hostname} ESMTP")

        while not self._closed:
            # If we're waiting for AUTH continuation data, read raw
            line = await self._read_line()
            if line is None:
                break  # client disconnected

            verb, argument = self._parse_command(line)
            response = await self._dispatch(verb, argument)
            if response is not None:
                await self._send(response)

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
        """Dispatch an SMTP command verb to its handler."""
        handler = {
            "EHLO": self._handle_ehlo,
            "HELO": self._handle_helo,
            "STARTTLS": self._handle_starttls,
            "AUTH": self._handle_auth,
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

        hostname = self._config.mail_hostname
        lines = [
            f"250-{hostname} Hello {argument}",
            f"250-SIZE {self._config.smtp_max_message_size}",
            "250-8BITMIME",
            "250-ENHANCEDSTATUSCODES",
            "250-PIPELINING",
        ]

        if self._tls_active:
            # TLS already active (either implicit or after STARTTLS)
            lines.append("250-AUTH PLAIN LOGIN")
            self._state = SessionState.GREETED_TLS
        else:
            # Port 587: advertise STARTTLS, no AUTH yet
            if self._ssl_context is not None:
                lines.append("250-STARTTLS")
            self._state = SessionState.GREETED

        lines.append("250 OK")
        return "\r\n".join(lines)

    async def _handle_helo(self, argument: str) -> str:
        if not argument:
            return "501 5.5.4 HELO requires a domain argument"

        self._helo_domain = argument
        self._reset_transaction()

        if self._tls_active:
            self._state = SessionState.GREETED_TLS
        else:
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

            self._writer._transport = new_transport  # type: ignore[attr-defined]
            self._tls_active = True

            # RFC 3207: reset state after STARTTLS — client must re-issue EHLO
            self._state = SessionState.TLS_ESTABLISHED
            self._reset_transaction()
            self._helo_domain = ""
            self._authenticated_user_id = None
            self._authenticated_username = None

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
    # AUTH (PLAIN / LOGIN)
    # ------------------------------------------------------------------

    async def _handle_auth(self, argument: str) -> str | None:
        # AUTH sequencing: reject if already authenticated (RFC 4954 §4)
        if self._authenticated_user_id is not None:
            return "503 5.5.1 Already authenticated"

        # AUTH sequencing: reject if in a mail transaction (RFC 4954 §4)
        if self._state in (SessionState.MAIL, SessionState.RCPT, SessionState.DATA):
            return "503 5.5.1 AUTH not allowed during mail transaction"

        # Must be in GREETED_TLS state (TLS required before AUTH)
        if self._state not in (SessionState.GREETED_TLS,):
            if not self._tls_active:
                return "530 5.7.0 Must issue STARTTLS first"
            return "503 5.5.1 Send EHLO/HELO first"

        if not argument:
            return "501 5.5.4 Syntax: AUTH mechanism [initial-response]"

        parts = argument.split(None, 1)
        mechanism = parts[0].upper()

        if mechanism == "PLAIN":
            return await self._auth_plain(parts[1] if len(parts) > 1 else None)
        elif mechanism == "LOGIN":
            return await self._auth_login()
        else:
            return "504 5.5.4 Unrecognized authentication mechanism"

    async def _auth_plain(self, initial_response: str | None) -> str | None:
        """Handle AUTH PLAIN (RFC 4616).

        Format: ``\\0<authzid>\\0<authcid>\\0<password>``
        (we use authcid as the username, authzid ignored).
        Can be single-line (``AUTH PLAIN <base64>``) or two-step
        (``AUTH PLAIN`` → ``334 `` → ``<base64>``).
        """
        if initial_response is None or initial_response.strip() == "":
            # Two-step: send challenge, read response
            await self._send("334")
            response_line = await self._read_line()
            if response_line is None:
                self._closed = True
                return None
            # Client may send * to cancel
            if response_line.strip() == "*":
                return "501 5.7.0 Authentication cancelled"
            encoded = response_line.strip()
        else:
            encoded = initial_response.strip()

        try:
            decoded = base64.b64decode(encoded)
        except Exception:
            return "501 5.5.2 Cannot decode AUTH PLAIN credentials"

        # RFC 4616: \0authzid\0authcid\0password
        # Split on NUL bytes
        fields = decoded.split(b"\x00")
        if len(fields) != 3:
            return "501 5.5.2 Invalid AUTH PLAIN format (expected 3 NUL-separated fields)"

        # fields[0] = authzid (ignored), fields[1] = authcid, fields[2] = password
        username = fields[1].decode("utf-8", errors="replace")
        password = fields[2].decode("utf-8", errors="replace")

        if not username or not password:
            return "535 5.7.8 Authentication credentials invalid"

        return await self._verify_credentials(username, password)

    async def _auth_login(self) -> str | None:
        """Handle AUTH LOGIN (base64-encoded username/password exchange).

        Flow: AUTH LOGIN → 334 VXNlcm5hbWU6 → <user> → 334 UGFzc3dvcmQ6 → <pass>
        """
        # Send "Username:" challenge (base64 of "Username:")
        await self._send("334 VXNlcm5hbWU6")
        username_line = await self._read_line()
        if username_line is None:
            self._closed = True
            return None
        if username_line.strip() == "*":
            return "501 5.7.0 Authentication cancelled"

        try:
            username = base64.b64decode(username_line.strip()).decode("utf-8", errors="replace")
        except Exception:
            return "501 5.5.2 Cannot decode username"

        # Send "Password:" challenge (base64 of "Password:")
        await self._send("334 UGFzc3dvcmQ6")
        password_line = await self._read_line()
        if password_line is None:
            self._closed = True
            return None
        if password_line.strip() == "*":
            return "501 5.7.0 Authentication cancelled"

        try:
            password = base64.b64decode(password_line.strip()).decode("utf-8", errors="replace")
        except Exception:
            return "501 5.5.2 Cannot decode password"

        if not username or not password:
            return "535 5.7.8 Authentication credentials invalid"

        return await self._verify_credentials(username, password)

    async def _verify_credentials(self, username: str, password: str) -> str:
        """Verify credentials against the auth service.

        If the password starts with ``ms_``, it is treated as an API key.
        Calls ``POST /internal/verify-credentials`` on the auth service.
        """
        credential_type = "apikey" if password.startswith("ms_") else "password"

        payload = {
            "username": username,
            "credential": password,
            "protocol": "smtp",
            "credential_type": credential_type,
        }

        try:
            # Use httpx for internal HTTP call to auth service
            import httpx

            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    f"{self._config.auth_service_url}/internal/verify-credentials",
                    json=payload,
                )

            if resp.status_code == 200:
                data = resp.json()
                self._authenticated_user_id = data.get("user_id", "")
                self._authenticated_username = username
                self._state = SessionState.AUTHENTICATED
                logger.info(
                    "AUTH successful for %s (credential_type=%s)",
                    username,
                    credential_type,
                    extra={
                        "session_id": self.session_id,
                        "user_id": self._authenticated_user_id,
                    },
                )
                return "235 2.7.0 Authentication successful"
            elif resp.status_code == 401:
                logger.warning(
                    "AUTH failed for %s: invalid credentials",
                    username,
                    extra={"session_id": self.session_id},
                )
                return "535 5.7.8 Authentication credentials invalid"
            else:
                logger.error(
                    "Auth service returned unexpected status %d for %s",
                    resp.status_code,
                    username,
                    extra={"session_id": self.session_id},
                )
                return "454 4.7.0 Temporary authentication failure"

        except Exception as exc:
            logger.exception(
                "Auth service call failed for %s: %s",
                username,
                exc,
                extra={"session_id": self.session_id},
            )
            return "454 4.7.0 Temporary authentication failure"

    # ------------------------------------------------------------------
    # MAIL FROM
    # ------------------------------------------------------------------

    async def _handle_mail(self, argument: str) -> str:
        # Must be authenticated
        if self._authenticated_user_id is None:
            return "530 5.7.0 Authentication required"

        if self._state not in (
            SessionState.AUTHENTICATED,
            SessionState.GREETED_TLS,
        ):
            if self._state in (SessionState.CONNECTED, SessionState.GREETED):
                return "530 5.7.0 Authentication required"
            if self._state in (SessionState.MAIL, SessionState.RCPT):
                return "503 5.5.1 Nested MAIL command"
            return "503 5.5.1 Bad sequence of commands"

        # Only allow if actually authenticated
        if self._state == SessionState.GREETED_TLS:
            return "530 5.7.0 Authentication required"

        upper = argument.upper()
        if not upper.startswith("FROM:"):
            return "501 5.5.4 Syntax: MAIL FROM:<address>"

        rest = argument[5:].strip()
        address = _parse_address(rest)
        if address is None:
            return "501 5.5.4 Syntax: MAIL FROM:<address>"

        if not _validate_address_syntax(address):
            return "501 5.1.7 Bad sender address syntax"

        # Check SIZE parameter
        size_match = _SIZE_PARAM_RE.search(rest)
        if size_match:
            declared = int(size_match.group(1))
            if declared > self._config.smtp_max_message_size:
                return f"552 5.3.4 Message too large; limit is {self._config.smtp_max_message_size}"
            self._declared_size = declared

        # RBAC check: mail:send on mailbox:<from-address>
        rbac_ok = await self._check_send_permission(address)
        if not rbac_ok:
            logger.warning(
                "RBAC denied mail:send for user %s on mailbox:%s",
                self._authenticated_username,
                address,
                extra={
                    "session_id": self.session_id,
                    "user_id": self._authenticated_user_id,
                },
            )
            return f"550 5.7.1 Not authorized to send from <{address}>"

        # Rate limit check: per-user and per-mailbox message rates
        rate_error = await self._check_message_rates(address)
        if rate_error is not None:
            return rate_error

        self._mail_from = address
        self._state = SessionState.MAIL

        logger.debug(
            "MAIL FROM:<%s>",
            address,
            extra={"session_id": self.session_id},
        )
        return f"250 2.1.0 Sender <{address}> OK"

    async def _check_send_permission(self, from_address: str) -> bool:
        """Check RBAC ``mail:send`` permission on ``mailbox:<from_address>``.

        Calls the auth service for permission evaluation.
        """
        if not self._authenticated_user_id:
            return False

        try:
            import httpx

            payload = {
                "user_id": self._authenticated_user_id,
                "action": "mail:send",
                "resource": f"mailbox:{from_address}",
            }

            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    f"{self._config.auth_service_url}/internal/check-permission",
                    json=payload,
                )

            if resp.status_code == 200:
                data = resp.json()
                return data.get("allowed", False)

            logger.warning(
                "Permission check returned status %d",
                resp.status_code,
                extra={"session_id": self.session_id},
            )
            return False

        except Exception as exc:
            logger.exception(
                "Permission check failed: %s",
                exc,
                extra={"session_id": self.session_id},
            )
            # Fail closed
            return False

    # ------------------------------------------------------------------
    # RCPT TO
    # ------------------------------------------------------------------

    async def _handle_rcpt(self, argument: str) -> str:
        if self._state not in (SessionState.MAIL, SessionState.RCPT):
            if self._authenticated_user_id is None:
                return "530 5.7.0 Authentication required"
            return "503 5.5.1 Send MAIL FROM first"

        upper = argument.upper()
        if not upper.startswith("TO:"):
            return "501 5.5.4 Syntax: RCPT TO:<address>"

        rest = argument[3:].strip()
        address = _parse_address(rest)
        if address is None or not _validate_address_syntax(address):
            return "501 5.1.3 Bad recipient address syntax"

        if not address:
            return "501 5.1.3 Recipient address required"

        # Max recipients check
        if len(self._rcpt_to) >= self._config.smtp_max_recipients:
            return "452 4.5.3 Too many recipients"

        # Determine delivery type: local (managed domain) or external
        domain = address.rsplit("@", 1)[1].lower() if "@" in address else ""
        is_local = await self._is_managed_domain(domain)

        self._rcpt_to.append(
            {
                "address": address,
                "domain": domain,
                "is_local": is_local,
            }
        )
        self._state = SessionState.RCPT

        delivery_type = "local" if is_local else "outbound"
        logger.debug(
            "RCPT TO:<%s> (%s)",
            address,
            delivery_type,
            extra={"session_id": self.session_id},
        )
        return f"250 2.1.5 Recipient <{address}> OK"

    async def _is_managed_domain(self, domain: str) -> bool:
        """Check whether a domain is managed locally."""
        if not domain:
            return False
        async with self._session_factory() as db_session:
            stmt = select(Domain.id).where(Domain.name == domain, Domain.is_active.is_(True))
            result = await db_session.execute(stmt)
            return result.scalar_one_or_none() is not None

    # ------------------------------------------------------------------
    # DATA
    # ------------------------------------------------------------------

    async def _handle_data(self, _argument: str) -> str | None:
        if self._state != SessionState.RCPT:
            if self._authenticated_user_id is None:
                return "530 5.7.0 Authentication required"
            return "503 5.5.1 Send RCPT TO first"

        await self._send("354 Start mail input; end with <CRLF>.<CRLF>")

        # Read message body
        body_lines: list[bytes] = []
        total_size = 0
        max_size = self._config.smtp_max_message_size

        while True:
            raw_line = await self._read_raw_line()
            if raw_line is None:
                self._closed = True
                return None

            # SMTP Smuggling prevention: reject bare LF (no preceding CR)
            stripped = raw_line.rstrip(b"\r\n")
            if b"\n" in stripped:
                await self._send(
                    "500 5.5.2 Syntax error: bare LF detected (SMTP smuggling rejected)"
                )
                self._reset_transaction()
                self._state = SessionState.AUTHENTICATED
                return None

            # End of data marker
            if raw_line == b".\r\n":
                break

            # Dot-unstuffing (RFC 5321 §4.5.2)
            if raw_line.startswith(b".."):
                raw_line = raw_line[1:]

            total_size += len(raw_line)
            if total_size > max_size:
                await self._discard_until_dot()
                self._reset_transaction()
                self._state = SessionState.AUTHENTICATED
                return f"552 5.3.4 Message too large; limit is {max_size}"

            body_lines.append(raw_line)

        raw_message = b"".join(body_lines)
        correlation_id = uuid.uuid4().hex

        # Store message and queue for delivery
        try:
            await self._enqueue_message(raw_message, correlation_id)
        except Exception:
            logger.exception(
                "Failed to enqueue message",
                extra={
                    "session_id": self.session_id,
                    "correlation_id": correlation_id,
                },
            )
            self._reset_transaction()
            self._state = SessionState.AUTHENTICATED
            return "451 4.3.0 Temporary internal error — try again later"

        logger.info(
            "Message queued: correlation_id=%s from=<%s> rcpt_count=%d size=%d",
            correlation_id,
            self._mail_from,
            len(self._rcpt_to),
            len(raw_message),
            extra={
                "session_id": self.session_id,
                "correlation_id": correlation_id,
                "user_id": self._authenticated_user_id,
            },
        )

        self._reset_transaction()
        self._state = SessionState.AUTHENTICATED

        return f"250 2.0.0 OK queued as {correlation_id}"

    async def _enqueue_message(self, raw_message: bytes, correlation_id: str) -> None:
        """Store the message in DB and create outbound queue entries.

        For each recipient, creates an :class:`OutboundMessage` row with
        status ``PENDING``. Local recipients get a separate local delivery entry.
        """
        async with self._session_factory() as db_session:
            # Create the Message record
            msg = Message(
                sender=self._mail_from or "",
                recipients=[
                    {"address": r["address"], "mailbox_id": "", "folder": ""} for r in self._rcpt_to
                ],
                subject=self._extract_subject(raw_message),
                raw=raw_message,
                size=len(raw_message),
                direction=MessageDirection.OUTBOUND,
                status=MessageStatus.RECEIVED,
            )
            db_session.add(msg)
            await db_session.flush()  # get msg.id

            # Create OutboundMessage entries (one per recipient)
            for rcpt in self._rcpt_to:
                outbound = OutboundMessage(
                    message_id=msg.id,
                    sender=self._mail_from or "",
                    recipient=rcpt["address"],
                    status=OutboundStatus.PENDING,
                    retry_count=0,
                )
                db_session.add(outbound)

            await db_session.commit()

            logger.debug(
                "Stored message %s with %d outbound queue entries",
                msg.id,
                len(self._rcpt_to),
                extra={
                    "session_id": self.session_id,
                    "correlation_id": correlation_id,
                },
            )

    @staticmethod
    def _extract_subject(raw_message: bytes) -> str | None:
        """Extract the Subject header from a raw RFC 822 message."""
        try:
            # Only look in headers (before the first blank line)
            header_end = raw_message.find(b"\r\n\r\n")
            if header_end == -1:
                header_end = raw_message.find(b"\n\n")
            if header_end == -1:
                header_end = len(raw_message)

            headers = raw_message[:header_end].decode("utf-8", errors="replace")
            for line in headers.split("\n"):
                if line.lower().startswith("subject:"):
                    return line[8:].strip()
        except Exception:
            pass
        return None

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
        if self._authenticated_user_id is not None:
            self._state = SessionState.AUTHENTICATED
        elif self._tls_active:
            self._state = SessionState.GREETED_TLS
        elif self._helo_domain:
            self._state = SessionState.GREETED
        else:
            self._state = SessionState.CONNECTED
        return "250 2.0.0 OK"

    async def _handle_noop(self, _argument: str) -> str:
        return "250 2.0.0 OK"

    async def _handle_quit(self, _argument: str) -> str | None:
        await self._send(f"221 2.0.0 {self._config.mail_hostname} closing connection")
        self._closed = True
        return None

    async def _handle_vrfy(self, _argument: str) -> str:
        return "252 2.5.2 Cannot verify user; try RCPT TO"

    # ------------------------------------------------------------------
    # Rate limiting
    # ------------------------------------------------------------------

    async def _check_connection_rate(self) -> bool:
        """Check per-IP connection rate limit.

        Returns True if the connection is allowed. On rate limit exceeded,
        sends a 421 response and closes the connection. If the rate limiter
        is unavailable (None or Redis error), fails open (allows).
        """
        if self._rate_limiter is None:
            return True

        peer_ip = self._peer[0] if self._peer else "unknown"

        try:
            allowed = await self._rate_limiter.check_rate(
                _smtp_ip_connections_key(peer_ip),
                SMTP_CONNECTION_LIMIT,
                SMTP_CONNECTION_WINDOW,
            )
        except Exception:
            logger.warning(
                "Rate limiter unavailable for connection check, failing open",
                extra={"session_id": self.session_id, "peer_ip": peer_ip},
            )
            return True

        if not allowed:
            logger.warning(
                "Connection rate limit exceeded for IP %s",
                peer_ip,
                extra={"session_id": self.session_id},
            )
            await self._send("421 4.7.0 Too many connections from your IP")
            self._closed = True
            return False

        return True

    async def _check_message_rates(self, from_address: str) -> str | None:
        """Check per-user and per-mailbox message rate limits.

        Returns an SMTP error string if a rate limit is exceeded,
        or None if allowed. Fails open if rate limiter is unavailable.

        Args:
            from_address: The MAIL FROM address being checked.

        Returns:
            SMTP error response string, or None if within limits.
        """
        if self._rate_limiter is None:
            return None

        # Per-user message rate
        if self._authenticated_user_id:
            try:
                user_allowed = await self._rate_limiter.check_rate(
                    _smtp_user_messages_key(self._authenticated_user_id),
                    SMTP_USER_MESSAGE_LIMIT,
                    SMTP_USER_MESSAGE_WINDOW,
                )
            except Exception:
                logger.warning(
                    "Rate limiter unavailable for user rate check, failing open",
                    extra={
                        "session_id": self.session_id,
                        "user_id": self._authenticated_user_id,
                    },
                )
                user_allowed = True

            if not user_allowed:
                logger.warning(
                    "User message rate limit exceeded for user %s",
                    self._authenticated_user_id,
                    extra={"session_id": self.session_id},
                )
                return "451 4.7.1 Too many messages, try again later"

        # Per-mailbox message rate
        try:
            mailbox_allowed = await self._rate_limiter.check_rate(
                _smtp_mailbox_messages_key(from_address),
                SMTP_MAILBOX_MESSAGE_LIMIT,
                SMTP_MAILBOX_MESSAGE_WINDOW,
            )
        except Exception:
            logger.warning(
                "Rate limiter unavailable for mailbox rate check, failing open",
                extra={
                    "session_id": self.session_id,
                    "from_address": from_address,
                },
            )
            mailbox_allowed = True

        if not mailbox_allowed:
            logger.warning(
                "Mailbox message rate limit exceeded for %s",
                from_address,
                extra={"session_id": self.session_id},
            )
            return "451 4.7.1 Too many messages from this mailbox, try again later"

        return None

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
        """Split a command line into (verb, argument)."""
        parts = line.split(None, 1)
        if not parts:
            return ("", "")
        verb = parts[0].upper()
        argument = parts[1] if len(parts) > 1 else ""
        return (verb, argument)
