"""Mailing list and subscriber models for bulk/campaign sending."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column

from mail_common.models.base import Base, generate_uuid


class SubscriberStatus(str, enum.Enum):
    """Subscriber status within a mailing list."""

    ACTIVE = "active"
    UNSUBSCRIBED = "unsubscribed"
    BOUNCED = "bounced"
    COMPLAINED = "complained"


class MailingList(Base):
    """Mailing list for bulk/campaign sending."""

    __tablename__ = "mailing_lists"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    domain_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("domains.id", ondelete="CASCADE"),
        nullable=False,
    )
    address: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False
    )  # e.g., newsletter@example.com
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    reply_preference: Mapped[str] = mapped_column(
        String(20), default="list", nullable=False
    )  # "list" or "sender"
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (Index("ix_mailing_lists_domain_id", "domain_id"),)

    def __repr__(self) -> str:
        return f"<MailingList(address={self.address!r})>"


class Subscriber(Base):
    """Subscriber in a mailing list."""

    __tablename__ = "subscribers"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    list_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("mailing_lists.id", ondelete="CASCADE"),
        nullable=False,
    )
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    variables: Mapped[dict] = mapped_column(
        JSON, nullable=False, default=dict
    )  # Custom merge variables
    status: Mapped[SubscriberStatus] = mapped_column(
        Enum(
            SubscriberStatus,
            name="subscriber_status",
            values_callable=lambda e: [x.value for x in e],
        ),
        default=SubscriberStatus.ACTIVE,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (Index("ix_subscribers_list_address", "list_id", "address", unique=True),)

    def __repr__(self) -> str:
        return f"<Subscriber(address={self.address!r}, list_id={self.list_id})>"
