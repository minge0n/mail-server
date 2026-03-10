"""Inbound rate limiting filter — Redis-based sliding window.

Checks per-sender-IP and per-sender-domain message rates against
configurable thresholds.  Adds a score contribution when thresholds
are exceeded and returns an immediate REJECT when hard limits are hit.

Redis key patterns:
    rate:inbound:ip:{ip}          — per-IP message count (60 s window)
    rate:inbound:domain:{domain}  — per-domain message count (3600 s window)
"""

from __future__ import annotations

import logging
import os

import redis.asyncio as aioredis

from filter_service.pipeline import FilterAction, FilterContext, FilterResult, IncomingMessage
from mail_common.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Thresholds (module-level constants — will move to DB config later)
# ---------------------------------------------------------------------------

IP_SCORE_THRESHOLD = 30  # messages per minute → add score
IP_REJECT_THRESHOLD = 100  # messages per minute → REJECT
DOMAIN_SCORE_THRESHOLD = 100  # messages per hour → add score
DOMAIN_REJECT_THRESHOLD = 500  # messages per hour → REJECT

IP_WINDOW_SECONDS = 60
DOMAIN_WINDOW_SECONDS = 3600

IP_SCORE_POINTS = 3.0
DOMAIN_SCORE_POINTS = 2.0


# ---------------------------------------------------------------------------
# Redis key helpers
# ---------------------------------------------------------------------------


def _ip_key(ip: str) -> str:
    """Build the Redis key for per-IP inbound rate limiting."""
    return f"rate:inbound:ip:{ip}"


def _domain_key(domain: str) -> str:
    """Build the Redis key for per-domain inbound rate limiting."""
    return f"rate:inbound:domain:{domain}"


def _extract_sender_domain(sender: str) -> str:
    """Extract domain from an envelope-from address.

    Returns empty string for bounces (``<>``, empty sender) or addresses
    without an ``@`` sign.
    """
    if not sender or sender in ("<>",):
        return ""
    if "@" in sender:
        return sender.rsplit("@", 1)[1].lower()
    return ""


# ---------------------------------------------------------------------------
# RateLimitFilter
# ---------------------------------------------------------------------------


