"""Unit tests for filter_service.filters.url — URL / link analysis filter.

All checks are pure / static (no network I/O), so tests exercise the
evaluate() coroutine via in-memory MIME messages.
"""

from __future__ import annotations

import email
import email.message
import email.mime.multipart
import email.mime.text

import pytest

from filter_service.filters.url import UrlFilter
from filter_service.pipeline import FilterAction, FilterContext, IncomingMessage

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_context() -> FilterContext:
    return FilterContext(
        config={},
        previous_results=[],
        filter_config={},
        sender_ip="1.2.3.4",
        sender_domain="example.com",
        helo_domain="example.com",
        correlation_id="test-url-corr",
    )


def _make_plain_message(body: str) -> IncomingMessage:
    """Build a simple text/plain IncomingMessage."""
    raw = (
        b"From: sender@example.com\r\n"
        b"To: recipient@example.com\r\n"
        b"Date: Mon, 01 Jan 2024 00:00:00 +0000\r\n"
        b"Message-ID: <url-test-1@example.com>\r\n"
        b"Subject: Test\r\n"
        b"Content-Type: text/plain; charset=utf-8\r\n"
        b"\r\n" + body.encode("utf-8")
    )
    parsed = email.message_from_bytes(raw)
    return IncomingMessage(
        message_id="url-test-1",
        sender="sender@example.com",
        recipients=[{"address": "recipient@example.com"}],
        raw=raw,
        sender_ip="1.2.3.4",
        helo_domain="example.com",
        headers=parsed,
        subject="Test",
        size=len(raw),
    )


def _make_html_message(html_body: str) -> IncomingMessage:
    """Build a text/html IncomingMessage."""
    raw = (
        b"From: sender@example.com\r\n"
        b"To: recipient@example.com\r\n"
        b"Date: Mon, 01 Jan 2024 00:00:00 +0000\r\n"
        b"Message-ID: <url-test-2@example.com>\r\n"
        b"Subject: Test\r\n"
        b"Content-Type: text/html; charset=utf-8\r\n"
        b"\r\n" + html_body.encode("utf-8")
    )
    parsed = email.message_from_bytes(raw)
    return IncomingMessage(
        message_id="url-test-2",
        sender="sender@example.com",
        recipients=[{"address": "recipient@example.com"}],
        raw=raw,
        sender_ip="1.2.3.4",
        helo_domain="example.com",
        headers=parsed,
        subject="Test",
        size=len(raw),
    )


def _make_multipart_message(plain_body: str, html_body: str) -> IncomingMessage:
    """Build a multipart/alternative IncomingMessage with plain + HTML parts."""
    msg = email.mime.multipart.MIMEMultipart("alternative")
    msg["From"] = "sender@example.com"
    msg["To"] = "recipient@example.com"
    msg["Date"] = "Mon, 01 Jan 2024 00:00:00 +0000"
    msg["Message-ID"] = "<url-test-3@example.com>"
    msg["Subject"] = "Test"

    msg.attach(email.mime.text.MIMEText(plain_body, "plain", "utf-8"))
    msg.attach(email.mime.text.MIMEText(html_body, "html", "utf-8"))

    raw = msg.as_bytes()
    parsed = email.message_from_bytes(raw)
    return IncomingMessage(
        message_id="url-test-3",
        sender="sender@example.com",
        recipients=[{"address": "recipient@example.com"}],
        raw=raw,
        sender_ip="1.2.3.4",
        helo_domain="example.com",
        headers=parsed,
        subject="Test",
        size=len(raw),
    )


# ===========================================================================
# UrlFilter.evaluate()
# ===========================================================================


class TestUrlFilterNoUrls:
    """Messages with no URLs should score 0."""

    @pytest.mark.unit
    async def test_plain_no_urls(self) -> None:
        msg = _make_plain_message("Hello, this is a plain text email with no links.")
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        assert result.score == 0.0
        assert result.action == FilterAction.CONTINUE
        assert result.details["url_count"] == 0
        assert result.details["findings"] == []

    @pytest.mark.unit
    async def test_html_no_urls(self) -> None:
        msg = _make_html_message("<html><body><p>No links here.</p></body></html>")
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        assert result.score == 0.0
        assert result.details["url_count"] == 0


