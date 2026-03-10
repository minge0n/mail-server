"""User management endpoints — CRUD with auto-provisioning.

On user creation:
1. Create User row.
2. Auto-create a personal Mailbox (address = primary_email).
3. Auto-create default IMAP folders (INBOX, Sent, Drafts, Trash, Junk).
4. Auto-assign the mailbox_user RBAC role.
"""

import logging
import uuid
from typing import Any

from argon2 import PasswordHasher
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from admin_api.deps import get_session, require_dashboard_access
from mail_common.models import (
    Domain,
    EmailAlias,
    ImapFolder,
    Mailbox,
    Role,
    User,
    UserRole,
)
from mail_common.models.mailbox import MailboxType
from mail_common.models.user import AuthProviderLink, ProviderType, UserStatus
from mail_common.schemas.user import (
    AliasResponse,
    AuthProviderInfo,
    UserCreate,
    UserResponse,
    UserUpdate,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/users", tags=["users"])

ph = PasswordHasher()

# Default IMAP folders created for every new personal mailbox.
DEFAULT_IMAP_FOLDERS = ("INBOX", "Sent", "Drafts", "Trash", "Junk")


# ---------------------------------------------------------------------------
# Response models with nested data
# ---------------------------------------------------------------------------


class MailboxBrief(BaseModel):
    """Lightweight mailbox info for user detail response."""

    id: uuid.UUID
    address: str
    type: str
    is_active: bool

    model_config = {"from_attributes": True}


class UserDetailResponse(UserResponse):
    """Extended user response with mailboxes, aliases, and auth providers."""

    mailboxes: list[MailboxBrief] = []
    aliases: list[AliasResponse] = []
    auth_providers: list[AuthProviderInfo] = []


class PasswordResetRequest(BaseModel):
    """Body for password reset."""

    new_password: str


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("", response_model=list[UserResponse])
async def list_users(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    status_filter: str | None = Query(
        None, alias="status", pattern=r"^(active|suspended|deleted)$"
    ),
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[User]:
    """List users with optional status filter and pagination."""
    stmt = select(User)

    if status_filter is not None:
        stmt = stmt.where(User.status == UserStatus(status_filter))

    offset = (page - 1) * per_page
    stmt = stmt.order_by(User.username).offset(offset).limit(per_page)

    result = await session.execute(stmt)
    return list(result.scalars().all())


@router.get("/{user_id}", response_model=UserDetailResponse)
async def get_user(
    user_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    """Get user detail with mailboxes, aliases, and auth providers."""
    result = await session.execute(
        select(User)
        .where(User.id == user_id)
        .options(
            selectinload(User.mailboxes),
            selectinload(User.auth_provider_links),
        )
    )
    target_user = result.scalar_one_or_none()
    if target_user is None:
        raise HTTPException(status_code=404, detail="User not found")

    # Gather aliases across all mailboxes
    mailbox_ids = [m.id for m in target_user.mailboxes]
    aliases: list[EmailAlias] = []
    if mailbox_ids:
        alias_result = await session.execute(
            select(EmailAlias).where(EmailAlias.mailbox_id.in_(mailbox_ids))
        )
        aliases = list(alias_result.scalars().all())

    return {
        "id": target_user.id,
        "username": target_user.username,
        "primary_email": target_user.primary_email,
        "display_name": target_user.display_name,
        "status": target_user.status.value,
        "preferred_language": target_user.preferred_language,
        "created_at": target_user.created_at,
        "updated_at": target_user.updated_at,
        "mailboxes": [
            {
                "id": m.id,
                "address": m.address,
                "type": m.type.value,
                "is_active": m.is_active,
            }
            for m in target_user.mailboxes
        ],
        "aliases": aliases,
        "auth_providers": target_user.auth_provider_links,
    }


@router.post("", response_model=UserResponse, status_code=201)
async def create_user(
    body: UserCreate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> User:
    """Create a new user.

    Auto-provisions:
    1. Personal mailbox (address = primary_email).
    2. Default IMAP folders (INBOX, Sent, Drafts, Trash, Junk).
    3. mailbox_user RBAC role.
    """
    # Check username uniqueness
    existing = await session.execute(select(User).where(User.username == body.username))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="Username already taken")

    # Check email uniqueness
    existing = await session.execute(select(User).where(User.primary_email == body.primary_email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="Email already registered")

    # Validate domain exists
    email_domain = body.primary_email.rsplit("@", 1)
    if len(email_domain) != 2:
        raise HTTPException(status_code=422, detail="Invalid email format")
    domain_name = email_domain[1].lower()

    domain_result = await session.execute(
        select(Domain).where(Domain.name == domain_name, Domain.is_active.is_(True))
    )
    domain = domain_result.scalar_one_or_none()
    if domain is None:
        raise HTTPException(
            status_code=400,
            detail=f"Domain '{domain_name}' is not a managed domain",
        )

    # Hash password if provided
    password_hash = None
    if body.password:
        password_hash = ph.hash(body.password)

    # 1. Create user
    new_user = User(
        username=body.username,
        primary_email=body.primary_email.lower(),
        display_name=body.display_name,
        password_hash=password_hash,
        preferred_language=body.preferred_language,
    )
    session.add(new_user)
    await session.flush()

    # 2. Create personal mailbox
    mailbox = Mailbox(
        address=new_user.primary_email,
        domain_id=domain.id,
        owner_id=new_user.id,
        type=MailboxType.PERSONAL,
    )
    session.add(mailbox)
    await session.flush()

    # 3. Create default IMAP folders
    for folder_name in DEFAULT_IMAP_FOLDERS:
        folder = ImapFolder(
            mailbox_id=mailbox.id,
            name=folder_name,
        )
        session.add(folder)

    # 4. Assign mailbox_user role
    role_result = await session.execute(select(Role).where(Role.name == "mailbox_user"))
    mailbox_user_role = role_result.scalar_one_or_none()
    if mailbox_user_role is not None:
        user_role = UserRole(
            user_id=new_user.id,
            role_id=mailbox_user_role.id,
            scope={
                "mailboxes": [new_user.primary_email],
            },
            granted_by=uuid.UUID(user.get("sub", "00000000-0000-0000-0000-000000000000")),
        )
        session.add(user_role)

    await session.flush()
    await session.refresh(new_user)

    logger.info(
        "User created: %s (%s) with personal mailbox %s",
        new_user.username,
        new_user.id,
        new_user.primary_email,
    )
    return new_user


@router.patch("/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: uuid.UUID,
    body: UserUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> User:
    """Update user properties (display_name, status, preferred_language)."""
    target_user = await session.get(User, user_id)
    if target_user is None:
        raise HTTPException(status_code=404, detail="User not found")

    if body.display_name is not None:
        target_user.display_name = body.display_name
    if body.status is not None:
        target_user.status = UserStatus(body.status)
    if body.preferred_language is not None:
        target_user.preferred_language = body.preferred_language

    await session.flush()
    await session.refresh(target_user)
    return target_user


@router.delete("/{user_id}", status_code=204)
async def delete_user(
    user_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    """Deactivate a user (soft delete: status -> deleted)."""
    target_user = await session.get(User, user_id)
    if target_user is None:
        raise HTTPException(status_code=404, detail="User not found")

    target_user.status = UserStatus.DELETED
    await session.flush()

    logger.info("User deactivated: %s (%s)", target_user.username, user_id)


@router.post("/{user_id}/reset-password", status_code=204)
async def reset_password(
    user_id: uuid.UUID,
    body: PasswordResetRequest,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    """Reset a user's password (admin action).

    Sets a new Argon2id-hashed password. Minimum 8 characters.
    """
    target_user = await session.get(User, user_id)
    if target_user is None:
        raise HTTPException(status_code=404, detail="User not found")

    if len(body.new_password) < 8:
        raise HTTPException(status_code=422, detail="Password must be at least 8 characters")

    target_user.password_hash = ph.hash(body.new_password)
    await session.flush()

    logger.info("Password reset for user %s (%s)", target_user.username, user_id)


@router.delete("/{user_id}/auth-providers/{provider_name}", status_code=204)
async def unlink_auth_provider(
    user_id: uuid.UUID,
    provider_name: str,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    """Unlink an OIDC auth provider from a user (admin action).

    Only OIDC provider links can be removed. Local provider links
    are not removable through this endpoint.
    """
    result = await session.execute(
        select(AuthProviderLink).where(
            AuthProviderLink.user_id == user_id,
            AuthProviderLink.provider_name == provider_name,
            AuthProviderLink.provider_type == ProviderType.OIDC,
        )
    )
    link = result.scalar_one_or_none()

    if link is None:
        raise HTTPException(
            status_code=404,
            detail=f"OIDC provider link '{provider_name}' not found for this user",
        )

    await session.delete(link)
    await session.flush()

    logger.info(
        "OIDC provider '%s' unlinked from user %s by admin %s",
        provider_name,
        user_id,
        user.get("sub"),
    )
