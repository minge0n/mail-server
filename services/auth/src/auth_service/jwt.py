"""RS256 JWT token management for the auth service.

Access tokens: RS256-signed, 15-minute expiry, contain user claims.
Refresh tokens: Opaque UUID, stored in DB (hashed), 7-day expiry, httpOnly cookie.

See .plans/auth-system.md and .plans/00-mvp-dashboard.md for specification.
"""

import hashlib
import logging
import uuid
from datetime import UTC, datetime

import jwt as pyjwt
from sqlalchemy import Boolean, DateTime, ForeignKey, String, func, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from mail_common.models.base import Base, generate_uuid

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# RefreshToken model (auth-service-local, not in mail_common)
# ---------------------------------------------------------------------------


class RefreshToken(Base):
    """Refresh token stored in DB for session management.

    The raw token is an opaque UUID sent as an httpOnly cookie.
    Only the SHA-256 hash is stored in the database.
    """

    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<RefreshToken(user_id={self.user_id}, revoked={self.is_revoked})>"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _hash_token(raw: str) -> str:
    """Hash a raw refresh token with SHA-256 for DB storage."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _utcnow() -> datetime:
    """Current UTC datetime (timezone-aware)."""
    return datetime.now(UTC)


# ---------------------------------------------------------------------------
# Access token (RS256)
# ---------------------------------------------------------------------------


def create_access_token(
    user_id: uuid.UUID,
    email: str,
    roles: list[str],
    mailboxes: list[str],
    private_key: str,
    *,
    expiry_seconds: int = 900,
    issuer: str = "mail-server-auth",
    audience: str = "mail-server",
) -> str:
    """Create an RS256-signed JWT access token.

    Args:
        user_id: The user's UUID.
        email: The user's primary email.
        roles: List of assigned role names.
        mailboxes: List of accessible mailbox addresses.
        private_key: RSA private key in PEM format.
        expiry_seconds: Token lifetime (default 15 minutes / 900s).
        issuer: JWT issuer claim.
        audience: JWT audience claim.

    Returns:
        Encoded JWT string.
    """
    now = _utcnow()
    payload = {
        "sub": str(user_id),
        "email": email,
        "roles": roles,
        "mailboxes": mailboxes,
        "aud": audience,
        "iss": issuer,
        "iat": int(now.timestamp()),
        "exp": int(now.timestamp()) + expiry_seconds,
    }
    return pyjwt.encode(payload, private_key, algorithm="RS256")


# ---------------------------------------------------------------------------
# Refresh token
# ---------------------------------------------------------------------------


async def create_refresh_token(
    user_id: uuid.UUID,
    session: AsyncSession,
    *,
    expiry_seconds: int = 604800,
) -> str:
    """Create an opaque refresh token and store its hash in the DB.

    Args:
        user_id: The user's UUID.
        session: Active DB session.
        expiry_seconds: Token lifetime (default 7 days / 604800s).

    Returns:
        The raw opaque token (UUID string) to be sent as an httpOnly cookie.
    """
    raw_token = str(uuid.uuid4())
    token_hash = _hash_token(raw_token)
    expires_at = _utcnow()
    expires_at = datetime.fromtimestamp(expires_at.timestamp() + expiry_seconds, tz=UTC)

    refresh = RefreshToken(
        user_id=user_id,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    session.add(refresh)
    await session.flush()

    return raw_token


# ---------------------------------------------------------------------------
# Token verification
# ---------------------------------------------------------------------------


def verify_token(
    token: str,
    public_key: str,
    *,
    issuer: str = "mail-server-auth",
    audience: str = "mail-server",
) -> dict | None:
    """Verify an RS256 JWT access token.

    Args:
        token: The encoded JWT string.
        public_key: RSA public key in PEM format.
        issuer: Expected issuer claim.
        audience: Expected audience claim.

    Returns:
        Decoded payload dict on success, None on any failure.
    """
    try:
        payload = pyjwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            issuer=issuer,
            audience=audience,
            options={"require": ["sub", "email", "roles", "exp", "iss", "aud", "iat"]},
        )
        return payload
    except pyjwt.ExpiredSignatureError:
        logger.debug("Token expired")
        return None
    except pyjwt.InvalidTokenError as exc:
        logger.debug("Invalid token: %s", exc)
        return None


async def validate_refresh_token(
    raw_token: str,
    session: AsyncSession,
) -> RefreshToken | None:
    """Validate a raw refresh token against the DB.

    Checks: exists, not revoked, not expired.

    Args:
        raw_token: The raw opaque token from the cookie.
        session: Active DB session.

    Returns:
        The RefreshToken record on success, None on failure.
    """
    token_hash = _hash_token(raw_token)
    stmt = select(RefreshToken).where(
        RefreshToken.token_hash == token_hash,
        RefreshToken.is_revoked.is_(False),
    )
    result = await session.execute(stmt)
    refresh = result.scalar_one_or_none()

    if refresh is None:
        return None

    if refresh.expires_at < _utcnow():
        return None

    return refresh


async def revoke_refresh_token(
    raw_token: str,
    session: AsyncSession,
) -> None:
    """Revoke a single refresh token by marking it as revoked."""
    token_hash = _hash_token(raw_token)
    stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    result = await session.execute(stmt)
    refresh = result.scalar_one_or_none()
    if refresh:
        refresh.is_revoked = True
        await session.flush()


async def revoke_all_user_tokens(
    user_id: uuid.UUID,
    session: AsyncSession,
) -> None:
    """Revoke all refresh tokens for a user (logout)."""
    stmt = select(RefreshToken).where(
        RefreshToken.user_id == user_id,
        RefreshToken.is_revoked.is_(False),
    )
    result = await session.execute(stmt)
    tokens = result.scalars().all()
    for tok in tokens:
        tok.is_revoked = True
    await session.flush()
