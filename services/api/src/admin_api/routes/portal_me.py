"""Portal self-service endpoints for authenticated mailbox users."""

from __future__ import annotations

import fnmatch
import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from admin_api.deps import (
    _check_mailbox_permission,
    get_session,
    require_authenticated_user,
    require_mailbox_access,
)
from mail_common.models.mailbox import Mailbox
from mail_common.models.rbac import UserRole
from mail_common.models.user import User
from mail_common.schemas.mailbox import MailboxCapabilities, PortalMailboxResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/me", tags=["portal-me"])

PORTAL_ACTIONS: tuple[tuple[str, str], ...] = (
    ("mail:read", "can_read"),
    ("mail:send", "can_send"),
    ("mail:manage", "can_manage"),
    ("mail:history:read", "can_view_history"),
    ("mail:delivery-log:read", "can_view_delivery_log"),
    ("mail:audit:read", "can_view_audit"),
)


class ProfileResponse(BaseModel):
    """Public profile of the current user."""

    id: str
    username: str
    email: str
    preferred_language: str
    is_active: bool
    roles: list[str]
    created_at: str

    model_config = {"from_attributes": True}


class UpdateProfilePayload(BaseModel):
    """Fields the user can update on their own profile."""

    username: str | None = None
    preferred_language: str | None = None


def _normalize_scope_mailbox_pattern(pattern: str) -> str:
    """Normalize mailbox scope values to bare address/wildcard patterns."""
    if pattern.startswith("mailbox:"):
        return pattern.removeprefix("mailbox:")
    return pattern


async def _load_delegated_mailboxes(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
) -> list[Mailbox]:
    """Load delegated mailbox candidates from scoped UserRole entries."""
    stmt = select(UserRole).where(UserRole.user_id == user_id, UserRole.scope.is_not(None))
    result = await session.execute(stmt)
    user_roles = list(result.scalars().all())
    if not user_roles:
        return []

    mailbox_patterns: list[str] = []
    scoped_domains: set[str] = set()
    for user_role in user_roles:
        scope = user_role.scope or {}
        scoped_domains.update(str(domain) for domain in scope.get("domains", []))
        mailbox_patterns.extend(
            _normalize_scope_mailbox_pattern(str(pattern)) for pattern in scope.get("mailboxes", [])
        )

    stmt_mailboxes = (
        select(Mailbox).options(selectinload(Mailbox.domain)).where(Mailbox.is_active.is_(True))
    )
    result_mailboxes = await session.execute(stmt_mailboxes)
    candidates = list(result_mailboxes.scalars().all())

    delegated: list[Mailbox] = []
    for mailbox in candidates:
        domain_name = mailbox.domain.name if mailbox.domain is not None else ""
        if domain_name in scoped_domains:
            delegated.append(mailbox)
            continue
        if any(fnmatch.fnmatch(mailbox.address, pattern) for pattern in mailbox_patterns):
            delegated.append(mailbox)

    unique_by_id: dict[str, Mailbox] = {str(mailbox.id): mailbox for mailbox in delegated}
    return list(unique_by_id.values())


async def _build_capabilities(
    request: Request,
    *,
    user_id: uuid.UUID,
    mailbox: Mailbox,
) -> MailboxCapabilities:
    """Resolve portal capability flags for a mailbox via auth-service RBAC checks."""
    resource = f"mailbox:{mailbox.address}"
    capability_values: dict[str, bool] = {}
    for action, field_name in PORTAL_ACTIONS:
        capability_values[field_name] = await _check_mailbox_permission(
            request,
            user_id=str(user_id),
            action=action,
            resource=resource,
        )
    return MailboxCapabilities(**capability_values)


@router.get("/profile", response_model=ProfileResponse)
async def get_profile(
    user: dict[str, Any] = Depends(require_authenticated_user),
    session: AsyncSession = Depends(get_session),
) -> ProfileResponse:
    """Return the current user's profile."""
    user_id = user.get("sub")
    result = await session.execute(select(User).where(User.id == user_id))
    db_user = result.scalar_one_or_none()
    if db_user is None:
        raise HTTPException(status_code=404, detail="User not found")

    return ProfileResponse(
        id=str(db_user.id),
        username=db_user.username,
        email=db_user.primary_email,
        preferred_language=db_user.preferred_language,
        is_active=db_user.is_active,
        roles=user.get("roles", []),
        created_at=db_user.created_at.isoformat(),
    )


