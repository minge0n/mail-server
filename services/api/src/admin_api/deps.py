"""Auth dependencies for the Admin API and portal self-service routes."""

import logging
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

import httpx
import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from mail_common.models.mailbox import Mailbox

logger = logging.getLogger(__name__)

# Admin-level roles that grant dashboard access.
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


def require_authenticated_user(
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Require a valid authenticated user without imposing admin-role checks."""
    return user


async def _check_mailbox_permission(
    request: Request,
    *,
    user_id: str,
    action: str,
    resource: str,
) -> bool:
    """Check a mailbox-scoped permission via the auth service internal API."""
    auth_url = request.app.state.settings.auth_service_url

    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{auth_url}/internal/check-permission",
            json={
                "user_id": user_id,
                "action": action,
                "resource": resource,
            },
            timeout=10.0,
        )
        response.raise_for_status()

    data = response.json()
    return bool(data.get("allowed", False))


def require_mailbox_access(action: str):
    """Return a dependency that enforces mailbox-scoped access for portal routes."""

    async def dependency(
        mailbox_id: str,
        request: Request,
        user: dict[str, Any] = Depends(get_current_user),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        mailbox = await session.get(Mailbox, mailbox_id)
        if mailbox is None or not mailbox.is_active:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mailbox not found")

        allowed = await _check_mailbox_permission(
            request,
            user_id=str(user["sub"]),
            action=action,
            resource=f"mailbox:{mailbox.address}",
        )
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Mailbox access denied",
            )

        return {"user": user, "mailbox": mailbox}

    return dependency
