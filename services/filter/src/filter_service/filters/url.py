"""URL / Link analysis spam filter.

Extracts URLs from text/plain and text/html MIME parts and scores the
message based on suspicious link characteristics:

- URL shortener domains (bit.ly, t.co, etc.): +0.5 per URL, max 2.0
- IP address URLs (http://1.2.3.4/...): +2.0 (once)
- Nested URL-encoding (redirect chains): +1.0 (once)
- Display text vs href mismatch in HTML anchors: +2.0 (once)
- Suspicious TLDs (.zip, .mov, .top, etc.): +0.5 per URL (uncapped within 5.0 total)

Total score is capped at 5.0.  Always returns ``FilterAction.CONTINUE``.
"""

import ipaddress
import logging
import re
from html.parser import HTMLParser
from urllib.parse import urlparse

from filter_service.pipeline import FilterAction, FilterContext, FilterResult, IncomingMessage

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

URL_SHORTENERS: frozenset[str] = frozenset(
    {
        "bit.ly",
        "t.co",
        "tinyurl.com",
        "goo.gl",
        "ow.ly",
        "is.gd",
        "buff.ly",
        "rebrand.ly",
        "cutt.ly",
        "shorturl.at",
    }
)

SUSPICIOUS_TLDS: frozenset[str] = frozenset(
    {
        ".zip",
        ".mov",
        ".top",
        ".xyz",
        ".click",
        ".link",
        ".work",
        ".date",
        ".racing",
        ".download",
    }
)

_MAX_SCORE = 5.0
_MAX_SHORTENER_SCORE = 2.0
_SHORTENER_PER_URL = 0.5
_IP_URL_SCORE = 2.0
_NESTED_ENCODING_SCORE = 1.0
_HREF_MISMATCH_SCORE = 2.0
_SUSPICIOUS_TLD_PER_URL = 0.5

_URL_RE = re.compile(r"https?://[^\s<>\"']+")


# ---------------------------------------------------------------------------
# HTML anchor extractor
# ---------------------------------------------------------------------------


class _AnchorParser(HTMLParser):
    """Extract ``(href, display_text)`` pairs from ``<a>`` tags."""

    def __init__(self) -> None:
        super().__init__()
        self.anchors: list[tuple[str, str]] = []
        self._current_href: str | None = None
        self._current_text: str = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "a":
            for name, value in attrs:
                if name.lower() == "href" and value is not None:
                    self._current_href = value
                    self._current_text = ""
                    break

    def handle_data(self, data: str) -> None:
        if self._current_href is not None:
            self._current_text += data

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._current_href is not None:
            self.anchors.append((self._current_href, self._current_text.strip()))
            self._current_href = None
            self._current_text = ""

    def error(self, message: str) -> None:  # pragma: no cover – required override
        pass


# ---------------------------------------------------------------------------
# URL analysis helpers
# ---------------------------------------------------------------------------


def _extract_host(url: str) -> str:
    """Return the hostname from *url*, lowercased and stripped of port."""
    try:
        parsed = urlparse(url)
        return (parsed.hostname or "").lower()
    except Exception:
        return ""


def _is_ip_url(url: str) -> bool:
    """Return True if the URL host is a literal IP address."""
    host = _extract_host(url)
    if not host:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _is_shortener(url: str) -> bool:
    """Return True if the URL host is a known URL shortener."""
    host = _extract_host(url)
    return host in URL_SHORTENERS


def _has_suspicious_tld(url: str) -> bool:
    """Return True if the URL host ends with a suspicious TLD."""
    host = _extract_host(url)
    if not host:
        return False
    for tld in SUSPICIOUS_TLDS:
        if host.endswith(tld):
            return True
    return False


def _has_nested_url_encoding(url: str) -> bool:
    """Return True if the URL contains signs of nested/redirect URLs.

    Checks for ``%3A%2F%2F`` (URL-encoded ``://``) or a second ``http``
    occurrence inside the query/fragment portion.
    """
    lower = url.lower()
    if "%3a%2f%2f" in lower:
        return True
    # Check if 'http' appears in query params (after the first '?')
    qmark = url.find("?")
    if qmark != -1 and "http" in url[qmark + 1 :].lower():
        return True
    return False


def _check_href_mismatch(href: str, display: str) -> bool:
    """Return True if *display* looks like a URL with a different domain than *href*.

    Only flags cases where the display text starts with ``http://`` or
    ``https://``, making it appear to be a clickable link, but the
    actual destination domain differs.
    """
    display_lower = display.lower().strip()
    if not (display_lower.startswith("http://") or display_lower.startswith("https://")):
        return False
    href_host = _extract_host(href)
    display_host = _extract_host(display)
    if not href_host or not display_host:
        return False
    return href_host != display_host