class TestUrlShorteners:
    """URL shortener domain detection."""

    @pytest.mark.unit
    async def test_single_shortener(self) -> None:
        msg = _make_plain_message("Check this out: https://bit.ly/abc123")
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        assert result.score == 0.5
        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "url_shortener" in checks

    @pytest.mark.unit
    async def test_four_shorteners_capped(self) -> None:
        """4 shortener URLs × 0.5 = 2.0 (equals max, not exceeding)."""
        body = (
            "Link1: https://bit.ly/a\n"
            "Link2: https://t.co/b\n"
            "Link3: https://tinyurl.com/c\n"
            "Link4: https://goo.gl/d\n"
        )
        msg = _make_plain_message(body)
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        assert result.score == 2.0

    @pytest.mark.unit
    async def test_six_shorteners_capped_at_two(self) -> None:
        """6 shortener URLs × 0.5 = 3.0, but shortener score capped at 2.0."""
        body = (
            "https://bit.ly/1 https://t.co/2 https://tinyurl.com/3 "
            "https://goo.gl/4 https://ow.ly/5 https://is.gd/6"
        )
        msg = _make_plain_message(body)
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        assert result.score == 2.0


class TestIpAddressUrls:
    """IP-based URL detection."""

    @pytest.mark.unit
    async def test_ip_url(self) -> None:
        msg = _make_plain_message("Visit http://192.168.1.1/admin for more info.")
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        assert result.score == 2.0
        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "ip_address_url" in checks

    @pytest.mark.unit
    async def test_multiple_ip_urls_scored_once(self) -> None:
        """Multiple IP URLs should only contribute +2.0 total."""
        body = "http://10.0.0.1/a and http://172.16.0.1/b"
        msg = _make_plain_message(body)
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        assert result.score == 2.0
        ip_findings = [f for f in result.details["findings"] if f["check"] == "ip_address_url"]
        assert len(ip_findings) == 1


class TestHrefMismatch:
    """HTML anchor href vs display text mismatch detection."""

    @pytest.mark.unit
    async def test_href_mismatch(self) -> None:
        html = '<html><body><a href="http://evil.com/steal">http://bank.com/login</a></body></html>'
        msg = _make_html_message(html)
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "href_display_mismatch" in checks
        # The mismatch itself contributes 2.0
        mismatch_score = sum(f["added"] for f in findings if f["check"] == "href_display_mismatch")
        assert mismatch_score == 2.0

    @pytest.mark.unit
    async def test_matching_href_and_display(self) -> None:
        """When display text domain matches href domain → no mismatch."""
        html = (
            "<html><body>"
            '<a href="http://google.com/search">http://google.com/search?q=test</a>'
            "</body></html>"
        )
        msg = _make_html_message(html)
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "href_display_mismatch" not in checks

    @pytest.mark.unit
    async def test_non_url_display_text_no_mismatch(self) -> None:
        """Display text that isn't a URL should not trigger mismatch."""
        html = '<html><body><a href="http://example.com">Click here</a></body></html>'
        msg = _make_html_message(html)
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "href_display_mismatch" not in checks


class TestSuspiciousTld:
    """Suspicious TLD detection."""

    @pytest.mark.unit
    async def test_zip_tld(self) -> None:
        msg = _make_plain_message("Download: https://malware.zip/payload")
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        assert result.score == 0.5
        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "suspicious_tld" in checks

    @pytest.mark.unit
    async def test_xyz_tld(self) -> None:
        msg = _make_plain_message("Visit https://sketchy.xyz/offer")
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        assert result.score == 0.5

    @pytest.mark.unit
    async def test_normal_tld_no_score(self) -> None:
        msg = _make_plain_message("Visit https://google.com and https://github.com")
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        assert result.score == 0.0