class RateLimitFilter:
    """Redis-based inbound rate limiting filter.

    Checks message rates per sender IP and per sender domain.  When a
    soft threshold is exceeded the filter contributes a positive score.
    When the hard (reject) threshold is exceeded the filter returns
    ``FilterAction.REJECT`` to stop the pipeline immediately.

    The filter is designed to **fail open**: if Redis is unavailable the
    filter logs a warning and returns score ``0.0`` with ``CONTINUE``.
    """

    name: str = "rate_limit"
    weight: float = 1.0

    def __init__(self, redis: aioredis.Redis | None = None) -> None:
        self._redis = redis
        self._limiter: RateLimiter | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def initialize(self) -> None:
        """Create the Redis connection and rate limiter if not injected."""
        if self._redis is None:
            redis_url = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
            self._redis = aioredis.from_url(redis_url, decode_responses=False)
        self._limiter = RateLimiter(self._redis)

    async def shutdown(self) -> None:
        """Close the Redis connection if we created it ourselves."""
        if self._redis is not None:
            await self._redis.aclose()

    # ------------------------------------------------------------------
    # Evaluate
    # ------------------------------------------------------------------

    async def evaluate(
        self,
        message: IncomingMessage,
        context: FilterContext,
    ) -> FilterResult:
        """Check per-IP and per-domain inbound message rates.

        Returns:
            FilterResult with an appropriate score and action based on
            whether rate limits have been exceeded.
        """
        if self._limiter is None:
            logger.warning("RateLimitFilter not initialised — skipping")
            return FilterResult(
                score=0.0,
                action=FilterAction.CONTINUE,
                reason="Rate limit filter not initialised",
            )

        sender_ip = context.sender_ip
        sender_domain = _extract_sender_domain(message.sender)

        try:
            ip_result = await self._check_ip(sender_ip)
            domain_result = await self._check_domain(sender_domain)
        except Exception:
            logger.warning("Redis unavailable — rate limit check skipped", exc_info=True)
            return FilterResult(
                score=0.0,
                action=FilterAction.CONTINUE,
                reason="Redis unavailable — rate limit skipped",
                details={"error": "redis_unavailable"},
            )

        # --- Determine action and score ---

        # Immediate REJECT if either hard threshold is hit
        if ip_result.reject:
            return FilterResult(
                score=IP_SCORE_POINTS,
                action=FilterAction.REJECT,
                reason=(
                    f"IP {sender_ip} exceeded reject threshold "
                    f"({ip_result.count}/{IP_REJECT_THRESHOLD} msgs/min)"
                ),
                details={
                    "ip": sender_ip,
                    "ip_count": ip_result.count,
                    "ip_limit": IP_REJECT_THRESHOLD,
                },
                headers={"X-Rate-Limit": "reject-ip"},
            )

        if domain_result.reject:
            return FilterResult(
                score=DOMAIN_SCORE_POINTS,
                action=FilterAction.REJECT,
                reason=(
                    f"Domain {sender_domain} exceeded reject threshold "
                    f"({domain_result.count}/{DOMAIN_REJECT_THRESHOLD} msgs/hour)"
                ),
                details={
                    "domain": sender_domain,
                    "domain_count": domain_result.count,
                    "domain_limit": DOMAIN_REJECT_THRESHOLD,
                },
                headers={"X-Rate-Limit": "reject-domain"},
            )

        # Accumulate score for soft threshold violations
        score = 0.0
        reasons: list[str] = []

        if ip_result.over_score:
            score += IP_SCORE_POINTS
            reasons.append(
                f"IP {sender_ip} over score threshold "
                f"({ip_result.count}/{IP_SCORE_THRESHOLD} msgs/min)"
            )

        if domain_result.over_score:
            score += DOMAIN_SCORE_POINTS
            reasons.append(
                f"Domain {sender_domain} over score threshold "
                f"({domain_result.count}/{DOMAIN_SCORE_THRESHOLD} msgs/hour)"
            )

        reason = "; ".join(reasons) if reasons else "Rate within limits"

        return FilterResult(
            score=score,
            action=FilterAction.CONTINUE,
            reason=reason,
            details={
                "ip": sender_ip,
                "ip_count": ip_result.count,
                "domain": sender_domain,
                "domain_count": domain_result.count,
            },
            headers={"X-Rate-Limit": "pass"} if score == 0.0 else {},
        )

    # ------------------------------------------------------------------
    # Internal checks
    # ------------------------------------------------------------------

    async def _check_ip(self, ip: str) -> _RateCheckResult:
        """Check the per-IP rate and return a summary."""
        assert self._limiter is not None
        key = _ip_key(ip)

        # check_rate increments the counter and returns True if under limit.
        # We call it with the reject threshold so the counter is always bumped.
        allowed = await self._limiter.check_rate(
            key,
            IP_REJECT_THRESHOLD,
            IP_WINDOW_SECONDS,
        )

        # Derive the current count from get_remaining against reject threshold.
        remaining = await self._limiter.get_remaining(key, IP_REJECT_THRESHOLD)
        count = IP_REJECT_THRESHOLD - remaining

        return _RateCheckResult(
            count=count,
            over_score=count > IP_SCORE_THRESHOLD,
            reject=not allowed,
        )

    async def _check_domain(self, domain: str) -> _RateCheckResult:
        """Check the per-domain rate and return a summary.

        If *domain* is empty (bounce message) the check is skipped and
        a clean result is returned.
        """
        if not domain:
            return _RateCheckResult(count=0, over_score=False, reject=False)

        assert self._limiter is not None
        key = _domain_key(domain)

        allowed = await self._limiter.check_rate(
            key,
            DOMAIN_REJECT_THRESHOLD,
            DOMAIN_WINDOW_SECONDS,
        )

        remaining = await self._limiter.get_remaining(key, DOMAIN_REJECT_THRESHOLD)
        count = DOMAIN_REJECT_THRESHOLD - remaining

        return _RateCheckResult(
            count=count,
            over_score=count > DOMAIN_SCORE_THRESHOLD,
            reject=not allowed,
        )


# ---------------------------------------------------------------------------
# Internal data class
# ---------------------------------------------------------------------------


class _RateCheckResult:
    """Summary of a single rate-limit check."""

    __slots__ = ("count", "over_score", "reject")

    def __init__(self, *, count: int, over_score: bool, reject: bool) -> None:
        self.count = count
        self.over_score = over_score
        self.reject = reject
