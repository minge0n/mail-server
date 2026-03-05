"""UserProvider Protocol — interface for all authentication providers.

See .plans/auth-system.md for full specification.
"""

import uuid
from typing import Any, Protocol

from mail_common.models.user import AuthProviderLink, User
from mail_common.schemas.user import UserCreate


class UserProvider(Protocol):
    """Interface implemented by all authentication providers.

    Implementations:
    - LocalProvider: Argon2id password hash verification.
    - OIDCProvider: Generic OIDC Authorization Code Flow (Phase 5).
    """

    name: str  # "local", "google", "github", "keycloak", etc.

    async def authenticate(
        self,
        credentials: dict[str, Any],
    ) -> User | None:
        """Attempt authentication. Returns User on success, None on failure."""
        ...

    async def create_user(self, data: UserCreate) -> User:
        """Create a user (provider-specific logic)."""
        ...

    async def get_user_by_id(self, user_id: uuid.UUID) -> User | None:
        """Look up a user by their UUID."""
        ...

    async def get_user_by_email(self, email: str) -> User | None:
        """Look up a user by their primary email address."""
        ...

    async def link_user(
        self,
        user: User,
        provider_data: dict[str, Any],
    ) -> AuthProviderLink:
        """Link an external provider identity to a user."""
        ...

    async def unlink_user(self, user: User) -> None:
        """Remove the provider link for a user."""
        ...