# ---------------------------------------------------------------------------
# MIME text extraction
# ---------------------------------------------------------------------------


def _extract_text_parts(message: IncomingMessage) -> tuple[list[str], list[str]]:
    """Walk MIME parts and return ``(plain_texts, html_texts)``."""
    plain_texts: list[str] = []
    html_texts: list[str] = []

    for part in message.headers.walk():
        content_type = part.get_content_type()
        if content_type not in ("text/plain", "text/html"):
            continue
        payload = part.get_payload(decode=True)
        if not isinstance(payload, bytes):
            continue
        charset = part.get_content_charset() or "utf-8"
        try:
            text = payload.decode(charset, errors="replace")
        except (LookupError, UnicodeDecodeError):
            text = payload.decode("utf-8", errors="replace")

        if content_type == "text/plain":
            plain_texts.append(text)
        else:
            html_texts.append(text)

    return plain_texts, html_texts


# ---------------------------------------------------------------------------
# UrlFilter class
# ---------------------------------------------------------------------------


class UrlFilter:
    """URL / Link analysis filter implementing the SpamFilter protocol."""

    name: str = "url"
    weight: float = 1.0

    async def initialize(self) -> None:
        """No initialisation required."""

    async def shutdown(self) -> None:
        """No shutdown required."""

    async def evaluate(self, message: IncomingMessage, context: FilterContext) -> FilterResult:
        """Evaluate URLs found in the message body.

        Extracts links from text/plain and text/html MIME parts and
        applies heuristic checks to produce a spam score.
        """
        plain_texts, html_texts = _extract_text_parts(message)

        # Collect all URLs from plain-text parts
        all_urls: list[str] = []
        for text in plain_texts:
            all_urls.extend(_URL_RE.findall(text))

        # Collect URLs from HTML parts (both regex and anchor hrefs)
        anchors: list[tuple[str, str]] = []
        for html in html_texts:
            all_urls.extend(_URL_RE.findall(html))
            parser = _AnchorParser()
            parser.feed(html)
            anchors.extend(parser.anchors)
            # Also include href URLs that regex may miss
            for href, _ in parser.anchors:
                if href.lower().startswith("http"):
                    all_urls.append(href)

        # Deduplicate URLs for per-URL checks
        unique_urls = list(dict.fromkeys(all_urls))

        score = 0.0
        findings: list[dict[str, str | float]] = []

        # --- URL shortener check ---
        shortener_score = 0.0
        for url in unique_urls:
            if _is_shortener(url):
                shortener_score += _SHORTENER_PER_URL
                findings.append(
                    {
                        "check": "url_shortener",
                        "url": url,
                        "added": _SHORTENER_PER_URL,
                    }
                )
        shortener_score = min(shortener_score, _MAX_SHORTENER_SCORE)
        score += shortener_score

        # --- IP address URL check (once) ---
        for url in unique_urls:
            if _is_ip_url(url):
                score += _IP_URL_SCORE
                findings.append(
                    {
                        "check": "ip_address_url",
                        "url": url,
                        "added": _IP_URL_SCORE,
                    }
                )
                break  # Score once

        # --- Nested URL-encoding / redirect chain check (once) ---
        for url in unique_urls:
            if _has_nested_url_encoding(url):
                score += _NESTED_ENCODING_SCORE
                findings.append(
                    {
                        "check": "nested_url_encoding",
                        "url": url,
                        "added": _NESTED_ENCODING_SCORE,
                    }
                )
                break  # Score once

        # --- href vs display text mismatch (once) ---
        for href, display in anchors:
            if _check_href_mismatch(href, display):
                score += _HREF_MISMATCH_SCORE
                findings.append(
                    {
                        "check": "href_display_mismatch",
                        "href": href,
                        "display": display,
                        "added": _HREF_MISMATCH_SCORE,
                    }
                )
                break  # Score once

        # --- Suspicious TLD check ---
        for url in unique_urls:
            if _has_suspicious_tld(url):
                score += _SUSPICIOUS_TLD_PER_URL
                findings.append(
                    {
                        "check": "suspicious_tld",
                        "url": url,
                        "added": _SUSPICIOUS_TLD_PER_URL,
                    }
                )

        # Cap total score
        score = min(score, _MAX_SCORE)

        reason = f"URL analysis: {len(unique_urls)} URLs, score {score:.1f}"
        if not unique_urls:
            reason = "No URLs found"

        return FilterResult(
            score=score,
            action=FilterAction.CONTINUE,
            reason=reason,
            details={
                "url_count": len(unique_urls),
                "findings": findings,
            },
        )
