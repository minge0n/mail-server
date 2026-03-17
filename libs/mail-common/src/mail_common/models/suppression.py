"""Suppression list models — bounce, complaint, and manual suppressions."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from mail_common.models.base import Base, generate_uuid


class SuppressionType(str, enum.Enum):
    """Reason for suppression."""

    BOUNCE = "bounce"
    COMPLAINT = "complaint"
    UNSUBSCRIBE = "unsubscribe"
    MANUAL = "manual"


class Suppression(Base):
    """Suppressed email address — prevents future sends.

    Automatically created on hard bounces and complaints.
    Can also be manually managed via API.
    """

    __tablename__ = "suppressions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    domain_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("domains.id", ondelete="CASCADE"),
        nullable=False,
    )
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[SuppressionType] = mapped_column(
        Enum(
            SuppressionType,
            name="suppression_type",
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=False,
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(
        String(50), nullable=True
    )  # e.g., "550", "5.1.1"
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_suppressions_domain_address", "domain_id", "address", unique=True),
        Index("ix_suppressions_address", "address"),
    )

    def __repr__(self) -> str:
        return f"<Suppression(address={self.address!r}, type={self.type.value})>"
