"""Unit tests for filter_service.filters.rate_limit — inbound rate limiting filter."""

from __future__ import annotations

import email
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from filter_service.filters.rate_limit import (
    DOMAIN_REJECT_THRESHOLD,
    DOMAIN_SCORE_THRESHOLD,
    DOMAIN_WINDOW_SECONDS,
    IP_REJECT_THRESHOLD,
    IP_SCORE_THRESHOLD,
    IP_WINDOW_SECONDS,
    RateLimitFilter,
    _domain_key,
    _extract_sender_domain,
    _ip_key,
)
from filter_service.pipeline import FilterAction, FilterContext, FilterResult, IncomingMessage

# ---------------------------------------------------------------------------
# Fixtures & helpers
# ---------------------------------------------------------------------------


def _make_message(
    *,
    sender: str = "user@example.com",
    sender_ip: str = "10.0.0.1",
) -> IncomingMessage:
    """Create a minimal IncomingMessage for testing."""
    raw = b"Subject: test\r\n\r\nHello"
    return IncomingMessage(
        message_id="test-msg-1",
        sender=sender,
        recipients=[{"address": "dest@example.com", "mailbox_id": "m1", "folder": "INBOX"}],
        raw=raw,
        sender_ip=sender_ip,
        helo_domain="mail.example.com",
        headers=email.message_from_bytes(raw),
        subject="test",
        size=len(raw),
    )


def _make_context(
    *,
    sender_ip: str = "10.0.0.1",
    sender_domain: str = "example.com",
) -> FilterContext:
    """Create a minimal FilterContext for testing."""
    return FilterContext(
        config={},
        previous_results=[],
        filter_config={},
        sender_ip=sender_ip,
        sender_domain=sender_domain,
        helo_domain="mail.example.com",
        correlation_id="test-corr-1",
    )


def _mock_limiter(
    *,
    ip_allowed: bool = True,
    ip_remaining: int = IP_REJECT_THRESHOLD,
    domain_allowed: bool = True,
    domain_remaining: int = DOMAIN_REJECT_THRESHOLD,
) -> MagicMock:
    """Build a mock RateLimiter with configurable check_rate / get_remaining.

    The mock differentiates between IP and domain keys by inspecting the
    key argument passed to ``check_rate`` and ``get_remaining``.
    """
    limiter = MagicMock()

    async def _check_rate(key: str, max_count: int, window_seconds: int) -> bool:
        if "ip:" in key:
            return ip_allowed
        return domain_allowed

    async def _get_remaining(key: str, max_count: int) -> int:
        if "ip:" in key:
            return ip_remaining
        return domain_remaining

    limiter.check_rate = AsyncMock(side_effect=_check_rate)
    limiter.get_remaining = AsyncMock(side_effect=_get_remaining)
    return limiter


# ===========================================================================
# _extract_sender_domain()
# ===========================================================================


class TestExtractSenderDomain:
    @pytest.mark.unit
    def test_normal_email(self) -> None:
        assert _extract_sender_domain("user@Example.COM") == "example.com"

    @pytest.mark.unit
    def test_empty_string(self) -> None:
        assert _extract_sender_domain("") == ""

    @pytest.mark.unit
    def test_bounce_angle_brackets(self) -> None:
        assert _extract_sender_domain("<>") == ""

    @pytest.mark.unit
    def test_no_at_sign(self) -> None:
        assert _extract_sender_domain("localpart") == ""

    @pytest.mark.unit
    def test_multiple_at_signs(self) -> None:
        assert _extract_sender_domain("a@b@domain.com") == "domain.com"


# ===========================================================================
# Key helpers
# ===========================================================================


class TestKeyHelpers:
    @pytest.mark.unit
    def test_ip_key(self) -> None:
        assert _ip_key("10.0.0.1") == "rate:inbound:ip:10.0.0.1"

    @pytest.mark.unit
    def test_domain_key(self) -> None:
        assert _domain_key("example.com") == "rate:inbound:domain:example.com"


# ===========================================================================
# RateLimitFilter.evaluate()
# ===========================================================================


