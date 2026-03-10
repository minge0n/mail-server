"""Mailbox model — first-class entity, separate from User."""

import enum
import uuid

from sqlalchemy import Enum, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mail_common.models.base import Base, TimestampMixin, generate_uuid


class MailboxType(str, enum.Enum):
    """Mailbox type: personal (auto-created with user), shared, or system."""

    PERSONAL = "personal"
    SHARED = "shared"
    SYSTEM = "system"


class Mailbox(Base, TimestampMixin):
    """Mailbox entity. Aliases and delivery resolve to Mailboxes, not Users.

    Types:
    - personal: Auto-created when a User is created (address = primary_email).
    - shared: Created by admins (e.g., info@, support@). No owner.
    - system: For system addresses (postmaster, mailer-daemon). No owner.
    """

    __tablename__ = "mailboxes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    address: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    domain_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("domains.id", ondelete="RESTRICT"),
        nullable=False,
    )
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    type: Mapped[MailboxType] = mapped_column(
        Enum(MailboxType, name="mailbox_type", values_callable=lambda e: [x.value for x in e]),
        nullable=False,
    )
    quota_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    used_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_aliases: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)

    # Relationships
    owner: Mapped["User | None"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "User", back_populates="mailboxes", foreign_keys=[owner_id]
    )
    domain: Mapped["Domain"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "Domain", back_populates="mailboxes", foreign_keys=[domain_id]
    )
    aliases: Mapped[list["EmailAlias"]] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "EmailAlias", back_populates="mailbox", cascade="all, delete-orphan"
    )
    folders: Mapped[list["ImapFolder"]] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "ImapFolder", back_populates="mailbox", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_mailboxes_domain_id", "domain_id"),
        Index("ix_mailboxes_owner_id", "owner_id"),
    )

    def __repr__(self) -> str:
        return f"<Mailbox(address={self.address!r}, type={self.type.value})>"
