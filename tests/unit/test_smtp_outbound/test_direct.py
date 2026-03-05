"""Unit tests for smtp_outbound.direct — pure functions and data classes.

Tests:
- _extract_code(): "250 OK" -> 250, "550 Not found" -> 550, short/empty strings
- _MxRecord ordering by priority
"""

from __future__ import annotations

import pytest

from smtp_outbound.direct import _extract_code, _MxRecord

# =====================================================================
# _extract_code
# =====================================================================


class TestExtractCode:
    """Tests for _extract_code()."""

    @pytest.mark.unit
    def test_250_ok(self) -> None:
        assert _extract_code("250 OK") == 250

    @pytest.mark.unit
    def test_550_not_found(self) -> None:
        assert _extract_code("550 Not found") == 550

    @pytest.mark.unit
    def test_354_start_data(self) -> None:
        assert _extract_code("354 Start mail input") == 354

    @pytest.mark.unit
    def test_220_banner(self) -> None:
        assert _extract_code("220 mail.example.com ESMTP") == 220

    @pytest.mark.unit
    def test_421_service_not_available(self) -> None:
        assert _extract_code("421 Service not available") == 421

    @pytest.mark.unit
    def test_multiline_response(self) -> None:
        """Extract code from the first line of a multi-line response."""
        assert _extract_code("250-mail.example.com\r\n250 OK") == 250

    @pytest.mark.unit
    def test_short_string_exactly_3_digits(self) -> None:
        assert _extract_code("250") == 250

    @pytest.mark.unit
    def test_short_string_2_chars(self) -> None:
        """String shorter than 3 characters → 0."""
        assert _extract_code("25") == 0

    @pytest.mark.unit
    def test_short_string_1_char(self) -> None:
        assert _extract_code("2") == 0

    @pytest.mark.unit
    def test_empty_string(self) -> None:
        assert _extract_code("") == 0

    @pytest.mark.unit
    def test_non_digit_prefix(self) -> None:
        """Non-digit characters at the start → 0."""
        assert _extract_code("OK 250") == 0

    @pytest.mark.unit
    def test_leading_whitespace(self) -> None:
        """Leading whitespace means first 3 chars aren't digits → 0."""
        assert _extract_code(" 250 OK") == 0

    @pytest.mark.unit
    def test_negative_looking_string(self) -> None:
        assert _extract_code("-550") == 0

    @pytest.mark.unit
    def test_only_digits(self) -> None:
        """Exactly 3 digits, no space after."""
        assert _extract_code("999") == 999


# =====================================================================
# _MxRecord ordering
# =====================================================================


class TestMxRecordOrdering:
    """Tests for _MxRecord dataclass ordering by priority."""

    @pytest.mark.unit
    def test_lower_priority_comes_first(self) -> None:
        mx1 = _MxRecord(priority=10, host="mx1.example.com")
        mx2 = _MxRecord(priority=20, host="mx2.example.com")
        assert mx1 < mx2

    @pytest.mark.unit
    def test_higher_priority_comes_last(self) -> None:
        mx1 = _MxRecord(priority=50, host="mx1.example.com")
        mx2 = _MxRecord(priority=10, host="mx2.example.com")
        assert mx1 > mx2

    @pytest.mark.unit
    def test_equal_priority(self) -> None:
        mx1 = _MxRecord(priority=10, host="mx1.example.com")
        mx2 = _MxRecord(priority=10, host="mx2.example.com")
        # Equal priority → both are "equal" in ordering
        assert not (mx1 < mx2)
        assert not (mx1 > mx2)
        assert mx1 <= mx2
        assert mx1 >= mx2

    @pytest.mark.unit
    def test_sorting(self) -> None:
        records = [
            _MxRecord(priority=30, host="mx3.example.com"),
            _MxRecord(priority=10, host="mx1.example.com"),
            _MxRecord(priority=20, host="mx2.example.com"),
        ]
        sorted_records = sorted(records)
        assert sorted_records[0].priority == 10
        assert sorted_records[1].priority == 20
        assert sorted_records[2].priority == 30

    @pytest.mark.unit
    def test_sorting_preserves_host(self) -> None:
        """Host is a non-comparison field (compare=False)."""
        records = [
            _MxRecord(priority=20, host="backup.example.com"),
            _MxRecord(priority=10, host="primary.example.com"),
        ]
        sorted_records = sorted(records)
        assert sorted_records[0].host == "primary.example.com"
        assert sorted_records[1].host == "backup.example.com"

    @pytest.mark.unit
    def test_priority_zero(self) -> None:
        mx = _MxRecord(priority=0, host="mx.example.com")
        mx_high = _MxRecord(priority=100, host="mx2.example.com")
        assert mx < mx_high

    @pytest.mark.unit
    def test_host_does_not_affect_comparison(self) -> None:
        """Even with different hosts, only priority matters for ordering."""
        mx_a = _MxRecord(priority=10, host="aaa.example.com")
        mx_z = _MxRecord(priority=10, host="zzz.example.com")
        # They should compare as equal since host is compare=False
        assert not (mx_a < mx_z)
        assert not (mx_a > mx_z)