class TestRateLimitFilterEvaluate:
    """Test the evaluate() method with a mocked RateLimiter."""

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_under_all_thresholds(self) -> None:
        """Both IP and domain well within limits → score 0.0, CONTINUE."""
        filt = RateLimitFilter()
        filt._limiter = _mock_limiter(
            ip_allowed=True,
            ip_remaining=IP_REJECT_THRESHOLD - 5,  # count = 5
            domain_allowed=True,
            domain_remaining=DOMAIN_REJECT_THRESHOLD - 10,  # count = 10
        )

        msg = _make_message()
        ctx = _make_context()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.0
        assert result.action == FilterAction.CONTINUE
        assert result.details["ip_count"] == 5
        assert result.details["domain_count"] == 10

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_ip_over_score_threshold(self) -> None:
        """IP count > IP_SCORE_THRESHOLD (30) but under reject → +3.0, CONTINUE."""
        count = IP_SCORE_THRESHOLD + 5  # 35
        filt = RateLimitFilter()
        filt._limiter = _mock_limiter(
            ip_allowed=True,
            ip_remaining=IP_REJECT_THRESHOLD - count,
            domain_allowed=True,
            domain_remaining=DOMAIN_REJECT_THRESHOLD - 10,
        )

        msg = _make_message()
        ctx = _make_context()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 3.0
        assert result.action == FilterAction.CONTINUE
        assert "IP" in result.reason

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_domain_over_score_threshold(self) -> None:
        """Domain count > DOMAIN_SCORE_THRESHOLD (100) but under reject → +2.0, CONTINUE."""
        count = DOMAIN_SCORE_THRESHOLD + 20  # 120
        filt = RateLimitFilter()
        filt._limiter = _mock_limiter(
            ip_allowed=True,
            ip_remaining=IP_REJECT_THRESHOLD - 5,
            domain_allowed=True,
            domain_remaining=DOMAIN_REJECT_THRESHOLD - count,
        )

        msg = _make_message()
        ctx = _make_context()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 2.0
        assert result.action == FilterAction.CONTINUE
        assert "Domain" in result.reason

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_ip_over_reject_threshold(self) -> None:
        """IP count exceeds reject threshold → REJECT."""
        filt = RateLimitFilter()
        filt._limiter = _mock_limiter(
            ip_allowed=False,  # check_rate returns False → over reject limit
            ip_remaining=0,  # count = IP_REJECT_THRESHOLD
            domain_allowed=True,
            domain_remaining=DOMAIN_REJECT_THRESHOLD - 10,
        )

        msg = _make_message()
        ctx = _make_context()
        result = await filt.evaluate(msg, ctx)

        assert result.action == FilterAction.REJECT
        assert "reject" in result.reason.lower() or "exceeded" in result.reason.lower()
        assert result.details["ip_limit"] == IP_REJECT_THRESHOLD

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_domain_over_reject_threshold(self) -> None:
        """Domain count exceeds reject threshold → REJECT."""
        filt = RateLimitFilter()
        filt._limiter = _mock_limiter(
            ip_allowed=True,
            ip_remaining=IP_REJECT_THRESHOLD - 5,
            domain_allowed=False,  # over reject limit
            domain_remaining=0,
        )

        msg = _make_message()
        ctx = _make_context()
        result = await filt.evaluate(msg, ctx)

        assert result.action == FilterAction.REJECT
        assert "domain" in result.reason.lower()
        assert result.details["domain_limit"] == DOMAIN_REJECT_THRESHOLD

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_both_over_score_thresholds(self) -> None:
        """Both IP and domain over score thresholds → combined 5.0, CONTINUE."""
        ip_count = IP_SCORE_THRESHOLD + 10  # 40
        domain_count = DOMAIN_SCORE_THRESHOLD + 50  # 150
        filt = RateLimitFilter()
        filt._limiter = _mock_limiter(
            ip_allowed=True,
            ip_remaining=IP_REJECT_THRESHOLD - ip_count,
            domain_allowed=True,
            domain_remaining=DOMAIN_REJECT_THRESHOLD - domain_count,
        )

        msg = _make_message()
        ctx = _make_context()
        result = await filt.evaluate(msg, ctx)

        assert result.score == pytest.approx(5.0)
        assert result.action == FilterAction.CONTINUE
        assert "IP" in result.reason
        assert "Domain" in result.reason

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_redis_unavailable_fails_open(self) -> None:
        """When Redis raises an exception the filter returns score 0.0."""
        limiter = MagicMock()
        limiter.check_rate = AsyncMock(side_effect=ConnectionError("redis down"))
        limiter.get_remaining = AsyncMock(side_effect=ConnectionError("redis down"))

        filt = RateLimitFilter()
        filt._limiter = limiter

        msg = _make_message()
        ctx = _make_context()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.0
        assert result.action == FilterAction.CONTINUE
        assert "unavailable" in result.reason.lower() or "skipped" in result.reason.lower()

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_empty_sender_skips_domain_check(self) -> None:
        """Bounce message (<> sender) should skip domain check entirely."""
        filt = RateLimitFilter()
        filt._limiter = _mock_limiter(
            ip_allowed=True,
            ip_remaining=IP_REJECT_THRESHOLD - 5,
            # Domain limiter should not be called for bounces;
            # if it were, these values would trigger a score.
            domain_allowed=True,
            domain_remaining=0,
        )

        msg = _make_message(sender="<>")
        ctx = _make_context(sender_domain="")
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.0
        assert result.action == FilterAction.CONTINUE
        # Domain count should be 0 (skipped)
        assert result.details["domain_count"] == 0

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_empty_sender_empty_string(self) -> None:
        """Empty string sender should also skip domain check."""
        filt = RateLimitFilter()
        filt._limiter = _mock_limiter(
            ip_allowed=True,
            ip_remaining=IP_REJECT_THRESHOLD - 5,
            domain_allowed=True,
            domain_remaining=0,
        )

        msg = _make_message(sender="")
        ctx = _make_context(sender_domain="")
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.0
        assert result.action == FilterAction.CONTINUE
        assert result.details["domain_count"] == 0

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_not_initialised_returns_zero(self) -> None:
        """If initialize() was never called the filter returns 0.0."""
        filt = RateLimitFilter()
        # _limiter is None

        msg = _make_message()
        ctx = _make_context()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.0
        assert result.action == FilterAction.CONTINUE

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_ip_reject_takes_priority_over_domain_reject(self) -> None:
        """When both IP and domain exceed reject limits, IP REJECT is returned first."""
        filt = RateLimitFilter()
        filt._limiter = _mock_limiter(
            ip_allowed=False,
            ip_remaining=0,
            domain_allowed=False,
            domain_remaining=0,
        )

        msg = _make_message()
        ctx = _make_context()
        result = await filt.evaluate(msg, ctx)

        assert result.action == FilterAction.REJECT
        # The IP reject should be hit first
        assert "IP" in result.reason or "ip" in result.details.get("ip", "")

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_score_at_exact_score_threshold_no_penalty(self) -> None:
        """Count exactly at the score threshold should NOT add score (> not >=)."""
        filt = RateLimitFilter()
        filt._limiter = _mock_limiter(
            ip_allowed=True,
            ip_remaining=IP_REJECT_THRESHOLD - IP_SCORE_THRESHOLD,  # count == 30
            domain_allowed=True,
            domain_remaining=DOMAIN_REJECT_THRESHOLD - DOMAIN_SCORE_THRESHOLD,  # count == 100
        )

        msg = _make_message()
        ctx = _make_context()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.0
        assert result.action == FilterAction.CONTINUE


