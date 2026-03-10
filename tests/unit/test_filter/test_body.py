"""Unit tests for filter_service.filters.body — body/content analysis filter.

All checks are pure / static (no external dependencies), so tests build
in-memory MIME messages and exercise the evaluate() coroutine directly.
"""

from __future__ import annotations

import email
import email.message
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import pytest

from filter_service.filters.body import BodyFilter
from filter_service.pipeline import FilterAction, FilterContext, IncomingMessage

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_message(
    raw: bytes,
    *,
    recipients: list[dict[str, str]] | None = None,
    subject: str | None = None,
) -> IncomingMessage:
    """Build an IncomingMessage from raw bytes."""
    parsed = email.message_from_bytes(raw)
    if subject is None:
        subject = parsed.get("Subject", "") or ""
    return IncomingMessage(
        message_id="test-body-1",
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


def _build_plain_email(body: str, subject: str = "Test") -> bytes:
    """Build a simple text/plain email and return raw bytes."""
    msg = MIMEText(body, "plain", "utf-8")
    msg["From"] = "sender@example.com"
    msg["To"] = "r@example.com"
    msg["Subject"] = subject
    return msg.as_bytes()


def _build_html_email(
    html_body: str,
    *,
    text_body: str | None = None,
    subject: str = "Test",
) -> bytes:
    """Build an HTML email, optionally multipart/alternative with text/plain."""
    if text_body is not None:
        msg = MIMEMultipart("alternative")
        msg.attach(MIMEText(text_body, "plain", "utf-8"))
        msg.attach(MIMEText(html_body, "html", "utf-8"))
    else:
        msg = MIMEText(html_body, "html", "utf-8")
    msg["From"] = "sender@example.com"
    msg["To"] = "r@example.com"
    msg["Subject"] = subject
    return msg.as_bytes()


def _build_attachment_email(
    filenames: list[str],
    *,
    body: str = "See attached.",
    subject: str = "Test",
) -> bytes:
    """Build a multipart/mixed email with text body and file attachments."""
    msg = MIMEMultipart("mixed")
    msg["From"] = "sender@example.com"
    msg["To"] = "r@example.com"
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    for filename in filenames:
        part = MIMEBase("application", "octet-stream")
        part.set_payload(b"\x00" * 16)
        part.add_header("Content-Disposition", "attachment", filename=filename)
        msg.attach(part)

    return msg.as_bytes()


# ===========================================================================
# BodyFilter.evaluate() — individual checks
# ===========================================================================


class TestBodyFilterClean:
    """Clean messages should produce score 0."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_plain_text_no_issues(self) -> None:
        raw = _build_plain_email("Hello, this is a normal email body with some text.")
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.0
        assert result.action == FilterAction.CONTINUE
        assert result.details["findings"] == []
        assert result.reason == "Body content OK"


class TestEmptyBody:
    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_empty_body_scores(self) -> None:
        """An email with no text content should score 1.0 for empty_body."""
        raw = (
            b"From: sender@example.com\r\n"
            b"To: r@example.com\r\n"
            b"Subject: Test\r\n"
            b"Content-Type: text/plain; charset=utf-8\r\n"
            b"\r\n"
        )
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 1.0
        checks = [f["check"] for f in result.details["findings"]]
        assert "empty_body" in checks
        assert result.action == FilterAction.CONTINUE


class TestExcessiveUppercase:
    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_all_uppercase_text(self) -> None:
        """Text that is >60% uppercase should score 1.0."""
        raw = _build_plain_email("THIS IS ALL UPPERCASE TEXT SHOUTING AT YOU")
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 1.0
        checks = [f["check"] for f in result.details["findings"]]
        assert "excessive_uppercase" in checks

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_normal_case_no_flag(self) -> None:
        """Normal mixed-case text should not trigger the uppercase check."""
        raw = _build_plain_email("This is a normal sentence with mixed case.")
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        checks = [f["check"] for f in result.details["findings"]]
        assert "excessive_uppercase" not in checks


class TestExcessiveUrls:
    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_html_with_many_urls(self) -> None:
        """HTML with >10 URLs should score 0.5."""
        links = " ".join(f"http://example{i}.com/page" for i in range(15))
        html = f"<html><body><p>{links}</p></body></html>"
        raw = _build_html_email(html, text_body="text fallback")
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.5
        checks = [f["check"] for f in result.details["findings"]]
        assert "excessive_urls" in checks

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_few_urls_no_flag(self) -> None:
        """A few URLs should not trigger the check."""
        html = "<p>Visit http://example.com and http://test.com</p>"
        raw = _build_html_email(html, text_body="text")
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        checks = [f["check"] for f in result.details["findings"]]
        assert "excessive_urls" not in checks


class TestHtmlOnly:
    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_html_only_no_text_plain(self) -> None:
        """HTML-only email (no text/plain part) should score 0.5."""
        raw = _build_html_email("<html><body><p>Hello</p></body></html>")
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.5
        checks = [f["check"] for f in result.details["findings"]]
        assert "html_only" in checks

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_multipart_alternative_no_flag(self) -> None:
        """multipart/alternative with both text and HTML should not trigger."""
        raw = _build_html_email(
            "<html><body><p>Hello</p></body></html>",
            text_body="Hello",
        )
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        checks = [f["check"] for f in result.details["findings"]]
        assert "html_only" not in checks


class TestDangerousAttachments:
    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_single_exe_attachment(self) -> None:
        """A single .exe attachment should score 3.0."""
        raw = _build_attachment_email(["malware.exe"])
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 3.0
        checks = [f["check"] for f in result.details["findings"]]
        assert "dangerous_attachment" in checks

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_multiple_dangerous_attachments_capped(self) -> None:
        """Multiple dangerous attachments should be capped at 5.0 total."""
        raw = _build_attachment_email(["a.exe", "b.bat", "c.scr"])
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        # 3 × 3.0 = 9.0, but capped to 5.0
        assert result.score == 5.0

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_safe_attachment_no_flag(self) -> None:
        """A safe attachment (.pdf) should not trigger the check."""
        raw = _build_attachment_email(["document.pdf"])
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        checks = [f["check"] for f in result.details["findings"]]
        assert "dangerous_attachment" not in checks

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_all_dangerous_extensions(self) -> None:
        """Each known dangerous extension should be detected."""
        dangerous_exts = [
            ".exe",
            ".bat",
            ".scr",
            ".js",
            ".vbs",
            ".cmd",
            ".com",
            ".pif",
            ".msi",
            ".ps1",
            ".wsf",
            ".hta",
        ]
        for ext in dangerous_exts:
            raw = _build_attachment_email([f"file{ext}"])
            msg = _make_message(raw)
            ctx = _make_context()

            filt = BodyFilter()
            result = await filt.evaluate(msg, ctx)

            checks = [f["check"] for f in result.details["findings"]]
            assert "dangerous_attachment" in checks, f"Extension {ext} not detected"


class TestHiddenText:
    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_color_white_hidden_text(self) -> None:
        """HTML with color:white should score 1.5 for hidden_text."""
        html = '<html><body><p style="color:white">hidden</p></body></html>'
        raw = _build_html_email(html, text_body="visible text")
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 1.5
        checks = [f["check"] for f in result.details["findings"]]
        assert "hidden_text" in checks

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_color_fff_hidden_text(self) -> None:
        """HTML with color:#fff should score 1.5."""
        html = '<html><body><span style="color:#fff">sneaky</span></body></html>'
        raw = _build_html_email(html, text_body="visible")
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        checks = [f["check"] for f in result.details["findings"]]
        assert "hidden_text" in checks

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_color_ffffff_hidden_text(self) -> None:
        """HTML with color:#ffffff should score 1.5."""
        html = '<html><body><span style="color:#ffffff">sneaky</span></body></html>'
        raw = _build_html_email(html, text_body="visible")
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        checks = [f["check"] for f in result.details["findings"]]
        assert "hidden_text" in checks

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_font_size_zero(self) -> None:
        """HTML with font-size:0 should score 1.5."""
        html = '<html><body><div style="font-size:0px">invisible</div></body></html>'
        raw = _build_html_email(html, text_body="visible")
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        checks = [f["check"] for f in result.details["findings"]]
        assert "hidden_text" in checks

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_display_none(self) -> None:
        """HTML with display:none should score 1.5."""
        html = '<html><body><div style="display:none">hidden</div></body></html>'
        raw = _build_html_email(html, text_body="visible")
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        checks = [f["check"] for f in result.details["findings"]]
        assert "hidden_text" in checks


# ===========================================================================
# Combined / edge cases
# ===========================================================================


class TestCombinedScoring:
    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_multiple_issues_summed(self) -> None:
        """Multiple issues should sum their scores (before cap)."""
        # HTML-only (0.5) + hidden text (1.5) = 2.0
        html = '<html><body><div style="display:none">hidden</div><p>Visible</p></body></html>'
        raw = _build_html_email(html)
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 2.0
        checks = [f["check"] for f in result.details["findings"]]
        assert "html_only" in checks
        assert "hidden_text" in checks

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_complex_multipart_capped_at_5(self) -> None:
        """Complex email with many issues should be capped at 5.0.

        - HTML-only: 0.5
        - hidden text: 1.5
        - dangerous attachment: 3.0
        - excessive uppercase in HTML: 1.0
        Total uncapped = 6.0 → capped to 5.0
        """
        html = (
            "<html><body>"
            '<div style="color:white">SNEAKY TEXT</div>'
            "<p>THIS IS ALL UPPERCASE SHOUTING AT YOU VERY LOUDLY NOW</p>"
            "</body></html>"
        )
        msg_mime = MIMEMultipart("mixed")
        msg_mime["From"] = "sender@example.com"
        msg_mime["To"] = "r@example.com"
        msg_mime["Subject"] = "Test"
        msg_mime.attach(MIMEText(html, "html", "utf-8"))

        attachment = MIMEBase("application", "octet-stream")
        attachment.set_payload(b"\x00" * 16)
        attachment.add_header("Content-Disposition", "attachment", filename="virus.exe")
        msg_mime.attach(attachment)

        raw = msg_mime.as_bytes()
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 5.0
        assert result.action == FilterAction.CONTINUE

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_always_returns_continue(self) -> None:
        """Even a very spammy message should return CONTINUE."""
        raw = _build_attachment_email(["a.exe", "b.bat"])
        msg = _make_message(raw)
        ctx = _make_context()

        filt = BodyFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.action == FilterAction.CONTINUE


class TestFilterProtocol:
    """Verify the filter satisfies the SpamFilter protocol interface."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_initialize_and_shutdown(self) -> None:
        """initialize() and shutdown() should succeed without error."""
        filt = BodyFilter()
        await filt.initialize()
        await filt.shutdown()

    @pytest.mark.unit
    def test_name_and_weight(self) -> None:
        filt = BodyFilter()
        assert filt.name == "body"
        assert filt.weight == 1.0
