"""Message, ImapFolder, and ImapFolderMessage models."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mail_common.models.base import Base, generate_uuid


class MessageDirection(str, enum.Enum):
    """Direction of the mail message."""

    INBOUND = "inbound"
    OUTBOUND = "outbound"


class MessageStatus(str, enum.Enum):
    """Processing status of the mail message."""

    RECEIVED = "received"
    FILTERING = "filtering"
    DELIVERED = "delivered"
    REJECTED = "rejected"
    QUARANTINED = "quarantined"
    FAILED = "failed"


class SpamAction(str, enum.Enum):
    """Spam filter verdict action."""

    ACCEPT = "accept"
    QUARANTINE = "quarantine"
    REJECT = "reject"


class Message(Base):
    """Mail message stored in the system."""

    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    sender: Mapped[str] = mapped_column(String(255), nullable=False)
    recipients: Mapped[list[dict]] = mapped_column(JSON, nullable=False)
    subject: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw: Mapped[bytes] = mapped_column(__import__("sqlalchemy").LargeBinary, nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    direction: Mapped[MessageDirection] = mapped_column(
        Enum(
            MessageDirection,
            name="message_direction",
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=False,
    )
    status: Mapped[MessageStatus] = mapped_column(
        Enum(MessageStatus, name="message_status", values_callable=lambda e: [x.value for x in e]),
        default=MessageStatus.RECEIVED,
        nullable=False,
    )
    spam_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    spam_action: Mapped[SpamAction | None] = mapped_column(
        Enum(SpamAction, name="spam_action", values_callable=lambda e: [x.value for x in e]),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationships
    folder_messages: Mapped[list["ImapFolderMessage"]] = relationship(
        back_populates="message", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("ix_messages_direction_status", "direction", "status"),)

    def __repr__(self) -> str:
        return f"<Message(id={self.id}, sender={self.sender!r}, status={self.status.value})>"


class ImapFolder(Base):
    """IMAP folder within a mailbox."""

    __tablename__ = "imap_folders"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    mailbox_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("mailboxes.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    uid_validity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    uid_next: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    message_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    recent_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Relationships
    mailbox: Mapped["Mailbox"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "Mailbox", back_populates="folders"
    )
    messages: Mapped[list["ImapFolderMessage"]] = relationship(
        back_populates="folder", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("ix_imap_folders_mailbox_id", "mailbox_id"),)

    def __repr__(self) -> str:
        return f"<ImapFolder(mailbox_id={self.mailbox_id}, name={self.name!r})>"


class ImapFolderMessage(Base):
    """Links a Message to an ImapFolder (message-to-folder relationship)."""

    __tablename__ = "imap_folder_messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    folder_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("imap_folders.id", ondelete="CASCADE"),
        nullable=False,
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False,
    )
    uid: Mapped[int] = mapped_column(Integer, nullable=False)
    flags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    internal_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationships
    folder: Mapped[ImapFolder] = relationship(back_populates="messages")
    message: Mapped[Message] = relationship(back_populates="folder_messages")

    __table_args__ = (
        Index("ix_ifm_folder_uid", "folder_id", "uid"),
        Index("ix_ifm_folder_flags", "folder_id"),
    )

    def __repr__(self) -> str:
        return f"<ImapFolderMessage(folder_id={self.folder_id}, uid={self.uid})>"