# ===========================================================================
# RateLimitFilter lifecycle
# ===========================================================================


class TestRateLimitFilterLifecycle:
    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_initialize_creates_limiter(self) -> None:
        """initialize() should set up the RateLimiter instance."""
        mock_redis = AsyncMock()
        filt = RateLimitFilter(redis=mock_redis)
        await filt.initialize()

        assert filt._limiter is not None

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_initialize_from_env(self) -> None:
        """initialize() with no redis arg should create from REDIS_URL env."""
        with patch.dict("os.environ", {"REDIS_URL": "redis://test:6379/1"}):
            with patch("filter_service.filters.rate_limit.aioredis") as mock_aioredis:
                mock_conn = AsyncMock()
                mock_aioredis.from_url.return_value = mock_conn

                filt = RateLimitFilter()
                await filt.initialize()

                mock_aioredis.from_url.assert_called_once_with(
                    "redis://test:6379/1",
                    decode_responses=False,
                )
                assert filt._limiter is not None

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_shutdown_closes_redis(self) -> None:
        """shutdown() should close the Redis connection."""
        mock_redis = AsyncMock()
        filt = RateLimitFilter(redis=mock_redis)
        await filt.initialize()
        await filt.shutdown()

        mock_redis.aclose.assert_awaited_once()

    @pytest.mark.unit
    def test_name_and_weight(self) -> None:
        """Verify class-level name and weight attributes."""
        filt = RateLimitFilter()
        assert filt.name == "rate_limit"
        assert filt.weight == 1.0
