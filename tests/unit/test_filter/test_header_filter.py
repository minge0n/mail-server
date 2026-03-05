"""Unit tests for filter_service.filters.header — header analysis filter.

All checks in this module are pure / static (no external dependencies),
so tests exercise direct function calls and the evaluate() coroutine
via in-memory email.message.Message objects.
"""

from __future__ import annotations

import email
import email.message

import pytest

from filter_service.filters.header import (
    HeaderFilter,
    _extract_domain,
    _is_suspicious_content_type,
)
from filter_service.pipeline import (
    FilterAction,
    FilterContext,
    IncomingMessage,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_message(
    raw: bytes,
    *,
    recipients: list[dict[str, str]] | None = None,
    subject: str | None = None,
) -> IncomingMessage:
    parsed = email.message_from_bytes(raw)
    if subject is None:
        subject = parsed.get("Subject", "") or ""
    return IncomingMessage(
        message_id="test-hdr-1",
        sender="sender@example.com",
        recipients=recipients or [{"address": "r@example.com"}],
        raw=raw,
        sender_ip="1.2.3.4",
        helo_domain="example.com",
        headers=parsed,
        subject=subject,
        size=len(raw),
    )


def _make_context() -> FilterContext:
    return FilterContext(
        config={},
        previous_results=[],
        filter_config={},
        sender_ip="1.2.3.4",
        sender_domain="example.com",
        helo_domain="example.com",
        correlation_id="test-corr",
    )


# ===========================================================================
# _extract_domain()
# ===========================================================================


class TestExtractDomain:
    @pytest.mark.unit
    def test_angle_bracket_format(self) -> None:
        assert _extract_domain("Alice <alice@Example.COM>") == "example.com"

    @pytest.mark.unit
    def test_bare_address(self) -> None:
        assert _extract_domain("bob@domain.org") == "domain.org"

    @pytest.mark.unit
    def test_no_at_sign(self) -> None:
        assert _extract_domain("no-domain") == ""

    @pytest.mark.unit
    def test_empty_string(self) -> None:
        assert _extract_domain("") == ""

    @pytest.mark.unit
    def test_angle_brackets_no_at(self) -> None:
        assert _extract_domain("<nodomain>") == ""


# ===========================================================================
# _is_suspicious_content_type()
# ===========================================================================


class TestIsSuspiciousContentType:
    @pytest.mark.unit
    def test_multipart_mixed_missing_boundary(self) -> None:
        """multipart/mixed declared but boundary token absent from body → suspicious."""
        ct = 'multipart/mixed; boundary="abc123"'
        raw = b"Subject: x\r\n\r\nplain body with no boundary marker"
        assert _is_suspicious_content_type(ct, raw) is True

    @pytest.mark.unit
    def test_multipart_mixed_valid_boundary(self) -> None:
        """Boundary present in body → not suspicious."""
        ct = 'multipart/mixed; boundary="abc123"'
        raw = b"Subject: x\r\n\r\n--abc123\r\nContent-Type: text/plain\r\n\r\nhi"
        assert _is_suspicious_content_type(ct, raw) is False

    @pytest.mark.unit
    def test_non_multipart_not_suspicious(self) -> None:
        ct = "text/plain; charset=utf-8"
        raw = b"Subject: x\r\n\r\nplain text"
        assert _is_suspicious_content_type(ct, raw) is False

    @pytest.mark.unit
    def test_empty_content_type(self) -> None:
        assert _is_suspicious_content_type("", b"body") is False

    @pytest.mark.unit
    def test_multipart_mixed_no_boundary_parameter(self) -> None:
        """multipart/mixed without a boundary param → no boundary_match → not suspicious."""
        ct = "multipart/mixed"
        raw = b"body"
        assert _is_suspicious_content_type(ct, raw) is False


# ===========================================================================
# HeaderFilter.evaluate()
# ===========================================================================


class TestHeaderFilterEvaluate:
    """Integration-style tests on the full evaluate() method."""

    @pytest.mark.unit
    async def test_missing_from_header(self) -> None:
        raw = (
            b"Date: Mon, 01 Jan 2024 00:00:00 +0000\r\n"
            b"Message-ID: <1@test>\r\nReceived: from x\r\n\r\nbody"
        )
        msg = _make_message(raw, subject="test subject")
        ctx = _make_context()

        filt = HeaderFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score >= 2.0  # _MISSING_FROM_SCORE
        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "missing_from" in checks

    @pytest.mark.unit
    async def test_missing_date_header(self) -> None:
        raw = b"From: user@test.com\r\nMessage-ID: <1@test>\r\nReceived: from x\r\n\r\nbody"
        msg = _make_message(raw, subject="test subject")
        ctx = _make_context()

        filt = HeaderFilter()
        result = await filt.evaluate(msg, ctx)

        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "missing_date" in checks

    @pytest.mark.unit
    async def test_missing_message_id(self) -> None:
        raw = (
            b"From: user@test.com\r\nDate: Mon, 01 Jan 2024 00:00:00 +0000\r\n"
            b"Received: from x\r\n\r\nbody"
        )
        msg = _make_message(raw, subject="test subject")
        ctx = _make_context()

        filt = HeaderFilter()
        result = await filt.evaluate(msg, ctx)

        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "missing_message_id" in checks

    @pytest.mark.unit
    async def test_from_reply_to_domain_mismatch(self) -> None:
        raw = (
            b"From: alice@example.com\r\n"
            b"Reply-To: alice@different.com\r\n"
            b"Date: Mon, 01 Jan 2024 00:00:00 +0000\r\n"
            b"Message-ID: <1@test>\r\n"
            b"Received: from x\r\n"
            b"\r\nbody"
        )
        msg = _make_message(raw, subject="test subject")
        ctx = _make_context()

        filt = HeaderFilter()
        result = await filt.evaluate(msg, ctx)

        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "from_reply_to_mismatch" in checks

    @pytest.mark.unit
    async def test_empty_subject(self) -> None:
        raw = (
            b"From: user@test.com\r\n"
            b"Date: Mon, 01 Jan 2024 00:00:00 +0000\r\n"
            b"Message-ID: <1@test>\r\n"
            b"Subject: \r\n"
            b"Received: from x\r\n"
            b"\r\nbody"
        )
        msg = _make_message(raw, subject="")
        ctx = _make_context()

        filt = HeaderFilter()
        result = await filt.evaluate(msg, ctx)

        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "empty_subject" in checks

    @pytest.mark.unit
    async def test_excessive_recipients(self) -> None:
        raw = (
            b"From: user@test.com\r\n"
            b"Date: Mon, 01 Jan 2024 00:00:00 +0000\r\n"
            b"Message-ID: <1@test>\r\n"
            b"Subject: hi\r\n"
            b"Received: from x\r\n"
            b"\r\nbody"
        )
        recipients = [{"address": f"r{i}@test.com"} for i in range(55)]
        msg = _make_message(raw, recipients=recipients, subject="hi")
        ctx = _make_context()

        filt = HeaderFilter()
        result = await filt.evaluate(msg, ctx)

        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "excessive_recipients" in checks

    @pytest.mark.unit
    async def test_excessive_received_headers(self) -> None:
        received_lines = b"".join(b"Received: from hop%d\r\n" % i for i in range(35))
        raw = (
            b"From: user@test.com\r\n"
            b"Date: Mon, 01 Jan 2024 00:00:00 +0000\r\n"
            b"Message-ID: <1@test>\r\n"
            b"Subject: hi\r\n" + received_lines + b"\r\nbody"
        )
        msg = _make_message(raw, subject="hi")
        ctx = _make_context()

        filt = HeaderFilter()
        result = await filt.evaluate(msg, ctx)

        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "excessive_received_headers" in checks

    @pytest.mark.unit
    async def test_no_received_headers(self) -> None:
        raw = (
            b"From: user@test.com\r\n"
            b"Date: Mon, 01 Jan 2024 00:00:00 +0000\r\n"
            b"Message-ID: <1@test>\r\n"
            b"Subject: hi\r\n"
            b"\r\nbody"
        )
        msg = _make_message(raw, subject="hi")
        ctx = _make_context()

        filt = HeaderFilter()
        result = await filt.evaluate(msg, ctx)

        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "no_received_headers" in checks

    @pytest.mark.unit
    async def test_clean_message_score_zero(self) -> None:
        """A well-formed message should produce score 0 and no findings."""
        raw = (
            b"From: user@test.com\r\n"
            b"Date: Mon, 01 Jan 2024 00:00:00 +0000\r\n"
            b"Message-ID: <abc@test.com>\r\n"
            b"Subject: Hello\r\n"
            b"Received: from mx.test.com\r\n"
            b"\r\nClean body"
        )
        msg = _make_message(raw, subject="Hello")
        ctx = _make_context()

        filt = HeaderFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.0
        assert result.action == FilterAction.CONTINUE
        assert result.details["findings"] == []
        assert result.reason == "Headers OK"
