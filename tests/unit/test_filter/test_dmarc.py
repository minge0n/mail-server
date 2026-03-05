"""Unit tests for pure functions in filter_service.filters.dmarc."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from filter_service.filters.dmarc import (
    _apply_policy,
    _extract_from_domain,
    _parse_dmarc_tags,
    _parse_pct,
    strip_own_auth_results,
)
from filter_service.pipeline import FilterAction

# ===========================================================================
# _parse_dmarc_tags()
# ===========================================================================


class TestParseDmarcTags:
    @pytest.mark.unit
    def test_basic_tag_parsing(self) -> None:
        record = "v=DMARC1; p=reject; rua=mailto:dmarc@example.com"
        tags = _parse_dmarc_tags(record)
        assert tags["v"] == "dmarc1"
        assert tags["p"] == "reject"
        assert tags["rua"] == "mailto:dmarc@example.com"

    @pytest.mark.unit
    def test_whitespace_handling(self) -> None:
        record = "  v = DMARC1 ;  p = none  ;  pct = 50  "
        tags = _parse_dmarc_tags(record)
        assert tags["v"] == "dmarc1"
        assert tags["p"] == "none"
        assert tags["pct"] == "50"

    @pytest.mark.unit
    def test_skips_entries_without_equals(self) -> None:
        record = "v=DMARC1; garbage; p=quarantine"
        tags = _parse_dmarc_tags(record)
        assert "garbage" not in tags
        assert tags["p"] == "quarantine"

    @pytest.mark.unit
    def test_all_common_tags(self) -> None:
        record = "v=DMARC1; p=reject; sp=quarantine; adkim=s; aspf=r; pct=100"
        tags = _parse_dmarc_tags(record)
        assert tags["p"] == "reject"
        assert tags["sp"] == "quarantine"
        assert tags["adkim"] == "s"
        assert tags["aspf"] == "r"
        assert tags["pct"] == "100"

    @pytest.mark.unit
    def test_keys_lowercased(self) -> None:
        record = "V=DMARC1; P=reject"
        tags = _parse_dmarc_tags(record)
        assert "v" in tags
        assert "p" in tags


# ===========================================================================
# _parse_pct()
# ===========================================================================


class TestParsePct:
    @pytest.mark.unit
    def test_valid_50(self) -> None:
        assert _parse_pct("50") == 50

    @pytest.mark.unit
    def test_invalid_abc_defaults_to_100(self) -> None:
        assert _parse_pct("abc") == 100

    @pytest.mark.unit
    def test_boundary_zero(self) -> None:
        assert _parse_pct("0") == 0

    @pytest.mark.unit
    def test_boundary_100(self) -> None:
        assert _parse_pct("100") == 100

    @pytest.mark.unit
    def test_negative_clamped_to_zero(self) -> None:
        assert _parse_pct("-10") == 0

    @pytest.mark.unit
    def test_over_100_clamped(self) -> None:
        assert _parse_pct("200") == 100

    @pytest.mark.unit
    def test_empty_string_defaults_to_100(self) -> None:
        assert _parse_pct("") == 100


# ===========================================================================
# _extract_from_domain()
# ===========================================================================


class TestExtractFromDomain:
    @pytest.mark.unit
    def test_angle_bracket_format(self) -> None:
        assert _extract_from_domain("Alice <alice@Example.COM>") == "example.com"

    @pytest.mark.unit
    def test_plain_format(self) -> None:
        assert _extract_from_domain("bob@domain.org") == "domain.org"

    @pytest.mark.unit
    def test_no_at_sign(self) -> None:
        assert _extract_from_domain("no-domain") == ""

    @pytest.mark.unit
    def test_empty_string(self) -> None:
        assert _extract_from_domain("") == ""

    @pytest.mark.unit
    def test_display_name_with_quotes(self) -> None:
        assert _extract_from_domain('"Alice B" <alice@test.org>') == "test.org"


# ===========================================================================
# strip_own_auth_results()
# ===========================================================================


class TestStripOwnAuthResults:
    @pytest.mark.unit
    def test_removes_matching_auth_results(self) -> None:
        raw = (
            b"From: user@test.com\n"
            b"Authentication-Results: mail.example.com; dmarc=pass\n"
            b" (p=none) header.from=test.com\n"
            b"Subject: hi\n"
            b"\n"
            b"body"
        )
        result = strip_own_auth_results(raw, "mail.example.com")
        decoded = result.decode("ascii", errors="replace")
        assert "Authentication-Results" not in decoded
        assert "dmarc=pass" not in decoded
        # Other headers must remain
        assert "From: user@test.com" in decoded
        assert "Subject: hi" in decoded

    @pytest.mark.unit
    def test_keeps_other_domain_auth_results(self) -> None:
        raw = b"Authentication-Results: other.com; dmarc=fail\nSubject: hi\n\nbody"
        result = strip_own_auth_results(raw, "mail.example.com")
        decoded = result.decode("ascii", errors="replace")
        assert "Authentication-Results: other.com" in decoded

    @pytest.mark.unit
    def test_removes_only_own_domain(self) -> None:
        raw = (
            b"Authentication-Results: mail.example.com; spf=pass\n"
            b"Authentication-Results: foreign.com; spf=fail\n"
            b"Subject: test\n"
            b"\n"
            b"body"
        )
        result = strip_own_auth_results(raw, "mail.example.com")
        decoded = result.decode("ascii", errors="replace")
        assert "foreign.com" in decoded
        assert "mail.example.com" not in decoded

    @pytest.mark.unit
    def test_handles_continuation_lines(self) -> None:
        raw = (
            b"Authentication-Results: mail.example.com;\n"
            b"\tdmarc=pass (p=none)\n"
            b"\theader.from=test.com\n"
            b"Subject: hi\n"
            b"\n"
            b"body"
        )
        result = strip_own_auth_results(raw, "mail.example.com")
        decoded = result.decode("ascii", errors="replace")
        assert "Authentication-Results" not in decoded
        assert "dmarc=pass" not in decoded

    @pytest.mark.unit
    def test_no_auth_results_passthrough(self) -> None:
        raw = b"From: user@test.com\nSubject: hi\n\nbody"
        result = strip_own_auth_results(raw, "mail.example.com")
        assert result == raw


# ===========================================================================
# _apply_policy()
# ===========================================================================


class TestApplyPolicy:
    @pytest.mark.unit
    def test_none_policy_returns_low_score(self) -> None:
        score, action = _apply_policy("none", 100)
        assert score == 0.5
        assert action == FilterAction.CONTINUE

    @pytest.mark.unit
    def test_reject_with_full_pct(self) -> None:
        """With pct=100, reject policy should always return REJECT action."""
        # Patch random so the roll is always <= pct
        with patch("filter_service.filters.dmarc.random.randint", return_value=50):
            score, action = _apply_policy("reject", 100)
        assert action == FilterAction.REJECT
        assert score == 0.0

    @pytest.mark.unit
    def test_reject_with_pct_not_applied(self) -> None:
        """When random roll exceeds pct, reject degrades to quarantine-like."""
        with patch("filter_service.filters.dmarc.random.randint", return_value=80):
            score, action = _apply_policy("reject", 30)
        # pct=30, roll=80 → 80 > 30 → apply_full_policy=False → quarantine-like
        assert action == FilterAction.CONTINUE
        assert score == 2.0

    @pytest.mark.unit
    def test_quarantine_with_full_pct(self) -> None:
        with patch("filter_service.filters.dmarc.random.randint", return_value=50):
            score, action = _apply_policy("quarantine", 100)
        assert action == FilterAction.CONTINUE
        assert score == 2.0

    @pytest.mark.unit
    def test_quarantine_with_pct_not_applied(self) -> None:
        """When pct not met, quarantine degrades to none-like."""
        with patch("filter_service.filters.dmarc.random.randint", return_value=90):
            score, action = _apply_policy("quarantine", 10)
        assert action == FilterAction.CONTINUE
        assert score == 0.5

    @pytest.mark.unit
    def test_unknown_policy_treated_as_none(self) -> None:
        score, action = _apply_policy("unknown", 100)
        assert score == 0.5
        assert action == FilterAction.CONTINUE

    @pytest.mark.unit
    def test_none_policy_ignores_pct(self) -> None:
        """The none policy always returns the same result regardless of pct."""
        score1, action1 = _apply_policy("none", 0)
        score2, action2 = _apply_policy("none", 100)
        assert score1 == score2 == 0.5
        assert action1 == action2 == FilterAction.CONTINUE
