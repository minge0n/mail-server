"""ApiKey model — app-specific passwords for SMTP/IMAP access."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mail_common.models.base import Base, generate_uuid


class ApiKey(Base):
    """API key for SMTP/IMAP authentication.

    Format: ms_<random 32 chars> (total 35 characters).
    The raw key is returned exactly once at creation and never stored.
    Only the Argon2id hash is persisted.
    """

    __tablename__ = "api_keys"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(8), nullable=False)
    hashed_key: Mapped[str] = mapped_column(Text, nullable=False)
    allowed_protocols: Mapped[list[str]] = mapped_column(
        ARRAY(String(10)),
        default=["smtp", "imap"],
        nullable=False,
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    user: Mapped["User"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "User", back_populates="api_keys"
    )

    __table_args__ = (
        Index("ix_api_keys_user_id", "user_id"),
        Index("ix_api_keys_prefix", "key_prefix"),
    )

    def __repr__(self) -> str:
        return f"<ApiKey(prefix={self.key_prefix!r}, user_id={self.user_id})>"
