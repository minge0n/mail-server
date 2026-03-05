"""ServerConfig and ConfigHistory models — DB-based configuration management."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column

from mail_common.models.base import Base, generate_uuid


class ServerConfig(Base):
    """DB-stored server configuration. Settings managed via Dashboard, not YAML."""

    __tablename__ = "server_config"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    namespace: Mapped[str] = mapped_column(String(100), nullable=False)
    key: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[dict | str | int | float | bool | list | None] = mapped_column(
        JSON, nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        UniqueConstraint("namespace", "key", name="uq_server_config_ns_key"),
        Index("ix_server_config_ns_key", "namespace", "key"),
    )

    def __repr__(self) -> str:
        return f"<ServerConfig(namespace={self.namespace!r}, key={self.key!r})>"


class ConfigHistory(Base):
    """Audit trail for configuration changes. Model defined in Phase 1, logic in Phase 8B."""

    __tablename__ = "config_history"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    config_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("server_config.id", ondelete="CASCADE"),
        nullable=False,
    )
    old_value: Mapped[dict | str | int | float | bool | list | None] = mapped_column(
        JSON, nullable=True
    )
    new_value: Mapped[dict | str | int | float | bool | list | None] = mapped_column(
        JSON, nullable=True
    )
    changed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<ConfigHistory(config_id={self.config_id})>"
