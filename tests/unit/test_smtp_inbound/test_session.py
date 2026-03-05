"""Unit tests for smtp_inbound.session — pure functions and enums.

Tests:
- _parse_address(): angle-bracket, bare, null sender, with params, None/empty
- _validate_address_syntax(): null sender, valid, too long, missing @
- SmtpInboundSession._parse_command(): verb+arg, verb only, multi-word arg
- SessionState enum values
- NON_PIPELINEABLE set membership
"""

from __future__ import annotations

import pytest

from smtp_inbound.session import (
    NON_PIPELINEABLE,
    SessionState,
    SmtpInboundSession,
    _parse_address,
    _validate_address_syntax,
)

# =====================================================================
# _parse_address
# =====================================================================


class TestParseAddress:
    """Tests for _parse_address()."""

    @pytest.mark.unit
    def test_angle_bracket_address(self) -> None:
        assert _parse_address("<user@domain.com>") == "user@domain.com"

    @pytest.mark.unit
    def test_bare_address(self) -> None:
        assert _parse_address("user@domain.com") == "user@domain.com"

    @pytest.mark.unit
    def test_null_sender_angle_brackets(self) -> None:
        """<> should parse to empty string (null sender for bounces)."""
        assert _parse_address("<>") == ""

    @pytest.mark.unit
    def test_address_with_size_param(self) -> None:
        """<user@domain.com> SIZE=1024 — only the address portion extracted."""
        result = _parse_address("<user@domain.com> SIZE=1024")
        assert result == "user@domain.com"

    @pytest.mark.unit
    def test_address_with_whitespace(self) -> None:
        """Whitespace around address inside angle brackets should be stripped."""
        result = _parse_address("< user@domain.com >")
        assert result == "user@domain.com"

    @pytest.mark.unit
    def test_empty_string_returns_none(self) -> None:
        """Empty string has no match → None."""
        assert _parse_address("") is None

    @pytest.mark.unit
    def test_whitespace_only_returns_none(self) -> None:
        """Whitespace-only string has no match → None."""
        assert _parse_address("   ") is None

    @pytest.mark.unit
    def test_multiple_angle_bracket_addresses(self) -> None:
        """Only the first match is returned."""
        result = _parse_address("<a@b.com> <c@d.com>")
        assert result == "a@b.com"

    @pytest.mark.unit
    def test_angle_bracket_with_display_name(self) -> None:
        """Display name before angle brackets — regex matches the angle bracket group."""
        result = _parse_address("John Doe <john@example.com>")
        # The regex _ADDR_RE matches the first occurrence: "John" as a bare \S+
        # This is by design — SMTP MAIL FROM/RCPT TO don't have display names
        # In practice, the argument is always "FROM:<addr>" not "FROM:Name <addr>"
        assert result == "John"


# =====================================================================
# _validate_address_syntax
# =====================================================================


class TestValidateAddressSyntax:
    """Tests for _validate_address_syntax()."""

    @pytest.mark.unit
    def test_null_sender_is_valid(self) -> None:
        """Empty string = null sender (<>) — valid for bounces."""
        assert _validate_address_syntax("") is True

    @pytest.mark.unit
    def test_normal_address_valid(self) -> None:
        assert _validate_address_syntax("user@domain.com") is True

    @pytest.mark.unit
    def test_address_with_subdomain(self) -> None:
        assert _validate_address_syntax("user@sub.domain.com") is True

    @pytest.mark.unit
    def test_missing_at_sign_invalid(self) -> None:
        assert _validate_address_syntax("userdomain.com") is False

    @pytest.mark.unit
    def test_too_long_address_invalid(self) -> None:
        """Addresses longer than 256 characters are rejected."""
        # 252 + "@d.com" (5 chars) = 257 > 256
        long_local = "a" * 252
        address = f"{long_local}@d.com"
        assert len(address) == 258
        assert _validate_address_syntax(address) is False

    @pytest.mark.unit
    def test_exactly_256_chars_valid(self) -> None:
        """256 characters is the limit — should be valid."""
        # 251 + "@b.cc" (5 chars) = 256
        local = "a" * 251
        address = f"{local}@b.cc"
        assert len(address) == 256
        assert _validate_address_syntax(address) is True

    @pytest.mark.unit
    def test_257_chars_invalid(self) -> None:
        """257 characters — just over the limit."""
        # 252 + "@b.cc" (5 chars) = 257
        local = "a" * 252
        address = f"{local}@b.cc"
        assert len(address) == 257
        assert _validate_address_syntax(address) is False

    @pytest.mark.unit
    def test_at_sign_only_valid(self) -> None:
        """Technically '@' alone passes the minimal check (has @, len <= 256)."""
        assert _validate_address_syntax("@") is True

    @pytest.mark.unit
    def test_local_only_invalid(self) -> None:
        """No @ sign — invalid."""
        assert _validate_address_syntax("localpart") is False


