"""User-scoped endpoints — accessible to any authenticated user.

These endpoints operate on the current user's own data and do NOT require
admin-level roles.  Authentication is via JWT (get_current_user).
"""

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from admin_api.deps import get_current_user, get_session
from mail_common.models.mailbox import Mailbox
from mail_common.models.user import User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/me", tags=["me"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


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


class MailboxItem(BaseModel):
    """Mailbox visible to the current user."""

    id: str
    address: str
    type: str
    domain_name: str
    quota_bytes: int
    used_bytes: int
    is_active: bool

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/profile", response_model=ProfileResponse)
async def get_profile(
    user: dict[str, Any] = Depends(get_current_user),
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
    user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ProfileResponse:
    """Update the current user's own profile (username, preferred_language)."""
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


@router.get("/mailboxes", response_model=list[MailboxItem])
async def list_my_mailboxes(
    user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[MailboxItem]:
    """List mailboxes accessible to the current user.

    Returns personal mailboxes owned by the user plus any mailboxes
    listed in the JWT ``mailboxes`` claim (delegated access).
    """
    user_id = user.get("sub")
    mailbox_addresses: list[str] = user.get("mailboxes", [])

    # Owned mailboxes
    stmt = (
        select(Mailbox)
        .options(selectinload(Mailbox.domain))
        .where(Mailbox.owner_id == user_id, Mailbox.is_active.is_(True))
    )
    result = await session.execute(stmt)
    owned = list(result.scalars().all())

    # Delegated mailboxes (by address from JWT)
    delegated: list[Mailbox] = []
    if mailbox_addresses:
        owned_addresses = {m.address for m in owned}
        extra_addresses = [a for a in mailbox_addresses if a not in owned_addresses]
        if extra_addresses:
            stmt2 = (
                select(Mailbox)
                .options(selectinload(Mailbox.domain))
                .where(Mailbox.address.in_(extra_addresses), Mailbox.is_active.is_(True))
            )
            result2 = await session.execute(stmt2)
            delegated = list(result2.scalars().all())

    all_mailboxes = owned + delegated
    return [
        MailboxItem(
            id=str(mb.id),
            address=mb.address,
            type=mb.type,
            domain_name=mb.domain.name if mb.domain else "",
            quota_bytes=mb.quota_bytes,
            used_bytes=mb.used_bytes,
            is_active=mb.is_active,
        )
        for mb in all_mailboxes
    ]
