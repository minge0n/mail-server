"""Body / content analysis filter — MIME parsing and content heuristics.

Examines message body content for spam indicators including:
- Empty body detection
- Excessive uppercase ratio
- URL density
- HTML-only messages (no text/plain alternative)
- Dangerous attachment file extensions
- Hidden text patterns in HTML (white text, zero font-size, display:none)

All checks contribute additive scores capped at 5.0; the filter always
returns ``FilterAction.CONTINUE`` to let downstream filters run.
"""

import email
import logging
import re
from html.parser import HTMLParser
from typing import Any

from filter_service.pipeline import FilterAction, FilterContext, FilterResult, IncomingMessage

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Score constants
# ---------------------------------------------------------------------------

_EMPTY_BODY_SCORE = 1.0
_EXCESSIVE_UPPERCASE_SCORE = 1.0
_EXCESSIVE_UPPERCASE_RATIO = 0.6  # >60% of alpha characters
_EXCESSIVE_URLS_SCORE = 0.5
_EXCESSIVE_URLS_THRESHOLD = 10
_HTML_ONLY_SCORE = 0.5
_DANGEROUS_ATTACHMENT_SCORE = 3.0
_HIDDEN_TEXT_SCORE = 1.5
_MAX_SCORE = 5.0

# Dangerous file extensions (lowercase, with leading dot)
_DANGEROUS_EXTENSIONS: frozenset[str] = frozenset(
    {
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
    }
)

# URL pattern for detection in body text
_URL_PATTERN = re.compile(r"https?://[^\s<>\"']+")

