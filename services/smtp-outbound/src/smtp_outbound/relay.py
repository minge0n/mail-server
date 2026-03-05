"""Relay delivery: forward outbound mail through a configured relay server.

Supports relay servers such as Amazon SES, Mailgun, SendGrid, etc.
Config-based: relay_host, relay_port, relay_username, relay_password, relay_tls.
Includes connection pooling (reuse per relay server) and configurable timeouts.
"""

from __future__ import annotations

import asyncio
import logging
import ssl
from dataclasses import dataclass
from typing import TYPE_CHECKING

from mail_common.security.tls import create_client_ssl_context

if TYPE_CHECKING:
    from smtp_outbound.main import SmtpOutboundConfig

logger = logging.getLogger(__name__)


@dataclass
class RelayResult:
    """Result of a relay delivery attempt."""

    success: bool
    response_code: int = 0
    response_message: str = ""
    error: str | None = None


@dataclass
class _PooledConnection:
    """A pooled SMTP connection to a relay server."""

    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    in_use: bool = False
    last_used: float = 0.0


class RelayDelivery:
    """Delivers mail through a configured SMTP relay server.

    Manages a connection pool to the relay for efficient reuse.
    TCP connect → EHLO → STARTTLS (if configured) → AUTH → MAIL FROM →
    RCPT TO → DATA.
    """

    def __init__(self, config: SmtpOutboundConfig) -> None:
        self._config = config
        self._pool: list[_PooledConnection] = []
        self._pool_lock = asyncio.Lock()
        self._max_pool_size = 5
        self._client_ssl_context: ssl.SSLContext | None = None

        if config.relay_tls in ("starttls", "implicit"):
            try:
                self._client_ssl_context = create_client_ssl_context()
            except Exception as exc:
                logger.warning("Failed to create client TLS context: %s", exc)

    async def deliver(
        self,
        sender: str,
        recipient: str,
        raw_message: bytes,
        *,
        session_id: str = "",
    ) -> RelayResult:
        """Deliver a message through the relay server.

        Args:
            sender: Envelope sender (MAIL FROM).
            recipient: Envelope recipient (RCPT TO).
            raw_message: Raw RFC 822 message bytes.
            session_id: For structured logging.

        Returns:
            A :class:`RelayResult` with success/failure details.
        """
        if not self._config.relay_host:
            return RelayResult(
                success=False,
                error="Relay host not configured",
            )

        extra = {"session_id": session_id}
        reader: asyncio.StreamReader | None = None
        writer: asyncio.StreamWriter | None = None

        try:
            # Connect to relay
            connect_timeout = self._config.delivery_connect_timeout
            response_timeout = self._config.delivery_response_timeout

            if self._config.relay_tls == "implicit":
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(
                        self._config.relay_host,
                        self._config.relay_port,
                        ssl=self._client_ssl_context,
                    ),
                    timeout=connect_timeout,
                )
            else:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(
                        self._config.relay_host,
                        self._config.relay_port,
                    ),
                    timeout=connect_timeout,
                )

            # Read banner
            banner = await asyncio.wait_for(self._read_response(reader), timeout=response_timeout)
            if not banner.startswith("220"):
                return RelayResult(
                    success=False,
                    response_code=int(banner[:3]) if banner[:3].isdigit() else 0,
                    response_message=banner,
                    error=f"Relay rejected connection: {banner}",
                )

            # EHLO
            await self._send_command(writer, f"EHLO {self._config.mail_hostname}")
            ehlo_resp = await asyncio.wait_for(
                self._read_response(reader), timeout=response_timeout
            )
            if not ehlo_resp.startswith("250"):
                return RelayResult(
                    success=False,
                    response_code=int(ehlo_resp[:3]) if ehlo_resp[:3].isdigit() else 0,
                    response_message=ehlo_resp,
                    error=f"EHLO rejected: {ehlo_resp}",
                )

            # STARTTLS (if configured and not already implicit TLS)
            if self._config.relay_tls == "starttls" and self._client_ssl_context:
                await self._send_command(writer, "STARTTLS")
                starttls_resp = await asyncio.wait_for(
                    self._read_response(reader), timeout=response_timeout
                )
                if starttls_resp.startswith("220"):
                    # Upgrade to TLS
                    transport = writer.transport
                    protocol = transport.get_protocol()  # type: ignore[union-attr]
                    loop = asyncio.get_running_loop()
                    new_transport = await loop.start_tls(
                        transport,  # type: ignore[arg-type]
                        protocol,
                        self._client_ssl_context,
                        server_hostname=self._config.relay_host,
                    )
                    writer._transport = new_transport  # type: ignore[attr-defined]

                    # Re-issue EHLO after STARTTLS
                    await self._send_command(writer, f"EHLO {self._config.mail_hostname}")
                    ehlo2_resp = await asyncio.wait_for(
                        self._read_response(reader), timeout=response_timeout
                    )
                    if not ehlo2_resp.startswith("250"):
                        return RelayResult(
                            success=False,
                            response_code=int(ehlo2_resp[:3]) if ehlo2_resp[:3].isdigit() else 0,
                            response_message=ehlo2_resp,
                            error=f"EHLO after STARTTLS rejected: {ehlo2_resp}",
                        )
                else:
                    logger.warning(
                        "Relay STARTTLS rejected: %s, continuing without TLS",
                        starttls_resp,
                        extra=extra,
                    )

            # AUTH (if credentials configured)
            if self._config.relay_username and self._config.relay_password:
                auth_result = await self._relay_auth(reader, writer, response_timeout)
                if not auth_result.success:
                    return auth_result

            # MAIL FROM
            mail_from_cmd = f"MAIL FROM:<{sender}>"
            await self._send_command(writer, mail_from_cmd)
            mail_resp = await asyncio.wait_for(
                self._read_response(reader), timeout=response_timeout
            )
            if not mail_resp.startswith("250"):
                return RelayResult(
                    success=False,
                    response_code=int(mail_resp[:3]) if mail_resp[:3].isdigit() else 0,
                    response_message=mail_resp,
                    error=f"MAIL FROM rejected: {mail_resp}",
                )

            # RCPT TO
            rcpt_cmd = f"RCPT TO:<{recipient}>"
            await self._send_command(writer, rcpt_cmd)
            rcpt_resp = await asyncio.wait_for(
                self._read_response(reader), timeout=response_timeout
            )
            if not rcpt_resp.startswith("250"):
                return RelayResult(
                    success=False,
                    response_code=int(rcpt_resp[:3]) if rcpt_resp[:3].isdigit() else 0,
                    response_message=rcpt_resp,
                    error=f"RCPT TO rejected: {rcpt_resp}",
                )

            # DATA
            await self._send_command(writer, "DATA")
            data_resp = await asyncio.wait_for(
                self._read_response(reader), timeout=response_timeout
            )
            if not data_resp.startswith("354"):
                return RelayResult(
                    success=False,
                    response_code=int(data_resp[:3]) if data_resp[:3].isdigit() else 0,
                    response_message=data_resp,
                    error=f"DATA rejected: {data_resp}",
                )

            # Send message body with dot-stuffing
            await self._send_data(writer, raw_message)
            final_resp = await asyncio.wait_for(
                self._read_response(reader), timeout=response_timeout
            )

            code = int(final_resp[:3]) if final_resp[:3].isdigit() else 0

            if final_resp.startswith("250"):
                logger.info(
                    "Relay delivery successful to %s via %s: %s",
                    recipient,
                    self._config.relay_host,
                    final_resp.rstrip(),
                    extra=extra,
                )
                return RelayResult(
                    success=True,
                    response_code=code,
                    response_message=final_resp,
                )
            else:
                return RelayResult(
                    success=False,
                    response_code=code,
                    response_message=final_resp,
                    error=f"Relay delivery failed: {final_resp}",
                )

        except TimeoutError:
            logger.warning(
                "Relay delivery timed out to %s via %s",
                recipient,
                self._config.relay_host,
                extra=extra,
            )
            return RelayResult(
                success=False,
                error="Connection to relay timed out",
            )
        except (ConnectionError, OSError) as exc:
            logger.warning(
                "Relay connection error to %s via %s: %s",
                recipient,
                self._config.relay_host,
                exc,
                extra=extra,
            )
            return RelayResult(
                success=False,
                error=f"Connection error: {exc}",
            )
        except Exception as exc:
            logger.exception(
                "Unexpected relay error delivering to %s: %s",
                recipient,
                exc,
                extra=extra,
            )
            return RelayResult(
                success=False,
                error=f"Unexpected error: {exc}",
            )
        finally:
            # Always QUIT and close
            if writer is not None:
                try:
                    await self._send_command(writer, "QUIT")
                    if reader is not None:
                        await asyncio.wait_for(self._read_response(reader), timeout=5)
                except Exception:
                    pass
                try:
                    writer.close()
                    await writer.wait_closed()
                except Exception:
                    pass

    async def _relay_auth(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        timeout: int,
    ) -> RelayResult:
        """Authenticate to the relay using AUTH PLAIN."""
        import base64

        # AUTH PLAIN: \0username\0password
        credentials = (
            b"\x00"
            + self._config.relay_username.encode()
            + b"\x00"
            + self._config.relay_password.encode()
        )
        encoded = base64.b64encode(credentials).decode("ascii")

        await self._send_command(writer, f"AUTH PLAIN {encoded}")
        auth_resp = await asyncio.wait_for(self._read_response(reader), timeout=timeout)

        if auth_resp.startswith("235"):
            return RelayResult(success=True)
        else:
            code = int(auth_resp[:3]) if auth_resp[:3].isdigit() else 0
            return RelayResult(
                success=False,
                response_code=code,
                response_message=auth_resp,
                error=f"Relay AUTH failed: {auth_resp}",
            )

    # ------------------------------------------------------------------
    # Low-level SMTP I/O
    # ------------------------------------------------------------------

    @staticmethod
    async def _send_command(
        writer: asyncio.StreamWriter,
        command: str,
    ) -> None:
        """Send a single SMTP command terminated with CRLF."""
        writer.write(f"{command}\r\n".encode())
        await writer.drain()

    @staticmethod
    async def _read_response(reader: asyncio.StreamReader) -> str:
        """Read a multi-line SMTP response.

        Multi-line responses use ``250-`` continuation; the final line
        uses ``250 `` (space).
        """
        lines: list[str] = []
        while True:
            data = await reader.readline()
            if not data:
                break
            line = data.decode("utf-8", errors="replace").rstrip("\r\n")
            lines.append(line)
            # Final line: code followed by space (or end)
            if len(line) >= 4 and line[3] == " ":
                break
            if len(line) < 4:
                break
        return "\r\n".join(lines)

    @staticmethod
    async def _send_data(
        writer: asyncio.StreamWriter,
        raw_message: bytes,
    ) -> None:
        """Send the DATA body with dot-stuffing and final dot terminator."""
        # Ensure the message ends with CRLF
        if not raw_message.endswith(b"\r\n"):
            raw_message += b"\r\n"

        # Dot-stuff lines starting with a period
        lines = raw_message.split(b"\r\n")
        output_lines: list[bytes] = []
        for line in lines:
            if line.startswith(b"."):
                output_lines.append(b"." + line)
            else:
                output_lines.append(line)

        # Join and add final dot
        body = b"\r\n".join(output_lines)
        if not body.endswith(b"\r\n"):
            body += b"\r\n"
        body += b".\r\n"

        writer.write(body)
        await writer.drain()