class TestNestedUrlEncoding:
    """Nested URL-encoding / redirect chain detection."""

    @pytest.mark.unit
    async def test_url_encoded_redirect(self) -> None:
        url = "https://redirect.com/go?url=https%3A%2F%2Fevil.com%2Fphish"
        msg = _make_plain_message(f"Click here: {url}")
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        assert result.score == 1.0
        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "nested_url_encoding" in checks

    @pytest.mark.unit
    async def test_http_in_query_param(self) -> None:
        url = "https://tracker.com/click?dest=http://evil.com"
        msg = _make_plain_message(f"Link: {url}")
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "nested_url_encoding" in checks

    @pytest.mark.unit
    async def test_normal_query_no_nested(self) -> None:
        url = "https://example.com/search?q=hello+world&lang=en"
        msg = _make_plain_message(f"Search: {url}")
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        findings = result.details["findings"]
        checks = [f["check"] for f in findings]
        assert "nested_url_encoding" not in checks


class TestNormalUrls:
    """Normal, legitimate URLs should not trigger scoring."""

    @pytest.mark.unit
    async def test_google_github_zero_score(self) -> None:
        body = (
            "Check out https://google.com for search and https://github.com/user/repo for the code."
        )
        msg = _make_plain_message(body)
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        assert result.score == 0.0
        assert result.action == FilterAction.CONTINUE
        assert result.details["url_count"] == 2
        assert result.details["findings"] == []


class TestCombinedScoring:
    """Multiple issues combined should sum up but cap at 5.0."""

    @pytest.mark.unit
    async def test_shortener_plus_ip_plus_suspicious_tld(self) -> None:
        """shortener(0.5) + IP(2.0) + suspicious_tld(0.5) = 3.0."""
        body = "https://bit.ly/abc http://10.0.0.1/admin https://phish.xyz/form"
        msg = _make_plain_message(body)
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        assert result.score == 3.0

    @pytest.mark.unit
    async def test_total_capped_at_five(self) -> None:
        """IP(2.0) + mismatch(2.0) + nested(1.0) + shortener(0.5) = 5.5 → capped 5.0."""
        html = (
            "<html><body>"
            '<a href="http://evil.com">http://bank.com</a> '
            '<a href="https://bit.ly/x">short</a> '
            "Visit http://10.0.0.1/payload "
            "https://redirect.com/go?url=https%3A%2F%2Fsteal.com "
            "</body></html>"
        )
        msg = _make_html_message(html)
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        assert result.score == 5.0

    @pytest.mark.unit
    async def test_all_checks_triggered(self) -> None:
        """Ensure every check type can appear in a single evaluation."""
        html = (
            "<html><body>"
            '<a href="http://evil.com/phish">http://bank.com/login</a>\n'
            "https://bit.ly/short\n"
            "http://192.168.1.1/admin\n"
            "https://redirect.com/?url=https%3A%2F%2Fevil.com\n"
            "https://sketchy.zip/malware\n"
            "</body></html>"
        )
        msg = _make_html_message(html)
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        findings = result.details["findings"]
        check_types = {f["check"] for f in findings}
        assert "url_shortener" in check_types
        assert "ip_address_url" in check_types
        assert "nested_url_encoding" in check_types
        assert "href_display_mismatch" in check_types
        assert "suspicious_tld" in check_types
        # Capped at 5.0
        assert result.score == 5.0


class TestFilterProtocol:
    """Verify the filter satisfies the SpamFilter protocol interface."""

    @pytest.mark.unit
    async def test_initialize_and_shutdown(self) -> None:
        filt = UrlFilter()
        await filt.initialize()
        await filt.shutdown()

    @pytest.mark.unit
    def test_name_and_weight(self) -> None:
        filt = UrlFilter()
        assert filt.name == "url"
        assert filt.weight == 1.0

    @pytest.mark.unit
    async def test_always_returns_continue(self) -> None:
        """The URL filter should always return CONTINUE."""
        msg = _make_plain_message("http://192.168.1.1/bad https://evil.zip/x")
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())
        assert result.action == FilterAction.CONTINUE


class TestMultipartMessage:
    """Test URL extraction from multipart messages."""

    @pytest.mark.unit
    async def test_urls_from_both_parts(self) -> None:
        """URLs in both plain and HTML parts should be found."""
        plain = "Visit https://bit.ly/plain-link"
        html = '<html><body><a href="http://10.0.0.1/admin">Admin</a></body></html>'
        msg = _make_multipart_message(plain, html)
        filt = UrlFilter()
        result = await filt.evaluate(msg, _make_context())

        # shortener(0.5) + IP(2.0) = 2.5
        assert result.score == 2.5
