"""Certificate and ACME challenge models for TLS certificate management."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from mail_common.models.base import Base, TimestampMixin, generate_uuid


class Certificate(Base, TimestampMixin):
    """TLS certificate stored in the database.

    Stores the full certificate chain and encrypted private key for a domain.
    Supports both manually uploaded certificates and ACME-issued ones with
    optional automatic renewal.
    """

    __tablename__ = "certificates"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    domain: Mapped[str] = mapped_column(String(255), index=True)
    fullchain_pem: Mapped[str] = mapped_column(Text)
    privkey_pem: Mapped[str] = mapped_column(Text)  # Fernet-encrypted
    issuer: Mapped[str] = mapped_column(String(50))  # "letsencrypt" | "manual"
    not_before: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    not_after: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    auto_renew: Mapped[bool] = mapped_column(Boolean, default=False)
    acme_account_key: Mapped[str | None] = mapped_column(Text, nullable=True)  # Encrypted
    renewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AcmeChallengeRecord(Base):
    """ACME HTTP-01 challenge record for domain validation.

    Stored in the database so that the challenge endpoint can serve the
    key_authorization for any token, even across API restarts.
    """

    __tablename__ = "acme_challenges"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    certificate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("certificates.id", ondelete="CASCADE")
    )
    token: Mapped[str] = mapped_column(String(255), index=True)
    key_authorization: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | valid | invalid
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
