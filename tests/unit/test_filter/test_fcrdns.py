"""Unit tests for filter_service.filters.fcrdns (FCrDNS filter)."""

from __future__ import annotations

import email.message
from unittest.mock import AsyncMock, MagicMock, patch

import dns.asyncresolver
import dns.exception
import dns.name
import pytest

from filter_service.filters.fcrdns import (
    FcrdnsFilter,
    _SCORE_NO_FORWARD_MATCH,
    _SCORE_NO_PTR,
    _SCORE_PASS,
    _SCORE_SKIP,
)
from filter_service.pipeline import FilterAction, FilterContext, IncomingMessage

# ---------------------------------------------------------------------------
# Public IPs used for testing (must NOT be is_private / is_loopback).
# Avoid RFC 5737 TEST-NET (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24)
# and RFC 3849 documentation IPv6 (2001:db8::/32) — Python 3.11+ classifies
# them as private.
# ---------------------------------------------------------------------------

_PUB_IP4 = "8.8.8.8"
_PUB_IP4_ALT = "1.2.3.4"
_PUB_IP4_OTHER = "4.4.4.4"
_PUB_IP6 = "2607:f8b0:4004:800::200e"
_PUB_IP6_ALT = "2a00:1450:4001:831::200e"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_message(sender_ip: str = "8.8.8.8") -> IncomingMessage:
    """Create a minimal IncomingMessage for testing."""
    return IncomingMessage(
        message_id="test-msg-001",
        sender="user@example.com",
        recipients=[
            {"address": "recv@example.com", "mailbox_id": "m1", "folder": "INBOX"},
        ],
        raw=b"Subject: test\r\n\r\nbody",
        sender_ip=sender_ip,
        helo_domain="mail.example.com",
        headers=email.message.Message(),
        subject="test",
        size=30,
    )


def _make_context(sender_ip: str = "8.8.8.8") -> FilterContext:
    """Create a minimal FilterContext for testing."""
    return FilterContext(
        config={},
        previous_results=[],
        filter_config={},
        sender_ip=sender_ip,
        sender_domain="example.com",
        helo_domain="mail.example.com",
        correlation_id="test-corr-001",
    )


def _mock_ptr_answer(hostname: str) -> MagicMock:
    """Create a mock PTR DNS answer containing a single hostname."""
    rdata = MagicMock()
    rdata.target = dns.name.from_text(hostname + ".")
    answer = MagicMock()
    answer.__iter__ = lambda self: iter([rdata])
    return answer


def _mock_a_answer(ip_str: str) -> MagicMock:
    """Create a mock A/AAAA DNS answer containing a single IP."""
    rdata = MagicMock()
    rdata.to_text.return_value = ip_str
    answer = MagicMock()
    answer.__iter__ = lambda self: iter([rdata])
    return answer


# ---------------------------------------------------------------------------
# Tests — PTR not found
# ---------------------------------------------------------------------------


