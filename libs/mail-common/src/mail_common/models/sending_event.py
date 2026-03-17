"""Sending event model — aggregated delivery analytics."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column

from mail_common.models.base import Base, generate_uuid


class SendingEvent(Base):
    """Delivery lifecycle event for analytics and webhook dispatch.

    Every state change (delivered, bounced, opened, clicked, etc.)
    is recorded as a SendingEvent. Used for:
    - Aggregate statistics (sent/delivered/bounced/opened/clicked per domain/tag/day)
    - Webhook dispatch
    - Delivery log queries
    """

    __tablename__ = "sending_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False,
    )
    domain_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("domains.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # delivered, bounced, failed, deferred, opened, clicked, unsubscribed, complained
    recipient: Mapped[str] = mapped_column(String(255), nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    metadata: Mapped[dict] = mapped_column(
        JSON, nullable=False, default=dict
    )  # Extra context (error, url, ip, user_agent, etc.)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_sending_events_message_id", "message_id"),
        Index("ix_sending_events_domain_type_created", "domain_id", "event_type", "created_at"),
        Index("ix_sending_events_created", "created_at"),
    )

    def __repr__(self) -> str:
        return f"<SendingEvent(type={self.event_type}, message_id={self.message_id})>"
