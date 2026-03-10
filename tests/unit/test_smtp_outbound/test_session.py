"""Unit tests for smtp_outbound.session — pure functions, enums, and rate limiting.

Tests:
- _parse_address(): same cases as inbound (shared logic, independent impl)
- _validate_address_syntax(): null sender, valid, too long, missing @
- SmtpOutboundSession._parse_command(): verb+arg, verb only, multi-word
- SmtpOutboundSession._extract_subject(): Subject header, no Subject, no separator
- SessionState enum values (8 states)
- Rate limiting: connection, user, mailbox limits and fail-open behaviour
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from smtp_outbound.session import (
    NON_PIPELINEABLE,
    SessionState,
    SmtpOutboundSession,
    _parse_address,
    _validate_address_syntax,
)

# =====================================================================
# _parse_address
# =====================================================================


class TestParseAddress:
    """Tests for _parse_address() in smtp_outbound.session."""

    @pytest.mark.unit
    def test_angle_bracket_address(self) -> None:
        assert _parse_address("<user@domain.com>") == "user@domain.com"

    @pytest.mark.unit
    def test_bare_address(self) -> None:
        assert _parse_address("user@domain.com") == "user@domain.com"

    @pytest.mark.unit
    def test_null_sender(self) -> None:
        assert _parse_address("<>") == ""

    @pytest.mark.unit
    def test_address_with_size_param(self) -> None:
        result = _parse_address("<user@domain.com> SIZE=1024")
        assert result == "user@domain.com"

    @pytest.mark.unit
    def test_empty_string_returns_none(self) -> None:
        assert _parse_address("") is None

    @pytest.mark.unit
    def test_whitespace_only_returns_none(self) -> None:
        assert _parse_address("   ") is None

    @pytest.mark.unit
    def test_display_name_with_angle_brackets(self) -> None:
        r"""Regex matches first \S+ token ('Alice'), not the angle bracket group."""
        result = _parse_address("Alice <alice@example.com>")
        # _ADDR_RE matches "Alice" as a bare \S+ before the angle brackets
        assert result == "Alice"


# =====================================================================
# _validate_address_syntax
# =====================================================================


class TestValidateAddressSyntax:
    """Tests for _validate_address_syntax() in smtp_outbound.session."""

    @pytest.mark.unit
    def test_null_sender_is_valid(self) -> None:
        assert _validate_address_syntax("") is True

    @pytest.mark.unit
    def test_normal_address_valid(self) -> None:
        assert _validate_address_syntax("user@domain.com") is True

    @pytest.mark.unit
    def test_missing_at_sign_invalid(self) -> None:
        assert _validate_address_syntax("userdomain.com") is False

    @pytest.mark.unit
    def test_too_long_invalid(self) -> None:
        # 252 + "@d.com" (5 chars) = 258 > 256
        address = "a" * 252 + "@d.com"
        assert len(address) == 258
        assert _validate_address_syntax(address) is False

    @pytest.mark.unit
    def test_exactly_256_valid(self) -> None:
        # 251 + "@b.cc" (5 chars) = 256
        address = "a" * 251 + "@b.cc"
        assert len(address) == 256
        assert _validate_address_syntax(address) is True

    @pytest.mark.unit
    def test_257_invalid(self) -> None:
        # 252 + "@b.cc" (5 chars) = 257
        address = "a" * 252 + "@b.cc"
        assert len(address) == 257
        assert _validate_address_syntax(address) is False


# =====================================================================
# SmtpOutboundSession._parse_command
# =====================================================================


class TestParseCommand:
    """Tests for SmtpOutboundSession._parse_command() (static method)."""

    @pytest.mark.unit
    def test_ehlo_with_domain(self) -> None:
        verb, arg = SmtpOutboundSession._parse_command("EHLO example.com")
        assert verb == "EHLO"
        assert arg == "example.com"

    @pytest.mark.unit
    def test_quit_no_argument(self) -> None:
        verb, arg = SmtpOutboundSession._parse_command("QUIT")
        assert verb == "QUIT"
        assert arg == ""

    @pytest.mark.unit
    def test_mail_from_full(self) -> None:
        verb, arg = SmtpOutboundSession._parse_command("MAIL FROM:<user@domain.com>")
        assert verb == "MAIL"
        assert arg == "FROM:<user@domain.com>"

    @pytest.mark.unit
    def test_auth_plain(self) -> None:
        verb, arg = SmtpOutboundSession._parse_command("AUTH PLAIN dGVzdA==")
        assert verb == "AUTH"
        assert arg == "PLAIN dGVzdA=="

    @pytest.mark.unit
    def test_case_insensitive_verb(self) -> None:
        verb, arg = SmtpOutboundSession._parse_command("auth login")
        assert verb == "AUTH"
        assert arg == "login"

    @pytest.mark.unit
    def test_empty_line(self) -> None:
        verb, arg = SmtpOutboundSession._parse_command("")
        assert verb == ""
        assert arg == ""

    @pytest.mark.unit
    def test_starttls(self) -> None:
        verb, arg = SmtpOutboundSession._parse_command("STARTTLS")
        assert verb == "STARTTLS"
        assert arg == ""


# =====================================================================
# SmtpOutboundSession._extract_subject
# =====================================================================


class TestExtractSubject:
    """Tests for SmtpOutboundSession._extract_subject() (static method)."""

    @pytest.mark.unit
    def test_subject_with_crlf_separator(self) -> None:
        raw = (
            b"From: sender@example.com\r\n"
            b"To: rcpt@example.com\r\n"
            b"Subject: Hello World\r\n"
            b"\r\n"
            b"Body text here"
        )
        assert SmtpOutboundSession._extract_subject(raw) == "Hello World"

    @pytest.mark.unit
    def test_subject_with_lf_separator(self) -> None:
        raw = b"From: sender@example.com\nSubject: Test Subject\n\nBody"
        assert SmtpOutboundSession._extract_subject(raw) == "Test Subject"

    @pytest.mark.unit
    def test_no_subject_header(self) -> None:
        raw = b"From: sender@example.com\r\nTo: rcpt@example.com\r\n\r\nBody text"
        assert SmtpOutboundSession._extract_subject(raw) is None

    @pytest.mark.unit
    def test_no_blank_line_separator(self) -> None:
        """No blank line → entire content is treated as headers."""
        raw = b"Subject: No Body Message"
        assert SmtpOutboundSession._extract_subject(raw) == "No Body Message"

    @pytest.mark.unit
    def test_subject_only_in_headers(self) -> None:
        """Subject header in body should not be returned."""
        raw = b"From: sender@example.com\r\n\r\nSubject: This Is In The Body"
        # No Subject in headers
        assert SmtpOutboundSession._extract_subject(raw) is None

    @pytest.mark.unit
    def test_subject_with_leading_whitespace(self) -> None:
        raw = b"Subject:   Spaces Before Text  \r\n\r\nBody"
        assert SmtpOutboundSession._extract_subject(raw) == "Spaces Before Text"

    @pytest.mark.unit
    def test_subject_case_insensitive_prefix(self) -> None:
        raw = b"subject: lowercase header\r\n\r\nBody"
        assert SmtpOutboundSession._extract_subject(raw) == "lowercase header"

    @pytest.mark.unit
    def test_empty_message(self) -> None:
        assert SmtpOutboundSession._extract_subject(b"") is None

    @pytest.mark.unit
    def test_subject_with_colon_in_value(self) -> None:
        """Subject value containing colons should be preserved."""
        raw = b"Subject: Re: Fw: Important: Urgent\r\n\r\nBody"
        # Only the first colon after "Subject" is used for the split
        # The code does line[8:].strip() which gives everything after "Subject:"
        assert SmtpOutboundSession._extract_subject(raw) == "Re: Fw: Important: Urgent"

    @pytest.mark.unit
    def test_multiple_subject_headers_returns_first(self) -> None:
        """If multiple Subject headers exist, the first one is returned."""
        raw = b"Subject: First\r\nSubject: Second\r\n\r\nBody"
        assert SmtpOutboundSession._extract_subject(raw) == "First"


# =====================================================================
# SessionState enum
# =====================================================================


class TestSessionState:
    """Tests for SessionState enum values (outbound has 8 states)."""

    @pytest.mark.unit
    def test_all_states_present(self) -> None:
        expected = {
            "CONNECTED",
            "GREETED",
            "TLS_ESTABLISHED",
            "GREETED_TLS",
            "AUTHENTICATED",
            "MAIL",
            "RCPT",
            "DATA",
        }
        actual = {s.value for s in SessionState}
        assert actual == expected

    @pytest.mark.unit
    def test_state_count(self) -> None:
        assert len(SessionState) == 8

    @pytest.mark.unit
    def test_connected(self) -> None:
        assert SessionState.CONNECTED.value == "CONNECTED"

    @pytest.mark.unit
    def test_tls_established(self) -> None:
        assert SessionState.TLS_ESTABLISHED.value == "TLS_ESTABLISHED"

    @pytest.mark.unit
    def test_greeted_tls(self) -> None:
        assert SessionState.GREETED_TLS.value == "GREETED_TLS"

    @pytest.mark.unit
    def test_authenticated(self) -> None:
        assert SessionState.AUTHENTICATED.value == "AUTHENTICATED"

    @pytest.mark.unit
    def test_data(self) -> None:
        assert SessionState.DATA.value == "DATA"


# =====================================================================
# NON_PIPELINEABLE set (outbound includes AUTH)
# =====================================================================


class TestNonPipelineable:
    """Tests for the NON_PIPELINEABLE frozenset in outbound session."""

    @pytest.mark.unit
    def test_auth_is_non_pipelineable(self) -> None:
        """AUTH is added in outbound (not present in inbound)."""
        assert "AUTH" in NON_PIPELINEABLE

    @pytest.mark.unit
    def test_ehlo_is_non_pipelineable(self) -> None:
        assert "EHLO" in NON_PIPELINEABLE

    @pytest.mark.unit
    def test_data_is_non_pipelineable(self) -> None:
        assert "DATA" in NON_PIPELINEABLE

    @pytest.mark.unit
    def test_starttls_is_non_pipelineable(self) -> None:
        assert "STARTTLS" in NON_PIPELINEABLE

    @pytest.mark.unit
    def test_quit_is_non_pipelineable(self) -> None:
        assert "QUIT" in NON_PIPELINEABLE

    @pytest.mark.unit
    def test_mail_is_pipelineable(self) -> None:
        assert "MAIL" not in NON_PIPELINEABLE

    @pytest.mark.unit
    def test_rcpt_is_pipelineable(self) -> None:
        assert "RCPT" not in NON_PIPELINEABLE


# =====================================================================
# Rate limiting
# =====================================================================


def _make_config() -> MagicMock:
    """Create a minimal mock SmtpOutboundConfig."""
    cfg = MagicMock()
    cfg.mail_hostname = "mail.example.com"
    cfg.smtp_max_message_size = 26_214_400
    cfg.smtp_max_recipients = 100
    cfg.submission_host = "0.0.0.0"
    cfg.submission_port = 587
    cfg.implicit_tls_port = 465
    cfg.submission_max_connections = 100
    cfg.submission_connection_timeout = 300
    cfg.auth_service_url = "http://auth:8000"
    return cfg


def _make_session(
    *,
    rate_limiter: MagicMock | None = None,
    peer: tuple[str, int] = ("192.168.1.10", 54321),
) -> SmtpOutboundSession:
    """Create a SmtpOutboundSession with mocked dependencies."""
    reader = AsyncMock(spec=asyncio.StreamReader)
    writer = MagicMock(spec=asyncio.StreamWriter)
    writer.get_extra_info.return_value = peer
    writer.write = MagicMock()
    writer.drain = AsyncMock()
    writer.is_closing.return_value = False
    writer.close = MagicMock()
    writer.wait_closed = AsyncMock()

    session = SmtpOutboundSession(
        reader=reader,
        writer=writer,
        session_id="test-session-001",
        config=_make_config(),
        kafka_producer=AsyncMock(),
        session_factory=MagicMock(),
        redis=AsyncMock(),
        ssl_context=None,
        implicit_tls=True,
        rate_limiter=rate_limiter,
    )
    return session


class TestConnectionRateLimit:
    """Tests for connection-level rate limiting in SmtpOutboundSession."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_connection_rate_exceeded_sends_421(self) -> None:
        """Over connection limit -> 421 response and session closed."""
        limiter = MagicMock()
        limiter.check_rate = AsyncMock(return_value=False)

        session = _make_session(rate_limiter=limiter)
        result = await session._check_connection_rate()

        assert result is False
        assert session._closed is True
        # Verify the 421 response was sent
        session._writer.write.assert_called()
        written = session._writer.write.call_args[0][0]
        assert b"421 4.7.0 Too many connections from your IP" in written

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_connection_rate_allowed(self) -> None:
        """Under connection limit -> allowed, session not closed."""
        limiter = MagicMock()
        limiter.check_rate = AsyncMock(return_value=True)

        session = _make_session(rate_limiter=limiter)
        result = await session._check_connection_rate()

        assert result is True
        assert session._closed is False

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_connection_rate_no_limiter_allows(self) -> None:
        """No rate limiter (None) -> fail open, connection allowed."""
        session = _make_session(rate_limiter=None)
        result = await session._check_connection_rate()

        assert result is True
        assert session._closed is False

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_connection_rate_redis_error_fails_open(self) -> None:
        """Rate limiter raises exception -> fail open."""
        limiter = MagicMock()
        limiter.check_rate = AsyncMock(side_effect=ConnectionError("Redis down"))

        session = _make_session(rate_limiter=limiter)
        result = await session._check_connection_rate()

        assert result is True
        assert session._closed is False


