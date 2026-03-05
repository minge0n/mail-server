"""Unit tests for smtp_outbound.queue — pure functions and constants.

Tests:
- QueueWorker._is_permanent_failure(): 5xx, 4xx, NXDOMAIN, no mx records, edge values
- RETRY_INTERVALS: 7 entries with expected values
- MAX_RETRIES == 7
"""

from __future__ import annotations

import pytest

from smtp_outbound.queue import MAX_RETRIES, RETRY_INTERVALS, QueueWorker

# =====================================================================
# QueueWorker._is_permanent_failure
# =====================================================================


class TestIsPermanentFailure:
    """Tests for QueueWorker._is_permanent_failure() (static method)."""

    # -- 5xx codes → permanent --

    @pytest.mark.unit
    def test_500_is_permanent(self) -> None:
        assert QueueWorker._is_permanent_failure(500, "Syntax error") is True

    @pytest.mark.unit
    def test_550_is_permanent(self) -> None:
        assert QueueWorker._is_permanent_failure(550, "Not found") is True

    @pytest.mark.unit
    def test_599_is_permanent(self) -> None:
        assert QueueWorker._is_permanent_failure(599, "Unknown error") is True

    @pytest.mark.unit
    def test_552_message_too_large(self) -> None:
        assert QueueWorker._is_permanent_failure(552, "Message too large") is True

    # -- 4xx codes → NOT permanent (temporary) --

    @pytest.mark.unit
    def test_400_is_not_permanent(self) -> None:
        assert QueueWorker._is_permanent_failure(400, "Try again") is False

    @pytest.mark.unit
    def test_421_is_not_permanent(self) -> None:
        assert QueueWorker._is_permanent_failure(421, "Service not available") is False

    @pytest.mark.unit
    def test_450_is_not_permanent(self) -> None:
        assert QueueWorker._is_permanent_failure(450, "Mailbox busy") is False

    @pytest.mark.unit
    def test_499_is_not_permanent(self) -> None:
        """499 is the upper boundary of 4xx — still temporary."""
        assert QueueWorker._is_permanent_failure(499, "Temporary error") is False

    # -- Edge values at 5xx boundary --

    @pytest.mark.unit
    def test_500_boundary_is_permanent(self) -> None:
        """500 is the first 5xx code — permanent."""
        assert QueueWorker._is_permanent_failure(500, "") is True

    @pytest.mark.unit
    def test_600_is_not_permanent(self) -> None:
        """600 is outside the 5xx range — not permanent (by code alone)."""
        assert QueueWorker._is_permanent_failure(600, "") is False

    # -- NXDOMAIN in error message → permanent --

    @pytest.mark.unit
    def test_nxdomain_in_error_is_permanent(self) -> None:
        assert QueueWorker._is_permanent_failure(0, "DNS: NXDOMAIN for example.com") is True

    @pytest.mark.unit
    def test_nxdomain_case_insensitive(self) -> None:
        """NXDOMAIN check is case-insensitive (error_msg.upper())."""
        assert QueueWorker._is_permanent_failure(0, "nxdomain") is True
        assert QueueWorker._is_permanent_failure(0, "Nxdomain") is True

    @pytest.mark.unit
    def test_nxdomain_with_4xx_code(self) -> None:
        """NXDOMAIN in error overrides the 4xx code (permanent)."""
        assert QueueWorker._is_permanent_failure(421, "NXDOMAIN") is True

    # -- "no mx records" in error message → permanent --

    @pytest.mark.unit
    def test_no_mx_records_is_permanent(self) -> None:
        assert QueueWorker._is_permanent_failure(0, "no mx records for domain") is True

    @pytest.mark.unit
    def test_no_mx_records_case_insensitive(self) -> None:
        """Check uses error_msg.lower()."""
        assert QueueWorker._is_permanent_failure(0, "No MX Records Found") is True

    @pytest.mark.unit
    def test_no_mx_records_with_4xx_code(self) -> None:
        """'no mx records' in error overrides the 4xx code."""
        assert QueueWorker._is_permanent_failure(450, "no mx records") is True

    # -- Connection error (code 0) → NOT permanent --

    @pytest.mark.unit
    def test_connection_error_code_0(self) -> None:
        """Code 0 with a generic error is NOT permanent."""
        assert QueueWorker._is_permanent_failure(0, "Connection refused") is False

    @pytest.mark.unit
    def test_code_0_empty_error(self) -> None:
        """Code 0 with empty error message → not permanent."""
        assert QueueWorker._is_permanent_failure(0, "") is False

    # -- Combined: code + message --

    @pytest.mark.unit
    def test_5xx_with_nxdomain(self) -> None:
        """Both conditions trigger permanent — still True."""
        assert QueueWorker._is_permanent_failure(550, "NXDOMAIN") is True

    @pytest.mark.unit
    def test_normal_temporary_failure(self) -> None:
        """Normal temporary failure message with 4xx code."""
        assert QueueWorker._is_permanent_failure(451, "Temporary internal error") is False


# =====================================================================
# RETRY_INTERVALS
# =====================================================================


class TestRetryIntervals:
    """Tests for RETRY_INTERVALS constant."""

    @pytest.mark.unit
    def test_seven_entries(self) -> None:
        assert len(RETRY_INTERVALS) == 7

    @pytest.mark.unit
    def test_first_interval_30_minutes(self) -> None:
        assert RETRY_INTERVALS[0] == 1800  # 30 * 60

    @pytest.mark.unit
    def test_second_interval_1_hour(self) -> None:
        assert RETRY_INTERVALS[1] == 3600  # 60 * 60

    @pytest.mark.unit
    def test_third_interval_4_hours(self) -> None:
        assert RETRY_INTERVALS[2] == 14400  # 4 * 3600

    @pytest.mark.unit
    def test_fourth_interval_12_hours(self) -> None:
        assert RETRY_INTERVALS[3] == 43200  # 12 * 3600

    @pytest.mark.unit
    def test_fifth_interval_24_hours(self) -> None:
        assert RETRY_INTERVALS[4] == 86400  # 24 * 3600

    @pytest.mark.unit
    def test_sixth_interval_48_hours(self) -> None:
        assert RETRY_INTERVALS[5] == 172800  # 48 * 3600

    @pytest.mark.unit
    def test_seventh_interval_48_hours(self) -> None:
        assert RETRY_INTERVALS[6] == 172800  # 48 * 3600

    @pytest.mark.unit
    def test_intervals_are_non_decreasing(self) -> None:
        """Retry intervals should be non-decreasing (exponential backoff)."""
        for i in range(1, len(RETRY_INTERVALS)):
            assert RETRY_INTERVALS[i] >= RETRY_INTERVALS[i - 1]

    @pytest.mark.unit
    def test_total_retry_time_approximately_5_5_days(self) -> None:
        """Total retry window is ~5.5 days (per docstring)."""
        total_seconds = sum(RETRY_INTERVALS)
        total_days = total_seconds / 86400
        # Should be approximately 5.5 days (5.37 days exactly)
        assert 5.0 <= total_days <= 6.0

    @pytest.mark.unit
    def test_all_intervals_positive(self) -> None:
        for interval in RETRY_INTERVALS:
            assert interval > 0


# =====================================================================
# MAX_RETRIES
# =====================================================================


class TestMaxRetries:
    """Tests for MAX_RETRIES constant."""

    @pytest.mark.unit
    def test_max_retries_is_7(self) -> None:
        assert MAX_RETRIES == 7

    @pytest.mark.unit
    def test_max_retries_equals_interval_count(self) -> None:
        assert len(RETRY_INTERVALS) == MAX_RETRIES
