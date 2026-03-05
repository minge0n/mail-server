"""Direct MX delivery: deliver outbound mail directly to the recipient's MX server.

Performs MX record lookup using dnspython, sorts by priority with fallback
to A/AAAA records, and attempts delivery to each MX in order.
Includes DNS caching with TTL-based expiration (default 300s).
"""

from __future__ import annotations

import asyncio
import logging
import ssl
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import dns.asyncresolver
import dns.exception
import dns.name
import dns.rdatatype
import dns.resolver

from mail_common.security.tls import create_client_ssl_context

if TYPE_CHECKING:
    from smtp_outbound.main import SmtpOutboundConfig

logger = logging.getLogger(__name__)

# Default DNS cache TTL (seconds)
_DEFAULT_DNS_TTL = 300


@dataclass
class DirectDeliveryResult:
    """Result of a direct MX delivery attempt."""

    success: bool
    response_code: int = 0
    response_message: str = ""
    error: str | None = None
    mx_host: str = ""


@dataclass(order=True)
class _MxRecord:
    """An MX record sorted by priority."""

    priority: int
    host: str = field(compare=False)


@dataclass
class _DnsCacheEntry:
    """A cached DNS lookup result."""

    records: list[_MxRecord]
    expires_at: float


class DirectDelivery:
    """Delivers mail directly to the recipient domain's MX servers.

    Performs MX lookup → sort by priority → attempt delivery to each MX
    in order, falling back to the next on failure.
    """

    def __init__(self, config: SmtpOutboundConfig) -> None:
        self._config = config
        self._dns_cache: dict[str, _DnsCacheEntry] = {}
        self._resolver = dns.asyncresolver.Resolver()
        self._resolver.lifetime = 10.0  # DNS query timeout
        self._client_ssl_context: ssl.SSLContext | None = None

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
    ) -> DirectDeliveryResult:
        """Deliver a message directly to the recipient's MX server.

        Args:
            sender: Envelope sender (MAIL FROM).
            recipient: Envelope recipient (RCPT TO).
            raw_message: Raw RFC 822 message bytes.
            session_id: For structured logging.

        Returns:
            A :class:`DirectDeliveryResult` with delivery outcome.
        """
        if "@" not in recipient:
            return DirectDeliveryResult(
                success=False,
                error="Invalid recipient address (no domain)",
            )

        domain = recipient.rsplit("@", 1)[1].lower()
        extra = {"session_id": session_id}

        # Resolve MX records
        mx_records = await self._resolve_mx(domain)
        if not mx_records:
            return DirectDeliveryResult(
                success=False,
                response_code=550,
                error=f"No MX records found for domain {domain} (NXDOMAIN)",
            )

        # Try each MX in priority order
        last_error: str = ""
        last_code: int = 0
        for mx in mx_records:
            logger.debug(
                "Attempting delivery to MX %s (priority %d) for %s",
                mx.host,
                mx.priority,
                recipient,
                extra=extra,
            )

            result = await self._deliver_to_mx(
                mx_host=mx.host,
                sender=sender,
                recipient=recipient,
                raw_message=raw_message,
                session_id=session_id,
            )

            if result.success:
                return result

            last_error = result.error or ""
            last_code = result.response_code

            # 5xx = permanent failure, stop trying other MXes
            if 500 <= result.response_code < 600:
                logger.warning(
                    "Permanent failure from MX %s for %s: %s",
                    mx.host,
                    recipient,
                    result.error,
                    extra=extra,
                )
                return result

            # Otherwise try next MX
            logger.info(
                "MX %s failed for %s (code=%d), trying next",
                mx.host,
                recipient,
                result.response_code,
                extra=extra,
            )

        # All MXes failed
        return DirectDeliveryResult(
            success=False,
            response_code=last_code,
            error=f"All MX servers failed for {domain}: {last_error}",
        )

    # ------------------------------------------------------------------
    # MX Resolution
    # ------------------------------------------------------------------

    async def _resolve_mx(self, domain: str) -> list[_MxRecord]:
        """Resolve MX records for a domain with caching.

        Falls back to A/AAAA if no MX records exist (RFC 5321 §5.1).
        """
        now = time.monotonic()

        # Check cache
        cached = self._dns_cache.get(domain)
        if cached is not None and cached.expires_at > now:
            return cached.records

        try:
            answers = await self._resolver.resolve(domain, "MX")
            records = [
                _MxRecord(priority=rdata.preference, host=str(rdata.exchange).rstrip("."))
                for rdata in answers
            ]
            records.sort()

            # Determine TTL from the answer
            ttl = max(int(answers.rrset.ttl), 60) if answers.rrset else _DEFAULT_DNS_TTL
            self._dns_cache[domain] = _DnsCacheEntry(
                records=records,
                expires_at=now + min(ttl, _DEFAULT_DNS_TTL),
            )
            return records

        except dns.resolver.NoAnswer:
            logger.debug("No MX records for %s, falling back to A/AAAA", domain)
        except dns.resolver.NXDOMAIN:
            logger.warning("NXDOMAIN for %s", domain)
            return []
        except dns.exception.DNSException as exc:
            logger.warning("DNS error resolving MX for %s: %s", domain, exc)

        # Fallback: treat the domain itself as an implicit MX (RFC 5321 §5.1)
        try:
            # Try A record
            await self._resolver.resolve(domain, "A")
            records = [_MxRecord(priority=0, host=domain)]
            self._dns_cache[domain] = _DnsCacheEntry(
                records=records,
                expires_at=now + _DEFAULT_DNS_TTL,
            )
            return records
        except dns.exception.DNSException:
            pass

        try:
            # Try AAAA record
            await self._resolver.resolve(domain, "AAAA")
            records = [_MxRecord(priority=0, host=domain)]
            self._dns_cache[domain] = _DnsCacheEntry(
                records=records,
                expires_at=now + _DEFAULT_DNS_TTL,
            )
            return records
        except dns.exception.DNSException:
            pass

        return []

    # ------------------------------------------------------------------
    # Delivery to a single MX
    # ------------------------------------------------------------------

    async def _deliver_to_mx(
        self,
        mx_host: str,
        sender: str,
        recipient: str,
        raw_message: bytes,
        *,
        session_id: str = "",
    ) -> DirectDeliveryResult:
        """Attempt delivery to a single MX host.

        connect → EHLO → STARTTLS (if supported) → MAIL FROM → RCPT TO → DATA
        """
        extra = {"session_id": session_id}
        reader: asyncio.StreamReader | None = None
        writer: asyncio.StreamWriter | None = None
        connect_timeout = self._config.delivery_connect_timeout
        response_timeout = self._config.delivery_response_timeout

        try:
            # Connect to MX on port 25
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(mx_host, 25),
                timeout=connect_timeout,
            )

            # Read banner
            banner = await asyncio.wait_for(self._read_response(reader), timeout=response_timeout)
            if not banner.startswith("220"):
                return DirectDeliveryResult(
                    success=False,
                    response_code=_extract_code(banner),
                    response_message=banner,
                    error=f"MX banner rejected: {banner}",
                    mx_host=mx_host,
                )

            # EHLO
            await self._send_command(writer, f"EHLO {self._config.mail_hostname}")
            ehlo_resp = await asyncio.wait_for(
                self._read_response(reader), timeout=response_timeout
            )
            if not ehlo_resp.startswith("250"):
                return DirectDeliveryResult(
                    success=False,
                    response_code=_extract_code(ehlo_resp),
                    response_message=ehlo_resp,
                    error=f"EHLO rejected by {mx_host}: {ehlo_resp}",
                    mx_host=mx_host,
                )

            # STARTTLS (opportunistic — if supported by the remote server)
            if self._client_ssl_context and "STARTTLS" in ehlo_resp.upper():
                await self._send_command(writer, "STARTTLS")
                starttls_resp = await asyncio.wait_for(
                    self._read_response(reader), timeout=response_timeout
                )
                if starttls_resp.startswith("220"):
                    transport = writer.transport
                    protocol = transport.get_protocol()  # type: ignore[union-attr]
                    loop = asyncio.get_running_loop()

                    # For MX delivery, we use verify_mode=NONE as many mail
                    # servers have self-signed or mismatched certs.
                    # Opportunistic TLS = encrypt in transit, don't verify.
                    opportunistic_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                    opportunistic_ctx.check_hostname = False
                    opportunistic_ctx.verify_mode = ssl.CERT_NONE
                    opportunistic_ctx.minimum_version = ssl.TLSVersion.TLSv1_2

                    new_transport = await loop.start_tls(
                        transport,  # type: ignore[arg-type]
                        protocol,
                        opportunistic_ctx,
                        server_hostname=mx_host,
                    )
                    writer._transport = new_transport  # type: ignore[attr-defined]

                    # Re-issue EHLO after STARTTLS
                    await self._send_command(writer, f"EHLO {self._config.mail_hostname}")
                    ehlo2_resp = await asyncio.wait_for(
                        self._read_response(reader), timeout=response_timeout
                    )
                    if not ehlo2_resp.startswith("250"):
                        logger.warning(
                            "EHLO after STARTTLS rejected by %s: %s",
                            mx_host,
                            ehlo2_resp,
                            extra=extra,
                        )
                else:
                    logger.debug(
                        "STARTTLS not supported or rejected by %s: %s",
                        mx_host,
                        starttls_resp,
                        extra=extra,
                    )

            # MAIL FROM
            mail_cmd = f"MAIL FROM:<{sender}>"
            await self._send_command(writer, mail_cmd)
            mail_resp = await asyncio.wait_for(
                self._read_response(reader), timeout=response_timeout
            )
            if not mail_resp.startswith("250"):
                return DirectDeliveryResult(
                    success=False,
                    response_code=_extract_code(mail_resp),
                    response_message=mail_resp,
                    error=f"MAIL FROM rejected by {mx_host}: {mail_resp}",
                    mx_host=mx_host,
                )

            # RCPT TO
            rcpt_cmd = f"RCPT TO:<{recipient}>"
            await self._send_command(writer, rcpt_cmd)
            rcpt_resp = await asyncio.wait_for(
                self._read_response(reader), timeout=response_timeout
            )
            if not rcpt_resp.startswith("250"):
                return DirectDeliveryResult(
                    success=False,
                    response_code=_extract_code(rcpt_resp),
                    response_message=rcpt_resp,
                    error=f"RCPT TO rejected by {mx_host}: {rcpt_resp}",
                    mx_host=mx_host,
                )

            # DATA
            await self._send_command(writer, "DATA")
            data_resp = await asyncio.wait_for(
                self._read_response(reader), timeout=response_timeout
            )
            if not data_resp.startswith("354"):
                return DirectDeliveryResult(
                    success=False,
                    response_code=_extract_code(data_resp),
                    response_message=data_resp,
                    error=f"DATA rejected by {mx_host}: {data_resp}",
                    mx_host=mx_host,
                )

            # Send message body
            await self._send_data(writer, raw_message)
            final_resp = await asyncio.wait_for(
                self._read_response(reader), timeout=response_timeout
            )

            code = _extract_code(final_resp)

            if final_resp.startswith("250"):
                logger.info(
                    "Direct delivery successful to %s via MX %s: %s",
                    recipient,
                    mx_host,
                    final_resp.rstrip(),
                    extra=extra,
                )
                return DirectDeliveryResult(
                    success=True,
                    response_code=code,
                    response_message=final_resp,
                    mx_host=mx_host,
                )
            else:
                return DirectDeliveryResult(
                    success=False,
                    response_code=code,
                    response_message=final_resp,
                    error=f"Delivery failed at {mx_host}: {final_resp}",
                    mx_host=mx_host,
                )

        except TimeoutError:
            return DirectDeliveryResult(
                success=False,
                error=f"Timeout connecting to MX {mx_host}",
                mx_host=mx_host,
            )
        except (ConnectionError, OSError) as exc:
            return DirectDeliveryResult(
                success=False,
                error=f"Connection error to MX {mx_host}: {exc}",
                mx_host=mx_host,
            )
        except Exception as exc:
            logger.exception(
                "Unexpected error delivering to MX %s: %s",
                mx_host,
                exc,
                extra=extra,
            )
            return DirectDeliveryResult(
                success=False,
                error=f"Unexpected error at MX {mx_host}: {exc}",
                mx_host=mx_host,
            )
        finally:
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

    # ------------------------------------------------------------------
    # Low-level SMTP I/O
    # ------------------------------------------------------------------

    @staticmethod
    async def _send_command(writer: asyncio.StreamWriter, command: str) -> None:
        """Send a single SMTP command terminated with CRLF."""
        writer.write(f"{command}\r\n".encode())
        await writer.drain()

    @staticmethod
    async def _read_response(reader: asyncio.StreamReader) -> str:
        """Read a multi-line SMTP response."""
        lines: list[str] = []
        while True:
            data = await reader.readline()
            if not data:
                break
            line = data.decode("utf-8", errors="replace").rstrip("\r\n")
            lines.append(line)
            if len(line) >= 4 and line[3] == " ":
                break
            if len(line) < 4:
                break
        return "\r\n".join(lines)

    @staticmethod
    async def _send_data(writer: asyncio.StreamWriter, raw_message: bytes) -> None:
        """Send the DATA body with dot-stuffing and final dot terminator."""
        if not raw_message.endswith(b"\r\n"):
            raw_message += b"\r\n"

        lines = raw_message.split(b"\r\n")
        output_lines: list[bytes] = []
        for line in lines:
            if line.startswith(b"."):
                output_lines.append(b"." + line)
            else:
                output_lines.append(line)

        body = b"\r\n".join(output_lines)
        if not body.endswith(b"\r\n"):
            body += b"\r\n"
        body += b".\r\n"

        writer.write(body)
        await writer.drain()


def _extract_code(response: str) -> int:
    """Extract the 3-digit SMTP response code from a response string."""
    if len(response) >= 3 and response[:3].isdigit():
        return int(response[:3])
    return 0
