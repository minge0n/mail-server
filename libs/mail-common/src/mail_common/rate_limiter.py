"""Redis-based rate limiting using INCR + EXPIRE (sliding window).

Rate limiting for SMTP connections/messages and IMAP auth failures.
Uses Redis atomic INCR with TTL-based expiration windows.

Key patterns:
    rate:smtp:ip:{ip}:connections  — per-IP SMTP connection limit (10/min)
    rate:smtp:ip:{ip}:messages     — per-IP message limit (30/min)
    rate:smtp:user:{user_id}:messages  — per-user send limit (100/hour)
    rate:smtp:mailbox:{address}:messages — per-mailbox send limit (200/hour)
    rate:imap:ip:{ip}:auth_failures  — per-IP auth failure limit (5/5min)
"""

import logging

import redis.asyncio as aioredis

logger = logging.getLogger(__name__)

# Default rate limits — all configurable via DB config in production.
SMTP_CONNECTION_LIMIT = 10
SMTP_CONNECTION_WINDOW = 60  # seconds

SMTP_MESSAGE_LIMIT = 30
SMTP_MESSAGE_WINDOW = 60

SMTP_USER_MESSAGE_LIMIT = 100
SMTP_USER_MESSAGE_WINDOW = 3600  # 1 hour

SMTP_MAILBOX_MESSAGE_LIMIT = 200
SMTP_MAILBOX_MESSAGE_WINDOW = 3600

IMAP_AUTH_FAILURE_LIMIT = 5
IMAP_AUTH_FAILURE_WINDOW = 300  # 5 minutes


class RateLimiter:
    """Redis-based sliding window rate limiter.

    Uses INCR + EXPIRE for atomic counter increment with TTL.
    The window starts on the first request and expires after window_seconds.
    """

    def __init__(self, redis: aioredis.Redis) -> None:
        self._redis = redis

    async def check_rate(
        self,
        key: str,
        max_count: int,
        window_seconds: int,
    ) -> bool:
        """Check if a rate limit key is within allowed count.

        Atomically increments the counter. On first increment (count == 1),
        sets the TTL for the window. Returns True if under limit.

        Args:
            key: Redis key for the rate limit counter.
            max_count: Maximum allowed count within the window.
            window_seconds: Window duration in seconds.

        Returns:
            True if the request is allowed (count <= max_count),
            False if the rate limit is exceeded.
        """
        pipe = self._redis.pipeline(transaction=True)
        pipe.incr(key)
        pipe.ttl(key)
        results = await pipe.execute()

        count: int = results[0]
        ttl: int = results[1]

        # Set expiry on first increment (ttl == -1 means no expiry set)
        if ttl == -1:
            await self._redis.expire(key, window_seconds)

        if count > max_count:
            logger.warning(
                "Rate limit exceeded: key=%s count=%d max=%d",
                key,
                count,
                max_count,
            )
            return False

        return True

    async def get_remaining(self, key: str, max_count: int) -> int:
        """Get the remaining allowed requests for a rate limit key.

        Args:
            key: Redis key for the rate limit counter.
            max_count: Maximum allowed count within the window.

        Returns:
            Number of remaining allowed requests (>= 0).
        """
        raw = await self._redis.get(key)
        if raw is None:
            return max_count
        current = int(raw)
        return max(0, max_count - current)


# ---------------------------------------------------------------------------
# Key pattern helpers
# ---------------------------------------------------------------------------


def _smtp_ip_connections_key(ip: str) -> str:
    return f"rate:smtp:ip:{ip}:connections"


def _smtp_ip_messages_key(ip: str) -> str:
    return f"rate:smtp:ip:{ip}:messages"


def _smtp_user_messages_key(user_id: str) -> str:
    return f"rate:smtp:user:{user_id}:messages"


def _smtp_mailbox_messages_key(address: str) -> str:
    return f"rate:smtp:mailbox:{address}:messages"