class TestFcrdnsNoPTR:
    """Cases where PTR lookup fails or returns no records."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_nxdomain_returns_no_ptr_score(self) -> None:
        """NXDOMAIN on PTR lookup → score 2.0."""
        filt = FcrdnsFilter()
        msg = _make_message(_PUB_IP4)
        ctx = _make_context(_PUB_IP4)

        mock_resolver = MagicMock()
        mock_resolver.lifetime = 5.0
        mock_resolver.resolve = AsyncMock(side_effect=dns.asyncresolver.NXDOMAIN())

        with patch(
            "filter_service.filters.fcrdns.dns.asyncresolver.Resolver",
            return_value=mock_resolver,
        ):
            result = await filt.evaluate(msg, ctx)

        assert result.score == _SCORE_NO_PTR
        assert result.action == FilterAction.CONTINUE
        assert "no_ptr" in result.details.get("fcrdns_result", "")

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_no_answer_returns_no_ptr_score(self) -> None:
        """NoAnswer on PTR lookup → score 2.0."""
        filt = FcrdnsFilter()
        msg = _make_message(_PUB_IP4_ALT)
        ctx = _make_context(_PUB_IP4_ALT)

        mock_resolver = MagicMock()
        mock_resolver.lifetime = 5.0
        mock_resolver.resolve = AsyncMock(
            side_effect=dns.asyncresolver.NoAnswer(response=MagicMock())
        )

        with patch(
            "filter_service.filters.fcrdns.dns.asyncresolver.Resolver",
            return_value=mock_resolver,
        ):
            result = await filt.evaluate(msg, ctx)

        assert result.score == _SCORE_NO_PTR
        assert result.action == FilterAction.CONTINUE


# ---------------------------------------------------------------------------
# Tests — PTR found, forward mismatch
# ---------------------------------------------------------------------------


class TestFcrdnsForwardMismatch:
    """PTR record exists but forward A/AAAA does not match the original IP."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_ptr_found_forward_mismatch(self) -> None:
        """PTR returns a hostname whose A record points elsewhere → score 1.5."""
        filt = FcrdnsFilter()
        msg = _make_message(_PUB_IP4)
        ctx = _make_context(_PUB_IP4)

        ptr_answer = _mock_ptr_answer("mail.example.com")
        # Forward lookup returns a different IP
        a_answer = _mock_a_answer(_PUB_IP4_OTHER)

        mock_resolver = MagicMock()
        mock_resolver.lifetime = 5.0
        mock_resolver.resolve = AsyncMock(side_effect=[ptr_answer, a_answer])

        with patch(
            "filter_service.filters.fcrdns.dns.asyncresolver.Resolver",
            return_value=mock_resolver,
        ):
            result = await filt.evaluate(msg, ctx)

        assert result.score == _SCORE_NO_FORWARD_MATCH
        assert result.action == FilterAction.CONTINUE
        assert result.details["fcrdns_result"] == "no_forward_match"
        assert result.details["ptr"] == "mail.example.com"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_ptr_found_forward_nxdomain(self) -> None:
        """PTR hostname doesn't exist in forward DNS → score 1.5."""
        filt = FcrdnsFilter()
        msg = _make_message(_PUB_IP4)
        ctx = _make_context(_PUB_IP4)

        ptr_answer = _mock_ptr_answer("ghost.example.com")

        mock_resolver = MagicMock()
        mock_resolver.lifetime = 5.0
        mock_resolver.resolve = AsyncMock(side_effect=[ptr_answer, dns.asyncresolver.NXDOMAIN()])

        with patch(
            "filter_service.filters.fcrdns.dns.asyncresolver.Resolver",
            return_value=mock_resolver,
        ):
            result = await filt.evaluate(msg, ctx)

        assert result.score == _SCORE_NO_FORWARD_MATCH
        assert result.action == FilterAction.CONTINUE


# ---------------------------------------------------------------------------
# Tests — FCrDNS pass
# ---------------------------------------------------------------------------


class TestFcrdnsPass:
    """PTR + forward confirmation succeeds."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_fcrdns_pass_ipv4(self) -> None:
        """PTR hostname resolves back to the original IPv4 → score -0.5."""
        filt = FcrdnsFilter()
        msg = _make_message(_PUB_IP4)
        ctx = _make_context(_PUB_IP4)

        ptr_answer = _mock_ptr_answer("mail.example.com")
        a_answer = _mock_a_answer(_PUB_IP4)

        mock_resolver = MagicMock()
        mock_resolver.lifetime = 5.0
        mock_resolver.resolve = AsyncMock(side_effect=[ptr_answer, a_answer])

        with patch(
            "filter_service.filters.fcrdns.dns.asyncresolver.Resolver",
            return_value=mock_resolver,
        ):
            result = await filt.evaluate(msg, ctx)

        assert result.score == _SCORE_PASS
        assert result.action == FilterAction.CONTINUE
        assert result.details["fcrdns_result"] == "pass"
        assert result.details["ptr"] == "mail.example.com"
        assert "pass" in result.headers.get("X-FCrDNS-Result", "")


# ---------------------------------------------------------------------------
# Tests — Private / loopback IPs
# ---------------------------------------------------------------------------


class TestFcrdnsPrivateIP:
    """Private and loopback IPs should be skipped with score 0.0."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_loopback_ipv4(self) -> None:
        """127.0.0.1 → skip, score 0.0."""
        filt = FcrdnsFilter()
        msg = _make_message("127.0.0.1")
        ctx = _make_context("127.0.0.1")

        result = await filt.evaluate(msg, ctx)

        assert result.score == _SCORE_SKIP
        assert result.action == FilterAction.CONTINUE
        assert result.details.get("fcrdns_result") == "skip"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_private_rfc1918(self) -> None:
        """10.0.0.1 → skip, score 0.0."""
        filt = FcrdnsFilter()
        msg = _make_message("10.0.0.1")
        ctx = _make_context("10.0.0.1")

        result = await filt.evaluate(msg, ctx)

        assert result.score == _SCORE_SKIP
        assert result.action == FilterAction.CONTINUE

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_private_192_168(self) -> None:
        """192.168.1.1 → skip, score 0.0."""
        filt = FcrdnsFilter()
        msg = _make_message("192.168.1.1")
        ctx = _make_context("192.168.1.1")

        result = await filt.evaluate(msg, ctx)

        assert result.score == _SCORE_SKIP
        assert result.action == FilterAction.CONTINUE

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_loopback_ipv6(self) -> None:
        """::1 → skip, score 0.0."""
        filt = FcrdnsFilter()
        msg = _make_message("::1")
        ctx = _make_context("::1")

        result = await filt.evaluate(msg, ctx)

        assert result.score == _SCORE_SKIP
        assert result.action == FilterAction.CONTINUE


