"""Unit tests for smtp_outbound.bounce — DSN / bounce generation (RFC 3464).

Tests:
- _classify_status(): nxdomain, mailbox full, not found, 5xx, 4xx
- _classify_action(): 5xx -> "failed", 4xx -> "delayed"
- _extract_original_headers(): CRLFCRLF separator, LFLF separator, no separator
- BounceGenerator.generate(): valid multipart/report structure, required headers
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from smtp_outbound.bounce import (
    BounceGenerator,
    _classify_action,
    _classify_status,
    _extract_original_headers,
)

# =====================================================================
# _classify_status
# =====================================================================


class TestClassifyStatus:
    """Tests for _classify_status()."""

    @pytest.mark.unit
    def test_nxdomain_in_error(self) -> None:
        result = _classify_status(0, "DNS lookup failed: NXDOMAIN")
        assert result == "5.1.2"  # domain_not_found

    @pytest.mark.unit
    def test_no_mx_records(self) -> None:
        result = _classify_status(0, "No MX records found for domain")
        assert result == "5.1.2"  # domain_not_found

    @pytest.mark.unit
    def test_mailbox_full(self) -> None:
        result = _classify_status(552, "Mailbox full / quota exceeded")
        assert result == "5.2.2"  # mailbox_full

    @pytest.mark.unit
    def test_mailbox_quota(self) -> None:
        result = _classify_status(452, "Mailbox quota exceeded")
        assert result == "5.2.2"  # mailbox_full

    @pytest.mark.unit
    def test_not_found(self) -> None:
        result = _classify_status(550, "Mailbox not found")
        assert result == "5.1.1"  # mailbox_not_found

    @pytest.mark.unit
    def test_does_not_exist(self) -> None:
        result = _classify_status(550, "User does not exist")
        assert result == "5.1.1"  # mailbox_not_found

    @pytest.mark.unit
    def test_timeout(self) -> None:
        result = _classify_status(0, "Connection timeout")
        assert result == "5.4.7"  # delivery_timeout

    @pytest.mark.unit
    def test_dns_failure(self) -> None:
        result = _classify_status(0, "DNS resolution failure")
        assert result == "5.4.4"  # dns_failure

    @pytest.mark.unit
    def test_connection_refused(self) -> None:
        result = _classify_status(0, "Connection refused by remote server")
        assert result == "4.4.1"  # connection_refused

    @pytest.mark.unit
    def test_connection_error(self) -> None:
        result = _classify_status(0, "Connection error to MX")
        assert result == "4.4.1"  # connection_refused

    @pytest.mark.unit
    def test_generic_5xx_code(self) -> None:
        """5xx code with no keyword match → generic_permanent."""
        result = _classify_status(554, "Transaction failed")
        assert result == "5.0.0"  # generic_permanent

    @pytest.mark.unit
    def test_generic_4xx_code(self) -> None:
        """4xx code with no keyword match → generic_temporary."""
        result = _classify_status(451, "Temporary service error")
        assert result == "4.0.0"  # generic_temporary

    @pytest.mark.unit
    def test_code_0_no_keywords(self) -> None:
        """Code 0, no keyword matches → generic_permanent (fallback)."""
        result = _classify_status(0, "Something happened")
        assert result == "5.0.0"

    @pytest.mark.unit
    def test_nxdomain_takes_priority_over_5xx(self) -> None:
        """Keyword match is checked before code-based classification."""
        result = _classify_status(550, "NXDOMAIN")
        assert result == "5.1.2"  # domain_not_found, not generic_permanent


# =====================================================================
# _classify_action
# =====================================================================


class TestClassifyAction:
    """Tests for _classify_action()."""

    @pytest.mark.unit
    def test_5xx_is_failed(self) -> None:
        assert _classify_action(550) == "failed"

    @pytest.mark.unit
    def test_500_is_failed(self) -> None:
        assert _classify_action(500) == "failed"

    @pytest.mark.unit
    def test_599_is_failed(self) -> None:
        assert _classify_action(599) == "failed"

    @pytest.mark.unit
    def test_4xx_is_delayed(self) -> None:
        assert _classify_action(450) == "delayed"

    @pytest.mark.unit
    def test_400_is_delayed(self) -> None:
        assert _classify_action(400) == "delayed"

    @pytest.mark.unit
    def test_499_is_delayed(self) -> None:
        assert _classify_action(499) == "delayed"

    @pytest.mark.unit
    def test_code_0_is_failed(self) -> None:
        """Code 0 (connection error) falls through to default → 'failed'."""
        assert _classify_action(0) == "failed"

    @pytest.mark.unit
    def test_250_is_failed(self) -> None:
        """250 (success code) is outside 4xx/5xx → default 'failed'."""
        assert _classify_action(250) == "failed"

    @pytest.mark.unit
    def test_600_is_failed(self) -> None:
        """600 is outside both ranges → default 'failed'."""
        assert _classify_action(600) == "failed"


# =====================================================================
# _extract_original_headers
# =====================================================================


class TestExtractOriginalHeaders:
    """Tests for _extract_original_headers()."""

    @pytest.mark.unit
    def test_crlf_separator(self) -> None:
        raw = (
            b"From: sender@example.com\r\n"
            b"To: rcpt@example.com\r\n"
            b"Subject: Test\r\n"
            b"\r\n"
            b"Body text should not be included"
        )
        result = _extract_original_headers(raw)
        assert "From: sender@example.com" in result
        assert "Subject: Test" in result
        assert "Body text" not in result

    @pytest.mark.unit
    def test_lf_separator(self) -> None:
        raw = b"From: sender@example.com\nSubject: Test\n\nBody"
        result = _extract_original_headers(raw)
        assert "From: sender@example.com" in result
        assert "Subject: Test" in result
        assert "Body" not in result

    @pytest.mark.unit
    def test_no_separator_returns_all(self) -> None:
        """No blank line → everything is treated as headers."""
        raw = b"From: sender@example.com\r\nSubject: No Body"
        result = _extract_original_headers(raw)
        assert "From: sender@example.com" in result
        assert "Subject: No Body" in result

    @pytest.mark.unit
    def test_empty_message(self) -> None:
        result = _extract_original_headers(b"")
        assert result == ""

    @pytest.mark.unit
    def test_only_body_separator(self) -> None:
        """Message starts with blank line → empty headers."""
        raw = b"\r\n\r\nBody only"
        result = _extract_original_headers(raw)
        assert result == ""

    @pytest.mark.unit
    def test_binary_safe_decode(self) -> None:
        """Non-UTF-8 bytes should be handled gracefully (errors='replace')."""
        raw = b"Subject: \xff\xfe test\r\n\r\nBody"
        result = _extract_original_headers(raw)
        assert "Subject:" in result


# =====================================================================
# BounceGenerator.generate
# =====================================================================


class TestBounceGeneratorGenerate:
    """Tests for BounceGenerator.generate()."""

    @pytest.fixture()
    def generator(self) -> BounceGenerator:
        """Create a BounceGenerator with a mock config."""
        config = MagicMock()
        config.mail_hostname = "mail.example.com"
        return BounceGenerator(config)

    @pytest.fixture()
    def sample_original(self) -> bytes:
        return (
            b"From: user@example.com\r\n"
            b"To: rcpt@other.com\r\n"
            b"Subject: Original Message\r\n"
            b"\r\n"
            b"Original body"
        )

    @pytest.mark.unit
    def test_returns_bytes(self, generator: BounceGenerator, sample_original: bytes) -> None:
        result = generator.generate(
            original_sender="user@example.com",
            original_recipient="rcpt@other.com",
            original_message=sample_original,
            error_message="550 Mailbox not found",
            response_code=550,
        )
        assert isinstance(result, bytes)

    @pytest.mark.unit
    def test_contains_multipart_report(
        self, generator: BounceGenerator, sample_original: bytes
    ) -> None:
        result = generator.generate(
            original_sender="user@example.com",
            original_recipient="rcpt@other.com",
            original_message=sample_original,
            error_message="550 Mailbox not found",
            response_code=550,
        )
        decoded = result.decode("utf-8", errors="replace")
        assert "multipart/report" in decoded

    @pytest.mark.unit
    def test_contains_delivery_status(
        self, generator: BounceGenerator, sample_original: bytes
    ) -> None:
        result = generator.generate(
            original_sender="user@example.com",
            original_recipient="rcpt@other.com",
            original_message=sample_original,
            error_message="550 Mailbox not found",
            response_code=550,
        )
        decoded = result.decode("utf-8", errors="replace")
        assert "delivery-status" in decoded

    @pytest.mark.unit
    def test_from_header(self, generator: BounceGenerator, sample_original: bytes) -> None:
        result = generator.generate(
            original_sender="user@example.com",
            original_recipient="rcpt@other.com",
            original_message=sample_original,
            error_message="Delivery failed",
            response_code=550,
        )
        decoded = result.decode("utf-8", errors="replace")
        assert "mailer-daemon@mail.example.com" in decoded

    @pytest.mark.unit
    def test_to_header(self, generator: BounceGenerator, sample_original: bytes) -> None:
        result = generator.generate(
            original_sender="user@example.com",
            original_recipient="rcpt@other.com",
            original_message=sample_original,
            error_message="Delivery failed",
            response_code=550,
        )
        decoded = result.decode("utf-8", errors="replace")
        assert "user@example.com" in decoded

    @pytest.mark.unit
    def test_subject_header(self, generator: BounceGenerator, sample_original: bytes) -> None:
        result = generator.generate(
            original_sender="user@example.com",
            original_recipient="rcpt@other.com",
            original_message=sample_original,
            error_message="Delivery failed",
            response_code=550,
        )
        decoded = result.decode("utf-8", errors="replace")
        assert "Undelivered Mail Returned to Sender" in decoded

    @pytest.mark.unit
    def test_auto_submitted_header(
        self, generator: BounceGenerator, sample_original: bytes
    ) -> None:
        result = generator.generate(
            original_sender="user@example.com",
            original_recipient="rcpt@other.com",
            original_message=sample_original,
            error_message="Delivery failed",
            response_code=550,
        )
        decoded = result.decode("utf-8", errors="replace")
        assert "auto-replied" in decoded

    @pytest.mark.unit
    def test_mime_version_header(self, generator: BounceGenerator, sample_original: bytes) -> None:
        result = generator.generate(
            original_sender="user@example.com",
            original_recipient="rcpt@other.com",
            original_message=sample_original,
            error_message="Delivery failed",
            response_code=550,
        )
        decoded = result.decode("utf-8", errors="replace")
        assert "MIME-Version: 1.0" in decoded

    @pytest.mark.unit
    def test_contains_original_recipient(
        self, generator: BounceGenerator, sample_original: bytes
    ) -> None:
        """The DSN body should reference the failed recipient."""
        result = generator.generate(
            original_sender="user@example.com",
            original_recipient="rcpt@other.com",
            original_message=sample_original,
            error_message="Mailbox not found",
            response_code=550,
        )
        decoded = result.decode("utf-8", errors="replace")
        assert "rcpt@other.com" in decoded

    @pytest.mark.unit
    def test_contains_reporting_mta(
        self, generator: BounceGenerator, sample_original: bytes
    ) -> None:
        result = generator.generate(
            original_sender="user@example.com",
            original_recipient="rcpt@other.com",
            original_message=sample_original,
            error_message="Delivery failed",
            response_code=550,
        )
        decoded = result.decode("utf-8", errors="replace")
        assert "Reporting-MTA" in decoded
        assert "mail.example.com" in decoded

    @pytest.mark.unit
    def test_contains_status_code(self, generator: BounceGenerator, sample_original: bytes) -> None:
        result = generator.generate(
            original_sender="user@example.com",
            original_recipient="rcpt@other.com",
            original_message=sample_original,
            error_message="Mailbox not found",
            response_code=550,
        )
        decoded = result.decode("utf-8", errors="replace")
        # "not found" → 5.1.1
        assert "5.1.1" in decoded

    @pytest.mark.unit
    def test_contains_original_headers(
        self, generator: BounceGenerator, sample_original: bytes
    ) -> None:
        """Part 3 should include original message headers."""
        result = generator.generate(
            original_sender="user@example.com",
            original_recipient="rcpt@other.com",
            original_message=sample_original,
            error_message="Delivery failed",
            response_code=550,
        )
        decoded = result.decode("utf-8", errors="replace")
        assert "Subject: Original Message" in decoded

    @pytest.mark.unit
    def test_contains_human_readable_explanation(
        self, generator: BounceGenerator, sample_original: bytes
    ) -> None:
        """Part 1 should contain human-readable text."""
        result = generator.generate(
            original_sender="user@example.com",
            original_recipient="rcpt@other.com",
            original_message=sample_original,
            error_message="Delivery failed",
            response_code=550,
        )
        decoded = result.decode("utf-8", errors="replace")
        assert "could not" in decoded.lower() or "mail system" in decoded.lower()