@router.patch("/profile", response_model=ProfileResponse)
async def update_profile(
    payload: UpdateProfilePayload,
    user: dict[str, Any] = Depends(require_authenticated_user),
    session: AsyncSession = Depends(get_session),
) -> ProfileResponse:
    """Update the current user's own profile."""
    user_id = user.get("sub")
    result = await session.execute(select(User).where(User.id == user_id))
    db_user = result.scalar_one_or_none()
    if db_user is None:
        raise HTTPException(status_code=404, detail="User not found")

    if payload.username is not None:
        db_user.username = payload.username
    if payload.preferred_language is not None:
        if payload.preferred_language not in ("en", "ko"):
            raise HTTPException(status_code=422, detail="Language must be 'en' or 'ko'")
        db_user.preferred_language = payload.preferred_language

    await session.flush()

    return ProfileResponse(
        id=str(db_user.id),
        username=db_user.username,
        email=db_user.primary_email,
        preferred_language=db_user.preferred_language,
        is_active=db_user.is_active,
        roles=user.get("roles", []),
        created_at=db_user.created_at.isoformat(),
    )


@router.get("/mailboxes", response_model=list[PortalMailboxResponse])
async def list_my_mailboxes(
    request: Request,
    user: dict[str, Any] = Depends(require_authenticated_user),
    session: AsyncSession = Depends(get_session),
) -> list[PortalMailboxResponse]:
    """List owned and delegated mailboxes with resolved capability flags."""
    user_id = uuid.UUID(str(user.get("sub")))

    stmt = (
        select(Mailbox)
        .options(selectinload(Mailbox.domain))
        .where(Mailbox.owner_id == user_id, Mailbox.is_active.is_(True))
    )
    result = await session.execute(stmt)
    owned = list(result.scalars().all())
    owned_ids = {str(mailbox.id) for mailbox in owned}

    delegated_candidates = await _load_delegated_mailboxes(session, user_id=user_id)
    delegated = [mailbox for mailbox in delegated_candidates if str(mailbox.id) not in owned_ids]

    response_items: list[PortalMailboxResponse] = []
    for mailbox, access_type in [(mailbox, "owner") for mailbox in owned] + [
        (mailbox, "delegated") for mailbox in delegated
    ]:
        capabilities = await _build_capabilities(request, user_id=user_id, mailbox=mailbox)
        if not any(capabilities.model_dump().values()):
            continue
        response_items.append(
            PortalMailboxResponse(
                id=mailbox.id,
                address=mailbox.address,
                type=mailbox.type.value if hasattr(mailbox.type, "value") else str(mailbox.type),
                domain_name=mailbox.domain.name if mailbox.domain is not None else "",
                quota_bytes=mailbox.quota_bytes,
                used_bytes=mailbox.used_bytes,
                is_active=mailbox.is_active,
                access_type=access_type,
                capabilities=capabilities,
            )
        )

    response_items.sort(key=lambda item: (item.access_type != "owner", item.address))
    return response_items


@router.get("/mailboxes/{mailbox_id}/history/inbox")
async def get_mailbox_inbox_history(
    access: dict[str, Any] = Depends(require_mailbox_access("mail:history:read")),
) -> list[dict[str, Any]]:
    """Stub endpoint for mailbox inbox history."""
    return []


@router.get("/mailboxes/{mailbox_id}/history/sent")
async def get_mailbox_sent_history(
    access: dict[str, Any] = Depends(require_mailbox_access("mail:history:read")),
) -> list[dict[str, Any]]:
    """Stub endpoint for mailbox sent history."""
    return []


@router.get("/mailboxes/{mailbox_id}/delivery-log")
async def get_mailbox_delivery_log(
    access: dict[str, Any] = Depends(require_mailbox_access("mail:delivery-log:read")),
) -> list[dict[str, Any]]:
    """Stub endpoint for mailbox delivery log."""
    return []


@router.get("/mailboxes/{mailbox_id}/audit")
async def get_mailbox_audit_log(
    access: dict[str, Any] = Depends(require_mailbox_access("mail:audit:read")),
) -> list[dict[str, Any]]:
    """Stub endpoint for mailbox audit log."""
    return []
