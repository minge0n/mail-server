"""User, EmailAlias, and AuthProviderLink models."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mail_common.models.base import Base, TimestampMixin, generate_uuid


class UserStatus(str, enum.Enum):
    """User account status."""

    ACTIVE = "active"
    SUSPENDED = "suspended"
    DELETED = "deleted"


class User(Base, TimestampMixin):
    """User account. No role field — permissions managed via RBAC (UserRole -> Role -> Policy)."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    username: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    primary_email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[UserStatus] = mapped_column(
        Enum(UserStatus, name="user_status"),
        default=UserStatus.ACTIVE,
        nullable=False,
    )
    preferred_language: Mapped[str] = mapped_column(String(5), default="en", nullable=False)

    # Relationships
    mailboxes: Mapped[list["Mailbox"]] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "Mailbox", back_populates="owner", foreign_keys="Mailbox.owner_id"
    )
    auth_provider_links: Mapped[list["AuthProviderLink"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    api_keys: Mapped[list["ApiKey"]] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "ApiKey", back_populates="user", cascade="all, delete-orphan"
    )
    user_roles: Mapped[list["UserRole"]] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "UserRole",
        back_populates="user",
        cascade="all, delete-orphan",
        foreign_keys="UserRole.user_id",
    )

    def __repr__(self) -> str:
        return f"<User(id={self.id}, username={self.username!r})>"


class EmailAlias(Base):
    """Email alias pointing to a Mailbox (not User). Alias resolution: alias -> mailbox."""

    __tablename__ = "email_aliases"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    mailbox_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("mailboxes.id", ondelete="CASCADE"),
        nullable=False,
    )
    alias_address: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    mailbox: Mapped["Mailbox"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "Mailbox", back_populates="aliases"
    )

    __table_args__ = (Index("ix_email_aliases_mailbox_id", "mailbox_id"),)

    def __repr__(self) -> str:
        return f"<EmailAlias(alias={self.alias_address!r}, mailbox_id={self.mailbox_id})>"


class ProviderType(str, enum.Enum):
    """Authentication provider type."""

    LOCAL = "local"
    OIDC = "oidc"


class AuthProviderLink(Base):
    """Links a user to an authentication provider (local or OIDC)."""

    __tablename__ = "auth_provider_links"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    provider_type: Mapped[ProviderType] = mapped_column(
        Enum(ProviderType, name="provider_type"), nullable=False
    )
    provider_name: Mapped[str] = mapped_column(String(100), default="local", nullable=False)
    provider_user_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    user: Mapped[User] = relationship(back_populates="auth_provider_links")

    __table_args__ = (
        UniqueConstraint(
            "provider_type",
            "provider_name",
            "provider_user_id",
            name="uq_auth_provider_link",
        ),
        Index("ix_apl_user_id", "user_id"),
    )

    def __repr__(self) -> str:
        return f"<AuthProviderLink(user_id={self.user_id}, provider={self.provider_name!r})>"
