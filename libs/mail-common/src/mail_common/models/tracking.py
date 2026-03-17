"""Email tracking models — open and click events."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from mail_common.models.base import Base, generate_uuid


class TrackingEvent(Base):
    """Individual open or click tracking event.

    Open events are recorded when the tracking pixel is loaded.
    Click events are recorded when a tracked link is clicked.
    """

    __tablename__ = "tracking_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(20), nullable=False)  # "open" or "click"
    recipient: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)  # For click events
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_tracking_events_message_id", "message_id"),
        Index("ix_tracking_events_type_created", "event_type", "created_at"),
    )

    def __repr__(self) -> str:
        return f"<TrackingEvent(type={self.event_type}, message_id={self.message_id})>"
