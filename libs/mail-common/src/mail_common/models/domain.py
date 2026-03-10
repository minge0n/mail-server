"""Domain model — managed mail domains with DNS verification status."""

import uuid

from sqlalchemy import Boolean, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mail_common.models.base import Base, TimestampMixin, generate_uuid


class Domain(Base, TimestampMixin):
    """A managed mail domain. Tracks DNS verification status."""

    __tablename__ = "domains"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    catch_all_mailbox_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("mailboxes.id", ondelete="SET NULL"),
        nullable=True,
    )
    postmaster_mailbox_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("mailboxes.id", ondelete="SET NULL"),
        nullable=True,
    )
    abuse_mailbox_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("mailboxes.id", ondelete="SET NULL"),
        nullable=True,
    )
    mx_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    spf_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    dkim_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    dmarc_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ptr_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    mta_sts_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    tls_rpt_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Relationships
    mailboxes: Mapped[list["Mailbox"]] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "Mailbox",
        back_populates="domain",
        foreign_keys="Mailbox.domain_id",
    )
    postmaster_mailbox: Mapped["Mailbox | None"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "Mailbox",
        foreign_keys=[postmaster_mailbox_id],
        lazy="joined",
    )
    abuse_mailbox: Mapped["Mailbox | None"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "Mailbox",
        foreign_keys=[abuse_mailbox_id],
        lazy="joined",
    )
    dkim_keys: Mapped[list["DkimKey"]] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "DkimKey",
        back_populates="domain",
        cascade="all, delete-orphan",
    )
    dns_override: Mapped["DomainDnsOverride | None"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "DomainDnsOverride",
        back_populates="domain",
        uselist=False,
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Domain(name={self.name!r}, is_active={self.is_active})>"
