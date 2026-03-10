"""DKIM key model — per-domain DKIM signing keys with rotation support."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mail_common.models.base import Base, TimestampMixin, generate_uuid


class DkimKey(Base, TimestampMixin):
    """A DKIM signing key for a managed domain.

    Stores an RSA key pair (private key encrypted with Fernet, public key
    as base64 DER for DNS TXT records).  Supports key rotation: at most
    one key per domain is ``is_active=True`` at any time.

    Attributes:
        id: Primary key UUID.
        domain_id: FK to the owning Domain.
        selector: DKIM selector string (e.g. ``20260305``).
        private_key_pem: Fernet-encrypted PEM-encoded RSA private key.
        public_key_dns: Base64-encoded DER public key for DNS ``p=`` value.
        is_active: Whether this key is the current signing key.
        rotated_at: Timestamp when this key was deactivated via rotation.
        expires_at: Optional expiration timestamp for lifecycle tracking.
    """

    __tablename__ = "dkim_keys"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    domain_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("domains.id", ondelete="CASCADE"),
        nullable=False,
    )
    selector: Mapped[str] = mapped_column(String(255), nullable=False)
    private_key_pem: Mapped[str] = mapped_column(Text, nullable=False)
    public_key_dns: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    domain: Mapped["Domain"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        back_populates="dkim_keys",
    )

    __table_args__ = (
        UniqueConstraint("domain_id", "selector", name="uq_dkim_keys_domain_selector"),
    )

    def __repr__(self) -> str:
        return (
            f"<DkimKey(domain_id={self.domain_id!r}, "
            f"selector={self.selector!r}, is_active={self.is_active})>"
        )
