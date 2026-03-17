"""Unsubscription model — per-list unsubscribe records with token-based access."""

import enum
import hashlib
import secrets
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from mail_common.models.base import Base, generate_uuid


class UnsubscribeMethod(str, enum.Enum):
    """How the unsubscription was triggered."""

    ONE_CLICK = "one_click"       # RFC 8058 List-Unsubscribe-Post
    MAILTO = "mailto"             # mailto: List-Unsubscribe
    LANDING_PAGE = "landing_page" # User visited the unsub landing page
    ADMIN = "admin"               # Manually removed by admin
    API = "api"                   # Via REST API


class Unsubscription(Base):
    """Record of a subscriber unsubscribing from a mailing list.

    Each record ties a recipient address to a mailing list.
    The token field is used for one-click and landing-page unsubscribe URLs.
    """

    __tablename__ = "unsubscriptions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    list_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("mailing_lists.id", ondelete="CASCADE"),
        nullable=False,
    )
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    token: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    method: Mapped[UnsubscribeMethod] = mapped_column(
        Enum(
            UnsubscribeMethod,
            name="unsubscribe_method",
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=True,
    )
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_unsub_list_address", "list_id", "address", unique=True),
    )

    @staticmethod
    def generate_token(list_id: str, address: str) -> str:
        """Generate a deterministic token for a list+address pair.

        Uses HMAC-like hashing so the same pair always produces the same token,
        allowing idempotent unsubscribe links.
        """
        raw = f"{list_id}:{address.lower()}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def __repr__(self) -> str:
        return f"<Unsubscription(list_id={self.list_id}, address={self.address!r})>"
