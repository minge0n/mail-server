"""Auth dependencies for the Admin API.

Provides JWT verification and admin-level access control.
Fine-grained RBAC (PolicyEngine) comes in Phase 5C — MVP checks role membership only.
"""

import logging
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

# Admin-level roles that grant dashboard access (AGENTS.md rule: dashboard is admin-only)
ADMIN_ROLES = frozenset({"super_admin", "domain_admin", "operator", "auditor"})

# Cached public key (loaded once per process)
_jwt_public_key: str | None = None


def _load_public_key(path: str) -> str:
    """Load the RS256 public key from disk."""
    return Path(path).read_text().strip()


def _get_public_key(request: Request) -> str:
    """Return the cached JWT public key, loading from disk on first call."""
    global _jwt_public_key  # noqa: PLW0603
    if _jwt_public_key is None:
        settings = request.app.state.settings
        _jwt_public_key = _load_public_key(settings.jwt_public_key_path)
    return _jwt_public_key


async def get_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """Yield an async DB session from app.state.session_factory."""
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def get_current_user(request: Request) -> dict[str, Any]:
    """Extract and verify JWT from the Authorization Bearer header.

    Returns the decoded payload dict with sub, email, roles, mailboxes.
    Raises 401 if the token is missing, expired, or invalid.
    """
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = auth_header.removeprefix("Bearer ").strip()
    public_key = _get_public_key(request)
    settings = request.app.state.settings

    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid token: {exc}",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    return payload


def require_dashboard_access(
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Verify the user has at least one admin-level role for dashboard access.

    Rejects users who only have mailbox_user or no roles with 403.
    This is the MVP admin check — fine-grained RBAC comes in Phase 5C.
    """
    roles: list[str] = user.get("roles", [])
    if not any(role in ADMIN_ROLES for role in roles):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Dashboard access requires an admin-level role",
        )
    return user
