"""Unit tests for imap_server.commands.search — pure search helper functions."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from imap_server.commands.search import _compare_date, _flatten_args

# ---------------------------------------------------------------------------
# _flatten_args
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestFlattenArgs:
    """Tests for _flatten_args() — recursive list flattening."""

    def test_flat_strings(self) -> None:
        result = _flatten_args(["ALL", "SEEN"])
        assert result == ["ALL", "SEEN"]

    def test_nested_list(self) -> None:
        result = _flatten_args(["ALL", ["FROM", "user@ex.com"]])
        assert result == ["ALL", "FROM", "user@ex.com"]

    def test_deeply_nested(self) -> None:
        result = _flatten_args(["a", ["b", ["c", ["d"]]]])
        assert result == ["a", "b", "c", "d"]

    def test_empty_list(self) -> None:
        result = _flatten_args([])
        assert result == []

    def test_empty_nested_list(self) -> None:
        result = _flatten_args([[]])
        assert result == []

    def test_mixed_types_coerced_to_str(self) -> None:
        # Non-string elements get converted via str()
        result = _flatten_args([42, [True]])
        assert result == ["42", "True"]

    def test_single_string(self) -> None:
        result = _flatten_args(["UNSEEN"])
        assert result == ["UNSEEN"]

    def test_preserves_order(self) -> None:
        result = _flatten_args(["c", ["b"], "a"])
        assert result == ["c", "b", "a"]


# ---------------------------------------------------------------------------
# _compare_date
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestCompareDate:
    """Tests for _compare_date() — date comparison for BEFORE/SINCE/ON."""

    def test_before_true(self) -> None:
        msg_date = datetime(2026, 1, 10, tzinfo=UTC)
        assert _compare_date(msg_date, "15-Jan-2026", "before") is True

    def test_before_false_same_day(self) -> None:
        msg_date = datetime(2026, 1, 15, tzinfo=UTC)
        assert _compare_date(msg_date, "15-Jan-2026", "before") is False

    def test_before_false_after(self) -> None:
        msg_date = datetime(2026, 1, 20, tzinfo=UTC)
        assert _compare_date(msg_date, "15-Jan-2026", "before") is False

    def test_since_true_same_day(self) -> None:
        # RFC 3501: SINCE means "on or after"
        msg_date = datetime(2026, 1, 15, tzinfo=UTC)
        assert _compare_date(msg_date, "15-Jan-2026", "since") is True

    def test_since_true_after(self) -> None:
        msg_date = datetime(2026, 2, 1, tzinfo=UTC)
        assert _compare_date(msg_date, "15-Jan-2026", "since") is True

    def test_since_false_before(self) -> None:
        msg_date = datetime(2026, 1, 10, tzinfo=UTC)
        assert _compare_date(msg_date, "15-Jan-2026", "since") is False

    def test_on_true(self) -> None:
        msg_date = datetime(2026, 3, 5, 14, 30, 0, tzinfo=UTC)
        assert _compare_date(msg_date, "05-Mar-2026", "on") is True

    def test_on_false(self) -> None:
        msg_date = datetime(2026, 3, 6, tzinfo=UTC)
        assert _compare_date(msg_date, "05-Mar-2026", "on") is False

    def test_on_ignores_time_component(self) -> None:
        # Even at 23:59, only the date part matters
        msg_date = datetime(2026, 3, 5, 23, 59, 59, tzinfo=UTC)
        assert _compare_date(msg_date, "05-Mar-2026", "on") is True

    def test_none_msg_date(self) -> None:
        assert _compare_date(None, "15-Jan-2026", "before") is False
        assert _compare_date(None, "15-Jan-2026", "since") is False
        assert _compare_date(None, "15-Jan-2026", "on") is False

    def test_invalid_date_string(self) -> None:
        msg_date = datetime(2026, 1, 10, tzinfo=UTC)
        assert _compare_date(msg_date, "not-a-date", "before") is False

    def test_invalid_month(self) -> None:
        msg_date = datetime(2026, 1, 10, tzinfo=UTC)
        assert _compare_date(msg_date, "10-Xyz-2026", "on") is False

    def test_unknown_op_returns_false(self) -> None:
        msg_date = datetime(2026, 1, 10, tzinfo=UTC)
        assert _compare_date(msg_date, "10-Jan-2026", "after") is False

    def test_empty_date_string(self) -> None:
        msg_date = datetime(2026, 1, 10, tzinfo=UTC)
        assert _compare_date(msg_date, "", "before") is False

    def test_boundary_year_end(self) -> None:
        msg_date = datetime(2025, 12, 31, tzinfo=UTC)
        assert _compare_date(msg_date, "01-Jan-2026", "before") is True

    def test_boundary_year_start(self) -> None:
        msg_date = datetime(2026, 1, 1, tzinfo=UTC)
        assert _compare_date(msg_date, "01-Jan-2026", "on") is True

    def test_naive_datetime(self) -> None:
        # datetime without tzinfo should still work (has .date() method)
        msg_date = datetime(2026, 6, 15)
        assert _compare_date(msg_date, "15-Jun-2026", "on") is True

    def test_before_across_months(self) -> None:
        msg_date = datetime(2024, 2, 28, tzinfo=UTC)
        assert _compare_date(msg_date, "01-Mar-2024", "before") is True

    def test_since_across_years(self) -> None:
        msg_date = datetime(2027, 1, 1, tzinfo=UTC)
        assert _compare_date(msg_date, "31-Dec-2026", "since") is True