# =====================================================================
# SmtpInboundSession._parse_command
# =====================================================================


class TestParseCommand:
    """Tests for SmtpInboundSession._parse_command() (static method)."""

    @pytest.mark.unit
    def test_ehlo_with_domain(self) -> None:
        verb, arg = SmtpInboundSession._parse_command("EHLO example.com")
        assert verb == "EHLO"
        assert arg == "example.com"

    @pytest.mark.unit
    def test_quit_no_argument(self) -> None:
        verb, arg = SmtpInboundSession._parse_command("QUIT")
        assert verb == "QUIT"
        assert arg == ""

    @pytest.mark.unit
    def test_mail_from_full_argument(self) -> None:
        verb, arg = SmtpInboundSession._parse_command("MAIL FROM:<user@domain.com>")
        assert verb == "MAIL"
        assert arg == "FROM:<user@domain.com>"

    @pytest.mark.unit
    def test_mail_from_with_size_param(self) -> None:
        verb, arg = SmtpInboundSession._parse_command("MAIL FROM:<user@domain.com> SIZE=1024")
        assert verb == "MAIL"
        assert arg == "FROM:<user@domain.com> SIZE=1024"

    @pytest.mark.unit
    def test_rcpt_to(self) -> None:
        verb, arg = SmtpInboundSession._parse_command("RCPT TO:<a@b.com>")
        assert verb == "RCPT"
        assert arg == "TO:<a@b.com>"

    @pytest.mark.unit
    def test_case_insensitive_verb(self) -> None:
        """Verb is always uppercased."""
        verb, arg = SmtpInboundSession._parse_command("ehlo example.com")
        assert verb == "EHLO"
        assert arg == "example.com"

    @pytest.mark.unit
    def test_empty_line(self) -> None:
        verb, arg = SmtpInboundSession._parse_command("")
        assert verb == ""
        assert arg == ""

    @pytest.mark.unit
    def test_noop(self) -> None:
        verb, arg = SmtpInboundSession._parse_command("NOOP")
        assert verb == "NOOP"
        assert arg == ""

    @pytest.mark.unit
    def test_extra_whitespace_between_verb_and_arg(self) -> None:
        """split(None, 1) handles multiple spaces/tabs."""
        verb, arg = SmtpInboundSession._parse_command("EHLO    example.com")
        assert verb == "EHLO"
        assert arg == "example.com"

    @pytest.mark.unit
    def test_data_command(self) -> None:
        verb, arg = SmtpInboundSession._parse_command("DATA")
        assert verb == "DATA"
        assert arg == ""


# =====================================================================
# SessionState enum
# =====================================================================


class TestSessionState:
    """Tests for SessionState enum values."""

    @pytest.mark.unit
    def test_all_states_present(self) -> None:
        expected = {"CONNECTED", "GREETED", "MAIL", "RCPT", "DATA"}
        actual = {s.value for s in SessionState}
        assert actual == expected

    @pytest.mark.unit
    def test_state_count(self) -> None:
        assert len(SessionState) == 5

    @pytest.mark.unit
    def test_connected_state(self) -> None:
        assert SessionState.CONNECTED.value == "CONNECTED"

    @pytest.mark.unit
    def test_greeted_state(self) -> None:
        assert SessionState.GREETED.value == "GREETED"

    @pytest.mark.unit
    def test_data_state(self) -> None:
        assert SessionState.DATA.value == "DATA"


# =====================================================================
# NON_PIPELINEABLE set
# =====================================================================


class TestNonPipelineable:
    """Tests for the NON_PIPELINEABLE frozenset."""

    @pytest.mark.unit
    def test_ehlo_is_non_pipelineable(self) -> None:
        assert "EHLO" in NON_PIPELINEABLE

    @pytest.mark.unit
    def test_helo_is_non_pipelineable(self) -> None:
        assert "HELO" in NON_PIPELINEABLE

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
    def test_noop_is_non_pipelineable(self) -> None:
        assert "NOOP" in NON_PIPELINEABLE

    @pytest.mark.unit
    def test_mail_is_pipelineable(self) -> None:
        assert "MAIL" not in NON_PIPELINEABLE

    @pytest.mark.unit
    def test_rcpt_is_pipelineable(self) -> None:
        assert "RCPT" not in NON_PIPELINEABLE

    @pytest.mark.unit
    def test_rset_is_pipelineable(self) -> None:
        assert "RSET" not in NON_PIPELINEABLE

    @pytest.mark.unit
    def test_is_frozenset(self) -> None:
        assert isinstance(NON_PIPELINEABLE, frozenset)
