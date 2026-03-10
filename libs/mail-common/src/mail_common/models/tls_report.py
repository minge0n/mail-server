"""TLS Report Entry model for TLSRPT (RFC 8460) event collection."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, func
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column

from mail_common.models.base import Base, generate_uuid


class TlsReportEntry(Base):
    """A single TLS connection event for TLSRPT reporting.

    Each row records a successful or failed TLS session with a remote
    MX server.  The daily report generator aggregates these entries by
    recipient domain and policy type to produce RFC 8460 JSON reports.

    Attributes:
        recipient_domain: The domain of the mail recipient.
        policy_type: MTA-STS policy type ("sts" or "no-policy-found").
        policy_string: Policy content lines (e.g. MTA-STS directives).
        policy_domain: Domain the policy applies to.
        mx_host: MX host pattern from the policy.
        result_type: RFC 8460 result type for failures, or empty for success.
        sending_mta_ip: IP address of our sending MTA.
        receiving_mx: Hostname of the receiving MX server.
        receiving_ip: IP address of the receiving MX server (if resolved).
        failure_reason: Human-readable failure description (optional).
        is_success: Whether this was a successful TLS session.
        created_at: Timestamp when the event was recorded.
    """

    __tablename__ = "tls_report_entries"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    recipient_domain: Mapped[str] = mapped_column(String(255), index=True)
    policy_type: Mapped[str] = mapped_column(String(50))
    policy_string: Mapped[list[str]] = mapped_column(JSON, default=list)
    policy_domain: Mapped[str] = mapped_column(String(255))
    mx_host: Mapped[str] = mapped_column(String(255))
    result_type: Mapped[str] = mapped_column(String(100))
    sending_mta_ip: Mapped[str] = mapped_column(String(45))
    receiving_mx: Mapped[str] = mapped_column(String(255))
    receiving_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_success: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    def __repr__(self) -> str:
        return (
            f"<TlsReportEntry(domain={self.recipient_domain!r}, "
            f"result={self.result_type!r}, success={self.is_success})>"
        )