# Hidden text patterns in raw HTML
_HIDDEN_TEXT_PATTERNS = re.compile(
    r"color\s*:\s*(?:white|#fff(?:fff)?)\b"
    r"|font-size\s*:\s*0(?:px|em|rem|pt|%)?\s*[;\"]"
    r"|display\s*:\s*none",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# HTML tag stripper (stdlib html.parser)
# ---------------------------------------------------------------------------


class _HTMLTextExtractor(HTMLParser):
    """Simple HTMLParser subclass that extracts visible text content."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._pieces: list[str] = []

    def handle_data(self, data: str) -> None:
        self._pieces.append(data)

    def get_text(self) -> str:
        """Return concatenated text content."""
        return "".join(self._pieces)


def _strip_html(html: str) -> str:
    """Strip HTML tags and return plain text content."""
    extractor = _HTMLTextExtractor()
    extractor.feed(html)
    return extractor.get_text()


# ---------------------------------------------------------------------------
# Body Filter class
# ---------------------------------------------------------------------------


class BodyFilter:
    """Body / content analysis filter implementing the SpamFilter protocol.

    Parses MIME structure to extract text parts, detect dangerous attachments,
    and evaluate content-level spam heuristics. Score is capped at 5.0.
    """

    name: str = "body"
    weight: float = 1.0

    async def initialize(self) -> None:
        """No initialisation required for body analysis."""

    async def shutdown(self) -> None:
        """No shutdown required for body analysis."""

    async def evaluate(self, message: IncomingMessage, context: FilterContext) -> FilterResult:
        """Evaluate message body content for spam indicators.

        Walks MIME parts to extract text content and attachment metadata,
        then runs heuristic checks with additive scoring capped at 5.0.
        """
        total_score = 0.0
        findings: list[dict[str, Any]] = []

        # Parse the full MIME message
        msg = email.message_from_bytes(message.raw)

        # Collect text parts and attachment info
        text_parts: list[str] = []
        html_parts: list[str] = []
        raw_html_parts: list[str] = []
        dangerous_attachments: list[str] = []
        has_text_plain = False
        has_text_html = False

        for part in msg.walk():
            content_type = part.get_content_type()
            filename = part.get_filename()

            # Check for dangerous attachment extensions
            if filename:
                ext = _get_extension(filename).lower()
                if ext in _DANGEROUS_EXTENSIONS:
                    dangerous_attachments.append(filename)

            # Skip multipart containers
            if part.get_content_maintype() == "multipart":
                continue

            # Extract text content
            if content_type == "text/plain":
                has_text_plain = True
                text = _decode_part(part)
                if text:
                    text_parts.append(text)
            elif content_type == "text/html":
                has_text_html = True
                raw_html = _decode_part(part)
                if raw_html:
                    raw_html_parts.append(raw_html)
                    html_parts.append(_strip_html(raw_html))

        # Combine all visible text for analysis
        all_text = " ".join(text_parts + html_parts).strip()

        # --- Check: Empty body ---
        if not all_text:
            total_score += _EMPTY_BODY_SCORE
            findings.append({"check": "empty_body", "score": _EMPTY_BODY_SCORE})

        # --- Check: Excessive uppercase ---
        if all_text:
            alpha_chars = [c for c in all_text if c.isalpha()]
            if alpha_chars:
                upper_count = sum(1 for c in alpha_chars if c.isupper())
                ratio = upper_count / len(alpha_chars)
                if ratio > _EXCESSIVE_UPPERCASE_RATIO:
                    total_score += _EXCESSIVE_UPPERCASE_SCORE
                    findings.append(
                        {
                            "check": "excessive_uppercase",
                            "score": _EXCESSIVE_UPPERCASE_SCORE,
                            "ratio": round(ratio, 3),
                        }
                    )

        # --- Check: Excessive URL count ---
        url_count = len(_URL_PATTERN.findall(all_text))
        # Also count URLs in raw HTML (href attributes may not appear in stripped text)
        for raw_html in raw_html_parts:
            url_count += len(_URL_PATTERN.findall(raw_html))
        # Deduplicate isn't necessary — we're measuring density/volume
        if url_count > _EXCESSIVE_URLS_THRESHOLD:
            total_score += _EXCESSIVE_URLS_SCORE
            findings.append(
                {
                    "check": "excessive_urls",
                    "score": _EXCESSIVE_URLS_SCORE,
                    "url_count": url_count,
                }
            )

        # --- Check: HTML-only (no text/plain alternative) ---
        if has_text_html and not has_text_plain:
            total_score += _HTML_ONLY_SCORE
            findings.append({"check": "html_only", "score": _HTML_ONLY_SCORE})

        # --- Check: Dangerous attachment extensions ---
        for filename in dangerous_attachments:
            total_score += _DANGEROUS_ATTACHMENT_SCORE
            findings.append(
                {
                    "check": "dangerous_attachment",
                    "score": _DANGEROUS_ATTACHMENT_SCORE,
                    "filename": filename,
                }
            )

        # --- Check: Hidden text patterns in HTML ---
        for raw_html in raw_html_parts:
            if _HIDDEN_TEXT_PATTERNS.search(raw_html):
                total_score += _HIDDEN_TEXT_SCORE
                findings.append(
                    {
                        "check": "hidden_text",
                        "score": _HIDDEN_TEXT_SCORE,
                    }
                )
                break  # Count hidden text once regardless of how many HTML parts match

        # Cap the score
        total_score = min(total_score, _MAX_SCORE)

        if findings:
            reason = f"Body analysis: {len(findings)} issue(s) detected"
        else:
            reason = "Body content OK"

        return FilterResult(
            score=total_score,
            action=FilterAction.CONTINUE,
            reason=reason,
            details={"findings": findings, "total_checks": 6},
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _decode_part(part: email.message.Message) -> str:
    """Decode a MIME part's payload to a string.

    Uses the part's declared charset, falling back to utf-8 then latin-1.
    """
    payload = part.get_payload(decode=True)
    if payload is None:
        return ""
    charset = part.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset)
    except (UnicodeDecodeError, LookupError):
        return payload.decode("latin-1", errors="replace")


def _get_extension(filename: str) -> str:
    """Extract file extension from a filename (e.g. '.exe' from 'file.exe').

    Returns empty string if no extension is present.
    """
    dot_idx = filename.rfind(".")
    if dot_idx == -1:
        return ""
    return filename[dot_idx:]
