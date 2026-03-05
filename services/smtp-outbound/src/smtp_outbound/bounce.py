"""DSN / Bounce generation (RFC 3464).

Generates Non-Delivery Reports (NDR) when final delivery of an outbound
message fails. Structure: multipart/report with report-type=delivery-status.

- Part 1: text/plain human-readable explanation
- Part 2: message/delivery-status (Reporting-MTA, Final-Recipient,
          Action, Status, Diagnostic-Code, Last-Attempt-Date)
- Part 3: message/rfc822 (original message headers)

Envelope: MAIL FROM:<> (null return path).
Double bounce prevention: if original MAIL FROM is <>, discard.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from email.utils import format_datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from smtp_outbound.main import SmtpOutboundConfig

logger = logging.getLogger(__name__)

# Enhanced Status Codes (RFC 3463)
_STATUS_CODES: dict[str, str] = {
    "mailbox_not_found": "5.1.1",
    "domain_not_found": "5.1.2",
    "mailbox_full": "5.2.2",
    "dns_failure": "5.4.4",
    "delivery_timeout": "5.4.7",
    "generic_permanent": "5.0.0",
    "generic_temporary": "4.0.0",
    "connection_refused": "4.4.1",
    "no_mx_records": "5.1.2",
}


def _classify_status(response_code: int, error_message: str) -> str:
    """Map an error to an Enhanced Status Code (RFC 3463)."""
    lower = error_message.lower()

    if "nxdomain" in lower or "no mx records" in lower:
        return _STATUS_CODES["domain_not_found"]
    if "mailbox" in lower and ("full" in lower or "quota" in lower):
        return _STATUS_CODES["mailbox_full"]
    if "not found" in lower or "does not exist" in lower:
        return _STATUS_CODES["mailbox_not_found"]
    if "timeout" in lower:
        return _STATUS_CODES["delivery_timeout"]
    if "dns" in lower:
        return _STATUS_CODES["dns_failure"]
    if "connection" in lower and ("refused" in lower or "error" in lower):
        return _STATUS_CODES["connection_refused"]
    if 500 <= response_code < 600:
        return _STATUS_CODES["generic_permanent"]
    if 400 <= response_code < 500:
        return _STATUS_CODES["generic_temporary"]
    return _STATUS_CODES["generic_permanent"]


def _classify_action(response_code: int) -> str:
    """Classify the DSN action field."""
    if 500 <= response_code < 600:
        return "failed"
    if 400 <= response_code < 500:
        return "delayed"
    return "failed"


def _extract_original_headers(raw_message: bytes) -> str:
    """Extract only the headers from a raw RFC 822 message."""
    # Find the blank line separating headers from body
    for sep in (b"\r\n\r\n", b"\n\n"):
        idx = raw_message.find(sep)
        if idx != -1:
            return raw_message[:idx].decode("utf-8", errors="replace")
    # No separator found — return all (likely headers only)
    return raw_message.decode("utf-8", errors="replace")


class BounceGenerator:
    """Generates DSN bounce messages (RFC 3464) for failed deliveries."""

    def __init__(self, config: SmtpOutboundConfig) -> None:
        self._hostname = config.mail_hostname

    def generate(
        self,
        original_sender: str,
        original_recipient: str,
        original_message: bytes,
        error_message: str,
        response_code: int,
    ) -> bytes:
        """Generate a DSN bounce message.

        Args:
            original_sender: The original envelope sender (who will receive the bounce).
            original_recipient: The intended recipient that failed.
            original_message: Raw bytes of the original message.
            error_message: Human-readable error description.
            response_code: SMTP response code from the failed delivery.

        Returns:
            Raw RFC 822 bytes of the DSN bounce message.
        """
        now = datetime.now(UTC)
        status_code = _classify_status(response_code, error_message)
        action = _classify_action(response_code)

        # Build multipart/report manually to avoid Python 3.13 email
        # module bugs with message/delivery-status sub-parts.
        boundary = f"=_bounce_{uuid.uuid4().hex}"
        message_id = f"<bounce.{uuid.uuid4().hex}@{self._hostname}>"

        human_text = self._build_human_readable(
            original_sender=original_sender,
            original_recipient=original_recipient,
            error_message=error_message,
            status_code=status_code,
            now=now,
        )

        dsn_text = self._build_delivery_status(
            original_recipient=original_recipient,
            status_code=status_code,
            action=action,
            error_message=error_message,
            response_code=response_code,
            now=now,
        )

        original_headers = _extract_original_headers(original_message)

        date_str = format_datetime(now)

        # Assemble the raw RFC 822 multipart/report message
        parts: list[str] = []

        # Envelope headers
        parts.append(f"From: Mail Delivery System <mailer-daemon@{self._hostname}>")
        parts.append(f"To: {original_sender}")
        parts.append("Subject: Undelivered Mail Returned to Sender")
        parts.append(f"Date: {date_str}")
        parts.append(f"Message-ID: {message_id}")
        parts.append("MIME-Version: 1.0")
        parts.append("Auto-Submitted: auto-replied")
        parts.append(
            f"Content-Type: multipart/report; report-type=delivery-status;\r\n"
            f'\tboundary="{boundary}"'
        )
        parts.append("")  # blank line separating headers from body

        # Part 1: text/plain (human-readable)
        parts.append(f"--{boundary}")
        parts.append("Content-Type: text/plain; charset=utf-8")
        parts.append("")
        parts.append(human_text)

        # Part 2: message/delivery-status
        parts.append(f"--{boundary}")
        parts.append("Content-Type: message/delivery-status")
        parts.append("")
        parts.append(dsn_text)

        # Part 3: text/rfc822-headers (original message headers)
        parts.append(f"--{boundary}")
        parts.append("Content-Type: text/rfc822-headers")
        parts.append("")
        parts.append(original_headers)

        # Closing boundary
        parts.append(f"--{boundary}--")
        parts.append("")

        return "\r\n".join(parts).encode("utf-8")

    def _build_human_readable(
        self,
        original_sender: str,
        original_recipient: str,
        error_message: str,
        status_code: str,
        now: datetime,
    ) -> str:
        """Build the human-readable part of the DSN."""
        return (
            f"This is the mail system at host {self._hostname}.\n"
            f"\n"
            f"I'm sorry to have to inform you that your message could not\n"
            f"be delivered to one or more recipients. It's attached below.\n"
            f"\n"
            f"For further assistance, please send mail to postmaster.\n"
            f"\n"
            f"If you do so, please include this problem report.\n"
            f"\n"
            f"                   The mail system\n"
            f"\n"
            f"<{original_recipient}>: host delivery failed.\n"
            f"    Status: {status_code}\n"
            f"    Diagnostic: {error_message}\n"
            f"    Time: {now.strftime('%a, %d %b %Y %H:%M:%S %z')}\n"
        )

    def _build_delivery_status(
        self,
        original_recipient: str,
        status_code: str,
        action: str,
        error_message: str,
        response_code: int,
        now: datetime,
    ) -> str:
        """Build the message/delivery-status body (RFC 3464 §2).

        Contains per-message and per-recipient DSN fields.
        """
        arrival_date = format_datetime(now)
        last_attempt_date = format_datetime(now)

        # Per-message fields
        per_message = f"Reporting-MTA: dns;{self._hostname}\nArrival-Date: {arrival_date}\n"

        # Per-recipient fields
        diagnostic = f"smtp;{response_code} {error_message}" if response_code else error_message
        per_recipient = (
            f"\n"
            f"Final-Recipient: rfc822;{original_recipient}\n"
            f"Original-Recipient: rfc822;{original_recipient}\n"
            f"Action: {action}\n"
            f"Status: {status_code}\n"
            f"Diagnostic-Code: {diagnostic}\n"
            f"Last-Attempt-Date: {last_attempt_date}\n"
        )

        return per_message + per_recipient
