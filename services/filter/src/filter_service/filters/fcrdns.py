"""FCrDNS (Forward-Confirmed reverse DNS) filter.

Verifies that the connecting client's IP address has a valid PTR record
and that the hostname found in the PTR record resolves back to the
original IP via an A or AAAA lookup.

Scoring:
- No PTR record found: +2.0 (suspicious — most legitimate servers have rDNS)
- PTR exists but forward lookup does not confirm: +1.5 (misconfigured rDNS)
- FCrDNS pass (PTR + forward match): -0.5 (good reputation signal)
- Private / loopback IP: 0.0 (skipped)

This filter always returns ``FilterAction.CONTINUE`` — it contributes a
score but never short-circuits the pipeline.
"""

import ipaddress
import logging

import dns.asyncresolver
import dns.exception
import dns.reversename

from filter_service.pipeline import FilterAction, FilterContext, FilterResult, IncomingMessage

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Score constants
# ---------------------------------------------------------------------------

_SCORE_NO_PTR: float = 2.0
_SCORE_NO_FORWARD_MATCH: float = 1.5
_SCORE_PASS: float = -0.5
_SCORE_SKIP: float = 0.0

# DNS query timeout in seconds
_DNS_TIMEOUT: float = 5.0


# ---------------------------------------------------------------------------
# FCrDNS Filter class
# ---------------------------------------------------------------------------


class FcrdnsFilter:
    """Forward-Confirmed reverse DNS verification filter.

    Checks whether the connecting IP has a PTR record whose hostname
    resolves back to the same IP, providing a basic reputation signal.
    """

    name: str = "fcrdns"
    weight: float = 1.0

    async def initialize(self) -> None:
        """No initialisation required for FCrDNS."""

    async def shutdown(self) -> None:
        """No shutdown required for FCrDNS."""

    async def evaluate(self, message: IncomingMessage, context: FilterContext) -> FilterResult:
        """Evaluate the connecting IP for forward-confirmed reverse DNS.

        Args:
            message: The incoming email message.
            context: Filter context with sender IP and configuration.

        Returns:
            A FilterResult with the FCrDNS score and diagnostic header.
        """
        sender_ip = context.sender_ip
        if not sender_ip:
            return FilterResult(
                score=_SCORE_SKIP,
                action=FilterAction.CONTINUE,
                reason="No sender IP — FCrDNS skipped",
            )

        # Parse the IP address
        try:
            ip = ipaddress.ip_address(sender_ip)
        except ValueError:
            logger.warning("Invalid sender IP for FCrDNS check: %s", sender_ip)
            return FilterResult(
                score=_SCORE_NO_PTR,
                action=FilterAction.CONTINUE,
                reason=f"Invalid sender IP: {sender_ip}",
                details={"fcrdns_result": "permerror", "ip": sender_ip},
                headers={
                    "X-FCrDNS-Result": f"permerror; ip={sender_ip}; reason=invalid IP address",
                },
            )

        # Skip private and loopback addresses
        if ip.is_private or ip.is_loopback:
            return FilterResult(
                score=_SCORE_SKIP,
                action=FilterAction.CONTINUE,
                reason=f"Private/loopback IP {sender_ip} — FCrDNS skipped",
                details={"fcrdns_result": "skip", "ip": sender_ip},
                headers={
                    "X-FCrDNS-Result": f"skip; ip={sender_ip}; reason=private or loopback address",
                },
            )

        # Step 1: PTR lookup
        ptr_hostname = await _lookup_ptr(ip)

        if ptr_hostname is None:
            logger.debug("No PTR record for %s", sender_ip)
            return FilterResult(
                score=_SCORE_NO_PTR,
                action=FilterAction.CONTINUE,
                reason=f"No PTR record for {sender_ip}",
                details={"fcrdns_result": "no_ptr", "ip": sender_ip},
                headers={
                    "X-FCrDNS-Result": f"fail; ip={sender_ip}; reason=no PTR record",
                },
            )

        # Step 2: Forward confirmation (A/AAAA lookup for the PTR hostname)
        forward_match = await _forward_confirm(ip, ptr_hostname)

        if not forward_match:
            logger.debug(
                "PTR %s for %s does not forward-confirm",
                ptr_hostname,
                sender_ip,
            )
            return FilterResult(
                score=_SCORE_NO_FORWARD_MATCH,
                action=FilterAction.CONTINUE,
                reason=f"PTR {ptr_hostname} does not forward-confirm for {sender_ip}",
                details={
                    "fcrdns_result": "no_forward_match",
                    "ip": sender_ip,
                    "ptr": ptr_hostname,
                },
                headers={
                    "X-FCrDNS-Result": f"softfail; ip={sender_ip}; "
                    f"ptr={ptr_hostname}; reason=forward lookup mismatch",
                },
            )

        # FCrDNS pass
        logger.debug("FCrDNS pass: %s → %s", sender_ip, ptr_hostname)
        return FilterResult(
            score=_SCORE_PASS,
            action=FilterAction.CONTINUE,
            reason=f"FCrDNS pass: {sender_ip} → {ptr_hostname}",
            details={
                "fcrdns_result": "pass",
                "ip": sender_ip,
                "ptr": ptr_hostname,
            },
            headers={
                "X-FCrDNS-Result": f"pass; ip={sender_ip}; ptr={ptr_hostname}",
            },
        )


# ---------------------------------------------------------------------------
# DNS helpers
# ---------------------------------------------------------------------------


def _make_resolver() -> dns.asyncresolver.Resolver:
    """Create a DNS resolver with the configured timeout."""
    resolver = dns.asyncresolver.Resolver()
    resolver.lifetime = _DNS_TIMEOUT
    return resolver


async def _lookup_ptr(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> str | None:
    """Perform a PTR lookup for the given IP address.

    Args:
        ip: The IP address to look up.

    Returns:
        The PTR hostname (without trailing dot), or None if no PTR exists
        or the lookup fails.
    """
    resolver = _make_resolver()
    try:
        rev_name = dns.reversename.from_address(str(ip))
        answers = await resolver.resolve(rev_name, "PTR")
        for rdata in answers:
            # Return the first PTR record, stripped of trailing dot
            return str(rdata.target).rstrip(".")
    except (
        dns.asyncresolver.NXDOMAIN,
        dns.asyncresolver.NoAnswer,
        dns.exception.Timeout,
        dns.exception.DNSException,
    ):
        return None

    return None


async def _forward_confirm(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
    hostname: str,
) -> bool:
    """Check whether *hostname* resolves back to *ip* via A or AAAA.

    Args:
        ip: The original IP address from the PTR lookup.
        hostname: The hostname obtained from the PTR record.

    Returns:
        True if the forward lookup for hostname includes the original IP.
    """
    resolver = _make_resolver()
    rdtype = "A" if isinstance(ip, ipaddress.IPv4Address) else "AAAA"

    try:
        answers = await resolver.resolve(hostname, rdtype)
        for rdata in answers:
            if ipaddress.ip_address(rdata.to_text()) == ip:
                return True
    except (
        dns.asyncresolver.NXDOMAIN,
        dns.asyncresolver.NoAnswer,
        dns.exception.Timeout,
        dns.exception.DNSException,
    ):
        return False

    return False
