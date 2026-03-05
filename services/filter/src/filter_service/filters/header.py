"""Header analysis filter — detects anomalies and suspicious patterns.

Performs static analysis of message headers to identify common spam
indicators such as missing mandatory headers, domain mismatches, and
abnormal recipient counts.

All checks contribute additive scores; the final result is the sum.
"""

import logging
import re
from typing import Any

from filter_service.pipeline import FilterAction, FilterContext, FilterResult, IncomingMessage

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Check definitions: (description, score_if_triggered)
# ---------------------------------------------------------------------------

_MISSING_FROM_SCORE = 2.0
_MISSING_DATE_SCORE = 1.0
_MISSING_MESSAGE_ID_SCORE = 1.0
_DOMAIN_MISMATCH_SCORE = 1.5
_EMPTY_SUBJECT_SCORE = 0.5
_EXCESSIVE_RECIPIENTS_SCORE = 2.0
_EXCESSIVE_RECIPIENTS_THRESHOLD = 50
_ABNORMAL_RECEIVED_SCORE = 1.0
_SUSPICIOUS_CONTENT_TYPE_SCORE = 0.5


class HeaderFilter:
    """Header analysis filter implementing the SpamFilter protocol."""

    name: str = "header"
    weight: float = 0.5

    async def initialize(self) -> None:
        """No initialisation required."""

    async def shutdown(self) -> None:
        """No shutdown required."""

    async def evaluate(self, message: IncomingMessage, context: FilterContext) -> FilterResult:
        """Analyse message headers and accumulate anomaly scores."""
        total_score = 0.0
        findings: list[dict[str, Any]] = []
        headers = message.headers

        # --- Missing From ---
        if not headers.get("From"):
            total_score += _MISSING_FROM_SCORE
            findings.append({"check": "missing_from", "score": _MISSING_FROM_SCORE})

        # --- Missing Date ---
        if not headers.get("Date"):
            total_score += _MISSING_DATE_SCORE
            findings.append({"check": "missing_date", "score": _MISSING_DATE_SCORE})

        # --- Missing Message-ID ---
        if not headers.get("Message-ID") and not headers.get("Message-Id"):
            total_score += _MISSING_MESSAGE_ID_SCORE
            findings.append({"check": "missing_message_id", "score": _MISSING_MESSAGE_ID_SCORE})

        # --- From / Reply-To domain mismatch ---
        from_domain = _extract_domain(headers.get("From", ""))
        reply_to = headers.get("Reply-To", "")
        if reply_to and from_domain:
            reply_domain = _extract_domain(reply_to)
            if reply_domain and reply_domain.lower() != from_domain.lower():
                total_score += _DOMAIN_MISMATCH_SCORE
                findings.append(
                    {
                        "check": "from_reply_to_mismatch",
                        "score": _DOMAIN_MISMATCH_SCORE,
                        "from_domain": from_domain,
                        "reply_to_domain": reply_domain,
                    }
                )

        # --- Empty Subject ---
        subject = message.subject.strip() if message.subject else ""
        if not subject:
            total_score += _EMPTY_SUBJECT_SCORE
            findings.append({"check": "empty_subject", "score": _EMPTY_SUBJECT_SCORE})

        # --- Excessive recipients ---
        num_recipients = len(message.recipients)
        if num_recipients >= _EXCESSIVE_RECIPIENTS_THRESHOLD:
            total_score += _EXCESSIVE_RECIPIENTS_SCORE
            findings.append(
                {
                    "check": "excessive_recipients",
                    "score": _EXCESSIVE_RECIPIENTS_SCORE,
                    "count": num_recipients,
                }
            )

        # --- Abnormal Received chain ---
        received_headers = headers.get_all("Received") or []
        if len(received_headers) == 0:
            total_score += _ABNORMAL_RECEIVED_SCORE
            findings.append(
                {
                    "check": "no_received_headers",
                    "score": _ABNORMAL_RECEIVED_SCORE,
                }
            )
        elif len(received_headers) > 30:
            # Excessively many Received headers (possible loop or manipulation)
            total_score += _ABNORMAL_RECEIVED_SCORE
            findings.append(
                {
                    "check": "excessive_received_headers",
                    "score": _ABNORMAL_RECEIVED_SCORE,
                    "count": len(received_headers),
                }
            )

        # --- Suspicious Content-Type ---
        content_type = headers.get("Content-Type", "")
        if _is_suspicious_content_type(content_type, message.raw):
            total_score += _SUSPICIOUS_CONTENT_TYPE_SCORE
            findings.append(
                {
                    "check": "suspicious_content_type",
                    "score": _SUSPICIOUS_CONTENT_TYPE_SCORE,
                    "content_type": content_type,
                }
            )

        if findings:
            reason = f"Header anomalies detected: {len(findings)} issue(s)"
        else:
            reason = "Headers OK"

        return FilterResult(
            score=total_score,
            action=FilterAction.CONTINUE,
            reason=reason,
            details={"findings": findings, "total_checks": 8},
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _extract_domain(header_value: str) -> str:
    """Extract domain from an email header value like ``Name <user@domain>``."""
    match = re.search(r"<([^>]+)>", header_value)
    addr = match.group(1) if match else header_value.strip()
    if "@" in addr:
        return addr.rsplit("@", 1)[1].strip().lower()
    return ""


def _is_suspicious_content_type(content_type: str, raw: bytes) -> bool:
    """Detect suspicious Content-Type / body combinations.

    Example: ``multipart/mixed`` declared but body contains only plain text
    (no actual MIME parts).
    """
    ct_lower = content_type.lower()
    if "multipart/mixed" in ct_lower:
        # Check if the body actually contains MIME boundaries
        # A simple heuristic: look for at least one boundary marker
        boundary_match = re.search(r'boundary="?([^";]+)"?', ct_lower)
        if boundary_match:
            boundary = boundary_match.group(1).encode()
            if boundary not in raw:
                return True
    return False
