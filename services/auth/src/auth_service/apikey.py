"""API key generation and verification for SMTP/IMAP app passwords.

Key format: ``ms_<random 32 alphanumeric chars>`` (total 35 characters).
Raw key is returned exactly once at creation. Only the Argon2id hash is stored.
Prefix-based lookup (first 8 chars) for efficient verification.

See .plans/auth-system.md for specification.
"""

import logging
import secrets
import string
import uuid
from datetime import UTC, datetime

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from mail_common.models.apikey import ApiKey
from mail_common.models.user import User, UserStatus

logger = logging.getLogger(__name__)

_ALPHANUMERIC = string.ascii_letters + string.digits

# Same Argon2id parameters as password hashing (OWASP recommended)
_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=__import__("argon2.low_level", fromlist=["Type"]).Type.ID,
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def generate_api_key(
    user_id: uuid.UUID,
    name: str,
    allowed_protocols: list[str],
    expires_at: datetime | None,
    session: AsyncSession,
) -> tuple[str, ApiKey]:
    """Generate a new API key for a user.

    Args:
        user_id: Owner user UUID.
        name: Human-readable label (e.g., "Thunderbird laptop").
        allowed_protocols: List of allowed protocols (["smtp", "imap"]).
        expires_at: Optional expiration datetime (None = never).
        session: Active DB session.

    Returns:
        Tuple of (raw_key, ApiKey record). The raw_key is shown once.
    """
    raw_key = "ms_" + "".join(secrets.choice(_ALPHANUMERIC) for _ in range(32))
    hashed_key = _hasher.hash(raw_key)
    key_prefix = raw_key[:8]

    api_key = ApiKey(
        user_id=user_id,
        name=name,
        key_prefix=key_prefix,
        hashed_key=hashed_key,
        allowed_protocols=allowed_protocols,
        expires_at=expires_at,
        is_active=True,
    )
    session.add(api_key)
    await session.flush()

    logger.info("API key created: prefix=%s, user_id=%s", key_prefix, user_id)
    return raw_key, api_key


async def verify_api_key(
    raw_key: str,
    protocol: str,
    session: AsyncSession,
) -> User | None:
    """Verify an API key credential.

    Uses prefix-based lookup for efficiency: extract the first 8 chars
    to narrow candidates, then verify the Argon2id hash.

    Args:
        raw_key: The full raw API key (starts with ``ms_``).
        protocol: Requested protocol ("smtp" or "imap").
        session: Active DB session.

    Returns:
        The owning User on success, None on failure.
    """
    prefix = raw_key[:8]

    # Find active, non-expired keys matching this prefix
    stmt = (
        select(ApiKey)
        .where(
            ApiKey.key_prefix == prefix,
            ApiKey.is_active.is_(True),
        )
        .options(selectinload(ApiKey.user))
    )
    result = await session.execute(stmt)
    candidates = result.scalars().all()

    for key in candidates:
        try:
            if not _hasher.verify(key.hashed_key, raw_key):
                continue
        except VerifyMismatchError:
            continue

        # Check protocol restriction
        if protocol not in key.allowed_protocols:
            logger.debug(
                "API key %s: protocol %s not allowed (allowed: %s)",
                key.key_prefix,
                protocol,
                key.allowed_protocols,
            )
            return None

        # Check expiry
        if key.expires_at is not None and key.expires_at < _utcnow():
            logger.debug("API key %s: expired", key.key_prefix)
            return None

        # Check user status
        user = key.user
        if user is None or user.status != UserStatus.ACTIVE:
            logger.debug("API key %s: user inactive/missing", key.key_prefix)
            return None

        # Update last_used_at
        stmt_update = update(ApiKey).where(ApiKey.id == key.id).values(last_used_at=_utcnow())
        await session.execute(stmt_update)
        await session.flush()

        logger.info("API key verified: prefix=%s, user_id=%s", key.key_prefix, user.id)
        return user

    return None