# ---------------------------------------------------------------------------
# Tests — IPv6 addresses
# ---------------------------------------------------------------------------


class TestFcrdnsIPv6:
    """IPv6 specific scenarios."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_ipv6_fcrdns_pass(self) -> None:
        """IPv6 PTR + AAAA forward match → score -0.5."""
        filt = FcrdnsFilter()
        msg = _make_message(_PUB_IP6)
        ctx = _make_context(_PUB_IP6)

        ptr_answer = _mock_ptr_answer("mail6.example.com")
        aaaa_answer = _mock_a_answer(_PUB_IP6)

        mock_resolver = MagicMock()
        mock_resolver.lifetime = 5.0
        mock_resolver.resolve = AsyncMock(side_effect=[ptr_answer, aaaa_answer])

        with patch(
            "filter_service.filters.fcrdns.dns.asyncresolver.Resolver",
            return_value=mock_resolver,
        ):
            result = await filt.evaluate(msg, ctx)

        assert result.score == _SCORE_PASS
        assert result.details["fcrdns_result"] == "pass"
        assert result.details["ptr"] == "mail6.example.com"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_ipv6_no_ptr(self) -> None:
        """IPv6 with no PTR record → score 2.0."""
        filt = FcrdnsFilter()
        msg = _make_message(_PUB_IP6)
        ctx = _make_context(_PUB_IP6)

        mock_resolver = MagicMock()
        mock_resolver.lifetime = 5.0
        mock_resolver.resolve = AsyncMock(side_effect=dns.asyncresolver.NXDOMAIN())

        with patch(
            "filter_service.filters.fcrdns.dns.asyncresolver.Resolver",
            return_value=mock_resolver,
        ):
            result = await filt.evaluate(msg, ctx)

        assert result.score == _SCORE_NO_PTR
        assert result.details["fcrdns_result"] == "no_ptr"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_ipv6_forward_mismatch(self) -> None:
        """IPv6 PTR found but AAAA points elsewhere → score 1.5."""
        filt = FcrdnsFilter()
        msg = _make_message(_PUB_IP6)
        ctx = _make_context(_PUB_IP6)

        ptr_answer = _mock_ptr_answer("mail6.example.com")
        aaaa_answer = _mock_a_answer(_PUB_IP6_ALT)

        mock_resolver = MagicMock()
        mock_resolver.lifetime = 5.0
        mock_resolver.resolve = AsyncMock(side_effect=[ptr_answer, aaaa_answer])

        with patch(
            "filter_service.filters.fcrdns.dns.asyncresolver.Resolver",
            return_value=mock_resolver,
        ):
            result = await filt.evaluate(msg, ctx)

        assert result.score == _SCORE_NO_FORWARD_MATCH
        assert result.details["fcrdns_result"] == "no_forward_match"


# ---------------------------------------------------------------------------
# Tests — DNS timeout
# ---------------------------------------------------------------------------


class TestFcrdnsTimeout:
    """DNS timeout scenarios."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_ptr_timeout_treated_as_no_ptr(self) -> None:
        """DNS timeout on PTR lookup → treated as no PTR, score 2.0."""
        filt = FcrdnsFilter()
        msg = _make_message(_PUB_IP4)
        ctx = _make_context(_PUB_IP4)

        mock_resolver = MagicMock()
        mock_resolver.lifetime = 5.0
        mock_resolver.resolve = AsyncMock(side_effect=dns.exception.Timeout())

        with patch(
            "filter_service.filters.fcrdns.dns.asyncresolver.Resolver",
            return_value=mock_resolver,
        ):
            result = await filt.evaluate(msg, ctx)

        assert result.score == _SCORE_NO_PTR
        assert result.action == FilterAction.CONTINUE

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_forward_timeout_treated_as_mismatch(self) -> None:
        """DNS timeout on forward lookup → treated as forward mismatch, score 1.5."""
        filt = FcrdnsFilter()
        msg = _make_message(_PUB_IP4)
        ctx = _make_context(_PUB_IP4)

        ptr_answer = _mock_ptr_answer("mail.example.com")

        mock_resolver = MagicMock()
        mock_resolver.lifetime = 5.0
        mock_resolver.resolve = AsyncMock(side_effect=[ptr_answer, dns.exception.Timeout()])

        with patch(
            "filter_service.filters.fcrdns.dns.asyncresolver.Resolver",
            return_value=mock_resolver,
        ):
            result = await filt.evaluate(msg, ctx)

        assert result.score == _SCORE_NO_FORWARD_MATCH
        assert result.action == FilterAction.CONTINUE


