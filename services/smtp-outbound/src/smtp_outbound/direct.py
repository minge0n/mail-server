"""Direct MX delivery: deliver outbound mail directly to the recipient's MX server.

Performs MX record lookup using dnspython, sorts by priority with fallback
to A/AAAA records, and attempts delivery to each MX in order.
Includes DNS caching with TTL-based expiration (default 300s).

MTA-STS (RFC 8461) support:
    - Before delivery, looks up the recipient domain's MTA-STS policy.
    - In ``enforce`` mode: only deliver to MXes matching the policy,
      require verified TLS (check_hostname + CERT_REQUIRED).
    - In ``testing`` mode: attempt verified TLS but fall back to
      opportunistic delivery on failure (with warning logs).
    - In ``none`` mode or no policy: existing opportunistic behavior.
"""

from __future__ import annotations

import asyncio
import enum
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
import redis.asyncio as aioredis

from mail_common.mta_sts import MtaStsPolicy, get_mta_sts_policy, mx_matches_policy
from mail_common.security.tls import create_client_ssl_context

if TYPE_CHECKING:
    from smtp_outbound.main import SmtpOutboundConfig

logger = logging.getLogger(__name__)

# Default DNS cache TTL (seconds)
_DEFAULT_DNS_TTL = 300


class _TlsResult(enum.Enum):
    """Result of a STARTTLS upgrade attempt."""

    SUCCESS = "success"
    FAILED = "failed"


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

    def __init__(
        self,
        config: SmtpOutboundConfig,
        redis: aioredis.Redis | None = None,
    ) -> None:
        self._config = config
        self._redis = redis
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

        # MTA-STS policy lookup (RFC 8461)
        sts_policy = await self._lookup_mta_sts(domain, extra)

        # Apply MTA-STS MX filtering in enforce/testing mode
        if sts_policy is not None and sts_policy.mode in ("enforce", "testing"):
            mx_records = self._filter_mx_by_sts(mx_records, sts_policy, extra)
            if not mx_records and sts_policy.mode == "enforce":
                return DirectDeliveryResult(
                    success=False,
                    error=(
                        f"MTA-STS enforce: no MX servers for {domain} "
                        f"match policy patterns {sts_policy.mx_patterns}"
                    ),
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
                sts_policy=sts_policy,
            )

            if result.success:
                return result

            last_error = result.error or ""
            last_code = result.response_code

            # 5xx = permanent failure, stop trying other MXes
            # (but NOT under MTA-STS enforce — TLS failures are temp)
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
        if sts_policy is not None and sts_policy.mode == "enforce":
            # Under MTA-STS enforce, return a temporary failure (defer)
            # so the queue worker will retry later
            return DirectDeliveryResult(
                success=False,
                response_code=last_code if last_code else 450,
                error=(
                    f"MTA-STS enforce: all MX servers failed TLS "
                    f"verification for {domain}: {last_error}"
                ),
            )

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
        sts_policy: MtaStsPolicy | None = None,
    ) -> DirectDeliveryResult:
        """Attempt delivery to a single MX host.

        connect → EHLO → STARTTLS (if supported) → MAIL FROM → RCPT TO → DATA

        When an MTA-STS policy is active:
        - ``enforce``: require STARTTLS with certificate verification
          (check_hostname=True, verify_mode=CERT_REQUIRED, SNI set).
          On TLS failure, skip this MX (return non-success so caller
          tries the next MX).
        - ``testing``: attempt verified TLS but fall back to
          opportunistic delivery on failure with a warning log.
        """
        extra = {"session_id": session_id}
        reader: asyncio.StreamReader | None = None
        writer: asyncio.StreamWriter | None = None
        connect_timeout = self._config.delivery_connect_timeout
        response_timeout = self._config.delivery_response_timeout

        # Determine TLS requirements based on MTA-STS policy
        require_verified_tls = sts_policy is not None and sts_policy.mode == "enforce"
        prefer_verified_tls = sts_policy is not None and sts_policy.mode == "testing"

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

            # STARTTLS negotiation
            starttls_available = "STARTTLS" in ehlo_resp.upper()
            tls_established = False

            if require_verified_tls or prefer_verified_tls:
                # MTA-STS active: attempt verified TLS
                tls_result = await self._attempt_starttls(
                    reader,
                    writer,
                    mx_host,
                    ehlo_resp,
                    response_timeout,
                    verified=True,
                    extra=extra,
                )
                if tls_result == _TlsResult.SUCCESS:
                    tls_established = True
                elif require_verified_tls:
                    # enforce mode: TLS failure → skip this MX
                    logger.warning(
                        "MTA-STS enforce: TLS verification failed for MX %s, skipping",
                        mx_host,
                        extra=extra,
                    )
                    return DirectDeliveryResult(
                        success=False,
                        error=(f"MTA-STS enforce: TLS verification failed for MX {mx_host}"),
                        mx_host=mx_host,
                    )
                else:
                    # testing mode: log warning, fall back to opportunistic
                    logger.warning(
                        "MTA-STS testing: TLS verification failed for MX "
                        "%s, proceeding with opportunistic TLS "
                        "(TLSRPT reporting needed — Phase 4-B)",
                        mx_host,
                        extra=extra,
                    )

            # Opportunistic TLS (no MTA-STS, or testing mode fallback).
            # Note: if a verified TLS handshake failed above (after 220),
            # the connection may be dead and this will also fail, causing
            # the caller to try the next MX. This is acceptable.
            if not tls_established and self._client_ssl_context and starttls_available:
                tls_result = await self._attempt_starttls(
                    reader,
                    writer,
                    mx_host,
                    ehlo_resp,
                    response_timeout,
                    verified=False,
                    extra=extra,
                )
                if tls_result == _TlsResult.SUCCESS:
                    tls_established = True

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
    # MTA-STS helpers
    # ------------------------------------------------------------------

    async def _lookup_mta_sts(
        self,
        domain: str,
        extra: dict[str, str],
    ) -> MtaStsPolicy | None:
        """Look up MTA-STS policy for a domain.

        Args:
            domain: Recipient domain.
            extra: Logging extras (session_id, etc.).

        Returns:
            The parsed policy, or None if no valid policy exists.
        """
        try:
            policy = await get_mta_sts_policy(domain, redis=self._redis)
        except Exception as exc:
            logger.debug(
                "MTA-STS lookup failed for %s: %s",
                domain,
                exc,
                extra=extra,
            )
            return None

        if policy is not None:
            logger.debug(
                "MTA-STS policy for %s: mode=%s, mx=%s",
                domain,
                policy.mode,
                policy.mx_patterns,
                extra=extra,
            )
        return policy

    @staticmethod
    def _filter_mx_by_sts(
        mx_records: list[_MxRecord],
        policy: MtaStsPolicy,
        extra: dict[str, str],
    ) -> list[_MxRecord]:
        """Filter MX records to only those matching the MTA-STS policy.

        Args:
            mx_records: Resolved MX records sorted by priority.
            policy: The active MTA-STS policy.
            extra: Logging extras.

        Returns:
            Filtered list of MX records matching the policy patterns.
        """
        filtered = [mx for mx in mx_records if mx_matches_policy(mx.host, policy)]
        excluded = len(mx_records) - len(filtered)
        if excluded > 0:
            logger.info(
                "MTA-STS %s: filtered out %d/%d MX hosts not matching policy for %s",
                policy.mode,
                excluded,
                len(mx_records),
                policy.domain,
                extra=extra,
            )
        return filtered

    async def _attempt_starttls(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        mx_host: str,
        ehlo_resp: str,
        response_timeout: int,
        *,
        verified: bool,
        extra: dict[str, str],
    ) -> _TlsResult:
        """Attempt STARTTLS upgrade on an existing connection.

        Args:
            reader: The stream reader.
            writer: The stream writer.
            mx_host: MX hostname (used for SNI and certificate matching).
            ehlo_resp: Previous EHLO response to check STARTTLS capability.
            response_timeout: Timeout for SMTP responses.
            verified: If True, use certificate verification
                (check_hostname=True, verify_mode=CERT_REQUIRED).
                If False, use opportunistic TLS (no verification).
            extra: Logging extras.

        Returns:
            :attr:`_TlsResult.SUCCESS` on successful TLS upgrade,
            :attr:`_TlsResult.FAILED` on failure.
        """
        if "STARTTLS" not in ehlo_resp.upper():
            logger.debug(
                "STARTTLS not advertised by %s",
                mx_host,
                extra=extra,
            )
            return _TlsResult.FAILED

        await self._send_command(writer, "STARTTLS")
        starttls_resp = await asyncio.wait_for(
            self._read_response(reader), timeout=response_timeout
        )
        if not starttls_resp.startswith("220"):
            logger.debug(
                "STARTTLS rejected by %s: %s",
                mx_host,
                starttls_resp,
                extra=extra,
            )
            return _TlsResult.FAILED

        transport = writer.transport
        protocol = transport.get_protocol()  # type: ignore[union-attr]
        loop = asyncio.get_running_loop()

        if verified:
            # MTA-STS verified TLS: check_hostname + CERT_REQUIRED
            # SNI set via server_hostname (RFC 8461 §7.1)
            tls_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            tls_ctx.load_default_certs()
            tls_ctx.check_hostname = True
            tls_ctx.verify_mode = ssl.CERT_REQUIRED
            tls_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        else:
            # Opportunistic TLS: encrypt in transit, don't verify
            tls_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            tls_ctx.check_hostname = False
            tls_ctx.verify_mode = ssl.CERT_NONE
            tls_ctx.minimum_version = ssl.TLSVersion.TLSv1_2

        try:
            new_transport = await loop.start_tls(
                transport,  # type: ignore[arg-type]
                protocol,
                tls_ctx,
                server_hostname=mx_host,
            )
            writer._transport = new_transport  # type: ignore[attr-defined]
        except (ssl.SSLError, ssl.SSLCertVerificationError, OSError) as exc:
            logger.debug(
                "TLS handshake failed with %s (verified=%s): %s",
                mx_host,
                verified,
                exc,
                extra=extra,
            )
            return _TlsResult.FAILED

        # Re-issue EHLO after STARTTLS
        await self._send_command(writer, f"EHLO {self._config.mail_hostname}")
        ehlo2_resp = await asyncio.wait_for(self._read_response(reader), timeout=response_timeout)
        if not ehlo2_resp.startswith("250"):
            logger.warning(
                "EHLO after STARTTLS rejected by %s: %s",
                mx_host,
                ehlo2_resp,
                extra=extra,
            )

        return _TlsResult.SUCCESS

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