class TestMessageRateLimit:
    """Tests for per-user and per-mailbox message rate limiting."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_user_rate_exceeded_returns_451(self) -> None:
        """User message rate exceeded -> 451 response."""
        limiter = MagicMock()
        # First call is user rate -> denied
        limiter.check_rate = AsyncMock(return_value=False)

        session = _make_session(rate_limiter=limiter)
        session._authenticated_user_id = "user-123"

        result = await session._check_message_rates("sender@example.com")

        assert result == "451 4.7.1 Too many messages, try again later"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_mailbox_rate_exceeded_returns_451(self) -> None:
        """Mailbox message rate exceeded -> 451 response."""
        limiter = MagicMock()
        # User rate check passes, mailbox rate check fails
        limiter.check_rate = AsyncMock(side_effect=[True, False])

        session = _make_session(rate_limiter=limiter)
        session._authenticated_user_id = "user-123"

        result = await session._check_message_rates("sender@example.com")

        assert result == ("451 4.7.1 Too many messages from this mailbox, try again later")

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_under_all_limits_returns_none(self) -> None:
        """Both user and mailbox under limits -> None (allowed)."""
        limiter = MagicMock()
        limiter.check_rate = AsyncMock(return_value=True)

        session = _make_session(rate_limiter=limiter)
        session._authenticated_user_id = "user-123"

        result = await session._check_message_rates("sender@example.com")

        assert result is None

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_no_limiter_returns_none(self) -> None:
        """No rate limiter (None) -> fail open."""
        session = _make_session(rate_limiter=None)
        session._authenticated_user_id = "user-123"

        result = await session._check_message_rates("sender@example.com")

        assert result is None

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_redis_error_on_user_check_fails_open(self) -> None:
        """Redis error on user rate check -> fail open, proceed to mailbox."""
        limiter = MagicMock()
        # User rate raises, mailbox rate passes
        limiter.check_rate = AsyncMock(side_effect=[ConnectionError("Redis down"), True])

        session = _make_session(rate_limiter=limiter)
        session._authenticated_user_id = "user-123"

        result = await session._check_message_rates("sender@example.com")

        assert result is None

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_redis_error_on_mailbox_check_fails_open(self) -> None:
        """Redis error on mailbox rate check -> fail open."""
        limiter = MagicMock()
        # User rate passes, mailbox rate raises
        limiter.check_rate = AsyncMock(side_effect=[True, ConnectionError("Redis down")])

        session = _make_session(rate_limiter=limiter)
        session._authenticated_user_id = "user-123"

        result = await session._check_message_rates("sender@example.com")

        assert result is None