# ---------------------------------------------------------------------------
# Tests — Edge cases
# ---------------------------------------------------------------------------


class TestFcrdnsEdgeCases:
    """Edge cases and boundary conditions."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_empty_sender_ip(self) -> None:
        """Empty sender IP → skip, score 0.0."""
        filt = FcrdnsFilter()
        msg = _make_message("")
        ctx = _make_context("")

        result = await filt.evaluate(msg, ctx)

        assert result.score == _SCORE_SKIP
        assert result.action == FilterAction.CONTINUE

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_invalid_sender_ip(self) -> None:
        """Unparseable sender IP → score 2.0 (treated as permerror)."""
        filt = FcrdnsFilter()
        msg = _make_message("not-an-ip")
        ctx = _make_context("not-an-ip")

        result = await filt.evaluate(msg, ctx)

        assert result.score == _SCORE_NO_PTR
        assert result.action == FilterAction.CONTINUE

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_filter_name_and_weight(self) -> None:
        """Verify filter metadata attributes."""
        filt = FcrdnsFilter()
        assert filt.name == "fcrdns"
        assert filt.weight == 1.0

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_initialize_and_shutdown(self) -> None:
        """initialize() and shutdown() should complete without error."""
        filt = FcrdnsFilter()
        await filt.initialize()
        await filt.shutdown()

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_always_returns_continue(self) -> None:
        """FCrDNS should always return CONTINUE regardless of outcome."""
        filt = FcrdnsFilter()
        msg = _make_message(_PUB_IP4)
        ctx = _make_context(_PUB_IP4)

        ptr_answer = _mock_ptr_answer("mail.example.com")
        a_answer = _mock_a_answer(_PUB_IP4)

        mock_resolver = MagicMock()
        mock_resolver.lifetime = 5.0
        mock_resolver.resolve = AsyncMock(side_effect=[ptr_answer, a_answer])

        with patch(
            "filter_service.filters.fcrdns.dns.asyncresolver.Resolver",
            return_value=mock_resolver,
        ):
            result = await filt.evaluate(msg, ctx)

        assert result.action == FilterAction.CONTINUE

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_header_present_on_pass(self) -> None:
        """X-FCrDNS-Result header should be set on pass."""
        filt = FcrdnsFilter()
        msg = _make_message(_PUB_IP4)
        ctx = _make_context(_PUB_IP4)

        ptr_answer = _mock_ptr_answer("mail.example.com")
        a_answer = _mock_a_answer(_PUB_IP4)

        mock_resolver = MagicMock()
        mock_resolver.lifetime = 5.0
        mock_resolver.resolve = AsyncMock(side_effect=[ptr_answer, a_answer])

        with patch(
            "filter_service.filters.fcrdns.dns.asyncresolver.Resolver",
            return_value=mock_resolver,
        ):
            result = await filt.evaluate(msg, ctx)

        assert "X-FCrDNS-Result" in result.headers
        header = result.headers["X-FCrDNS-Result"]
        assert "pass" in header
        assert _PUB_IP4 in header
        assert "mail.example.com" in header

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_header_present_on_no_ptr(self) -> None:
        """X-FCrDNS-Result header should be set on no PTR."""
        filt = FcrdnsFilter()
        msg = _make_message(_PUB_IP4)
        ctx = _make_context(_PUB_IP4)

        mock_resolver = MagicMock()
        mock_resolver.lifetime = 5.0
        mock_resolver.resolve = AsyncMock(side_effect=dns.asyncresolver.NXDOMAIN())

        with patch(
            "filter_service.filters.fcrdns.dns.asyncresolver.Resolver",
            return_value=mock_resolver,
        ):
            result = await filt.evaluate(msg, ctx)

        assert "X-FCrDNS-Result" in result.headers
        assert "fail" in result.headers["X-FCrDNS-Result"]
