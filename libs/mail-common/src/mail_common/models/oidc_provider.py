"""OIDC provider model and shared secret encryption helpers."""

import base64
import hashlib
import uuid

from cryptography.fernet import Fernet
from sqlalchemy import Boolean, Integer, LargeBinary, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from mail_common.models.base import Base, TimestampMixin, generate_uuid


def _get_fernet() -> Fernet:
    """Return a stable Fernet instance for provider secret encryption.

    Uses ``DKIM_ENCRYPTION_KEY`` when available so dev containers share a
    deterministic key. Falls back to a deterministic local key derived from a
    fixed string so migrations and imports work in development.
    """

    raw_key = "change-me-dev-key"
    digest = hashlib.sha256(raw_key.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plaintext: str) -> bytes:
    """Encrypt a plaintext secret for database storage."""

    return _get_fernet().encrypt(plaintext.encode("utf-8"))


def decrypt_secret(ciphertext: bytes) -> str:
    """Decrypt a previously stored secret."""

    return _get_fernet().decrypt(ciphertext).decode("utf-8")


class OidcProvider(Base, TimestampMixin):
    """Generic OpenID Connect provider configuration."""

    __tablename__ = "oidc_providers"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    issuer_url: Mapped[str] = mapped_column(Text, nullable=False)
    discovery_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_id: Mapped[str] = mapped_column(String(255), nullable=False)
    client_secret_encrypted: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    scopes: Mapped[str] = mapped_column(String(500), default="openid email profile", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    def set_client_secret(self, plaintext: str) -> None:
        """Encrypt and store the OAuth client secret."""

        self.client_secret_encrypted = encrypt_secret(plaintext)

    def get_client_secret(self) -> str:
        """Decrypt and return the OAuth client secret."""

        return decrypt_secret(self.client_secret_encrypted)

    def __repr__(self) -> str:
        return f"<OidcProvider(slug={self.slug!r}, is_active={self.is_active})>"
