"""RBL (Real-time Blackhole List) filter — DNS-based IP reputation check.

Checks the sender's IP address against one or more RBL providers by
performing reversed-IP A record lookups. An A record response (typically
``127.0.0.x``) indicates the IP is listed.

Multiple RBL queries are executed concurrently via ``asyncio.gather()``,
each with an individual timeout.
"""

import asyncio
import ipaddress
import logging

import dns.asyncresolver
import dns.exception

from filter_service.pipeline import FilterAction, FilterContext, FilterResult, IncomingMessage

logger = logging.getLogger(__name__)

# Default RBL lists
_DEFAULT_RBL_LISTS: list[str] = [
    "zen.spamhaus.org",
    "bl.spamcop.net",
]

# Default per-lookup timeout in seconds
_DEFAULT_TIMEOUT: float = 5.0

# Default score per RBL hit
_DEFAULT_HIT_SCORE: float = 3.0

# Maximum score for multiple hits (cap)
_DEFAULT_MAX_HITS_SCORE: float = 5.0


class RblFilter:
    """RBL (Real-time Blackhole List) filter implementing the SpamFilter protocol."""

    name: str = "rbl"
    weight: float = 2.0

    async def initialize(self) -> None:
        """No initialisation required."""

    async def shutdown(self) -> None:
        """No shutdown required."""

    async def evaluate(self, message: IncomingMessage, context: FilterContext) -> FilterResult:
        """Check sender IP against configured RBL providers."""
        sender_ip = context.sender_ip
        if not sender_ip:
            return FilterResult(
                score=0.0,
                action=FilterAction.CONTINUE,
                reason="No sender IP — RBL skipped",
            )

        # Parse IP — only IPv4 supported by most RBLs
        try:
            ip = ipaddress.ip_address(sender_ip)
        except ValueError:
            return FilterResult(
                score=0.0,
                action=FilterAction.CONTINUE,
                reason=f"Invalid IP address: {sender_ip}",
            )

        # Skip private / loopback addresses
        if ip.is_private or ip.is_loopback:
            return FilterResult(
                score=0.0,
                action=FilterAction.CONTINUE,
                reason="Private/loopback IP — RBL skipped",
            )

        # Load configuration
        rbl_lists: list[str] = context.filter_config.get("lists", _DEFAULT_RBL_LISTS)
        timeout: float = float(context.filter_config.get("timeout", _DEFAULT_TIMEOUT))
        hit_score: float = float(context.filter_config.get("rbl_hit_score", _DEFAULT_HIT_SCORE))
        max_hits_score: float = float(
            context.filter_config.get("max_hits_score", _DEFAULT_MAX_HITS_SCORE)
        )

        # Reverse the IP for DNS lookup
        reversed_ip = _reverse_ip(ip)
        if reversed_ip is None:
            return FilterResult(
                score=0.0,
                action=FilterAction.CONTINUE,
                reason="IPv6 RBL lookups not supported",
            )

        # Concurrent lookups
        tasks = [_check_rbl(reversed_ip, rbl, timeout) for rbl in rbl_lists]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        hits: list[str] = []
        errors: list[str] = []

        for rbl, result in zip(rbl_lists, results, strict=True):
            if isinstance(result, Exception):
                errors.append(f"{rbl}: {result}")
            elif result:
                hits.append(rbl)

        # Calculate score
        if not hits:
            return FilterResult(
                score=0.0,
                action=FilterAction.CONTINUE,
                reason=f"Not listed in any RBL ({len(rbl_lists)} checked)",
                details={
                    "rbl_hits": [],
                    "rbl_errors": errors,
                    "rbl_checked": rbl_lists,
                },
            )

        # Score: per-hit score but capped at max_hits_score
        score = max_hits_score if len(hits) >= 2 else min(hit_score * len(hits), max_hits_score)

        return FilterResult(
            score=score,
            action=FilterAction.CONTINUE,
            reason=f"Listed in {len(hits)} RBL(s): {', '.join(hits)}",
            details={
                "rbl_hits": hits,
                "rbl_errors": errors,
                "rbl_checked": rbl_lists,
            },
        )


# ---------------------------------------------------------------------------
# DNS lookup helpers
# ---------------------------------------------------------------------------


def _reverse_ip(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> str | None:
    """Reverse an IPv4 address for RBL DNS lookup.

    ``1.2.3.4`` → ``4.3.2.1``

    IPv6 is not widely supported by RBL providers — returns None.
    """
    if isinstance(ip, ipaddress.IPv4Address):
        octets = str(ip).split(".")
        return ".".join(reversed(octets))
    # IPv6 RBL lookups use nibble format but are rarely supported
    return None


async def _check_rbl(
    reversed_ip: str,
    rbl: str,
    timeout: float,
) -> bool:
    """Query a single RBL for the given reversed IP.

    Returns True if the IP is listed (A record exists).
    """
    qname = f"{reversed_ip}.{rbl}"
    try:
        answers = await asyncio.wait_for(
            dns.asyncresolver.resolve(qname, "A"),
            timeout=timeout,
        )
        # Any A record response means the IP is listed
        if answers:
            logger.info("RBL hit: %s listed in %s", reversed_ip, rbl)
            return True
    except TimeoutError:
        logger.warning("RBL lookup timed out: %s (%.1fs)", rbl, timeout)
    except dns.asyncresolver.NXDOMAIN:
        pass  # Not listed — expected
    except dns.asyncresolver.NoAnswer:
        pass  # Not listed
    except dns.exception.DNSException as exc:
        logger.warning("RBL DNS error for %s: %s", rbl, exc)

    return False
