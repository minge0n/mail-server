"""LocalProvider — Argon2id password authentication.

Implements UserProvider for local (password-based) authentication.
See .plans/auth-system.md for specification.
"""

import logging
import uuid
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mail_common.models.user import AuthProviderLink, ProviderType, User, UserStatus
from mail_common.schemas.user import UserCreate

logger = logging.getLogger(__name__)

# OWASP recommended Argon2id parameters:
# memory=65536 KB (64 MB), iterations=3, parallelism=4
_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=__import__("argon2.low_level", fromlist=["Type"]).Type.ID,
)


def hash_password(plain: str) -> str:
    """Hash a plaintext password with Argon2id.

    Args:
        plain: The plaintext password.

    Returns:
        The Argon2id hash string.

    Raises:
        ValueError: If the password starts with ``ms_`` (reserved for API keys).
    """
    if plain.startswith("ms_"):
        raise ValueError("Password cannot start with 'ms_' (reserved for API keys)")
    return _hasher.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plaintext password against an Argon2id hash.

    Args:
        plain: The plaintext password.
        hashed: The Argon2id hash to verify against.

    Returns:
        True if the password matches, False otherwise.
    """
    try:
        return _hasher.verify(hashed, plain)
    except VerifyMismatchError:
        return False


class LocalProvider:
    """Local password authentication provider.

    Authenticates users by verifying Argon2id password hashes stored in the DB.
    """

    name: str = "local"

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def authenticate(
        self,
        credentials: dict[str, Any],
    ) -> User | None:
        """Authenticate with username/email + password.

        Args:
            credentials: Dict with ``username`` and ``password`` keys.

        Returns:
            The User on success, None on failure.
        """
        username = credentials.get("username", "")
        password = credentials.get("password", "")

        if not username or not password:
            return None

        # Look up by username or primary_email
        stmt = select(User).where((User.username == username) | (User.primary_email == username))
        result = await self._session.execute(stmt)
        user = result.scalar_one_or_none()

        if user is None:
            logger.debug("User not found: %s", username)
            return None

        if user.status != UserStatus.ACTIVE:
            logger.debug("User suspended/deleted: %s", username)
            return None

        if user.password_hash is None:
            logger.debug("User has no local password: %s", username)
            return None

        if not verify_password(password, user.password_hash):
            logger.debug("Invalid password for user: %s", username)
            return None

        return user

    async def create_user(self, data: UserCreate) -> User:
        """Create a local user with hashed password.

        Args:
            data: User creation schema.

        Returns:
            The created User ORM instance.
        """
        password_hash = hash_password(data.password) if data.password else None

        user = User(
            username=data.username,
            primary_email=data.primary_email,
            display_name=data.display_name,
            password_hash=password_hash,
            preferred_language=data.preferred_language,
        )
        self._session.add(user)
        await self._session.flush()
        return user

    async def get_user_by_id(self, user_id: uuid.UUID) -> User | None:
        """Look up a user by UUID."""
        stmt = select(User).where(User.id == user_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_user_by_email(self, email: str) -> User | None:
        """Look up a user by primary email."""
        stmt = select(User).where(User.primary_email == email)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def link_user(
        self,
        user: User,
        provider_data: dict[str, Any],
    ) -> AuthProviderLink:
        """Create a local auth provider link for a user."""
        link = AuthProviderLink(
            user_id=user.id,
            provider_type=ProviderType.LOCAL,
            provider_name="local",
            provider_user_id=str(user.id),
        )
        self._session.add(link)
        await self._session.flush()
        return link

    async def unlink_user(self, user: User) -> None:
        """Remove the local provider link for a user."""
        stmt = select(AuthProviderLink).where(
            AuthProviderLink.user_id == user.id,
            AuthProviderLink.provider_name == "local",
        )
        result = await self._session.execute(stmt)
        link = result.scalar_one_or_none()
        if link:
            await self._session.delete(link)
            await self._session.flush()