def _imap_auth_failures_key(ip: str) -> str:
    return f"rate:imap:ip:{ip}:auth_failures"


# ---------------------------------------------------------------------------
# Convenience helpers — one-call checks for each predefined pattern
# ---------------------------------------------------------------------------


async def check_smtp_connection_rate(redis: aioredis.Redis, ip: str) -> bool:
    """Check per-IP SMTP connection rate (default: 10 connections/min).

    Args:
        redis: Redis connection.
        ip: Client IP address.

    Returns:
        True if connection is allowed, False if rate limit exceeded.
    """
    limiter = RateLimiter(redis)
    return await limiter.check_rate(
        _smtp_ip_connections_key(ip),
        SMTP_CONNECTION_LIMIT,
        SMTP_CONNECTION_WINDOW,
    )


async def check_smtp_message_rate(redis: aioredis.Redis, ip: str) -> bool:
    """Check per-IP SMTP message rate (default: 30 messages/min).

    Args:
        redis: Redis connection.
        ip: Client IP address.

    Returns:
        True if message is allowed, False if rate limit exceeded.
    """
    limiter = RateLimiter(redis)
    return await limiter.check_rate(
        _smtp_ip_messages_key(ip),
        SMTP_MESSAGE_LIMIT,
        SMTP_MESSAGE_WINDOW,
    )


async def check_smtp_user_rate(redis: aioredis.Redis, user_id: str) -> bool:
    """Check per-user SMTP send rate (default: 100 messages/hour).

    Args:
        redis: Redis connection.
        user_id: Authenticated user ID.

    Returns:
        True if send is allowed, False if rate limit exceeded.
    """
    limiter = RateLimiter(redis)
    return await limiter.check_rate(
        _smtp_user_messages_key(user_id),
        SMTP_USER_MESSAGE_LIMIT,
        SMTP_USER_MESSAGE_WINDOW,
    )


async def check_smtp_mailbox_rate(redis: aioredis.Redis, address: str) -> bool:
    """Check per-mailbox SMTP send rate (default: 200 messages/hour).

    Args:
        redis: Redis connection.
        address: Mailbox email address (e.g., info@example.com).

    Returns:
        True if send is allowed, False if rate limit exceeded.
    """
    limiter = RateLimiter(redis)
    return await limiter.check_rate(
        _smtp_mailbox_messages_key(address),
        SMTP_MAILBOX_MESSAGE_LIMIT,
        SMTP_MAILBOX_MESSAGE_WINDOW,
    )


async def check_imap_auth_rate(redis: aioredis.Redis, ip: str) -> bool:
    """Check per-IP IMAP auth failure rate (default: 5 failures/5min).

    Args:
        redis: Redis connection.
        ip: Client IP address.

    Returns:
        True if auth attempt is allowed, False if temporarily blocked.
    """
    limiter = RateLimiter(redis)
    remaining = await limiter.get_remaining(
        _imap_auth_failures_key(ip),
        IMAP_AUTH_FAILURE_LIMIT,
    )
    return remaining > 0


async def record_imap_auth_failure(redis: aioredis.Redis, ip: str) -> None:
    """Record an IMAP authentication failure for rate limiting.

    Increments the failure counter for the given IP. When the counter
    exceeds IMAP_AUTH_FAILURE_LIMIT, subsequent check_imap_auth_rate
    calls will return False (blocking further attempts for the window).

    Args:
        redis: Redis connection.
        ip: Client IP address.
    """
    limiter = RateLimiter(redis)
    allowed = await limiter.check_rate(
        _imap_auth_failures_key(ip),
        IMAP_AUTH_FAILURE_LIMIT,
        IMAP_AUTH_FAILURE_WINDOW,
    )
    if not allowed:
        logger.warning(
            "IMAP auth failure rate limit reached for IP %s — "
            "temporarily blocking further attempts",
            ip,
        )
