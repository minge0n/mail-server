"""Mailbox management endpoints — list, delegation sub-routes.

Mailboxes are first-class entities separate from Users.
Delegation allows granting other users access to a mailbox with specific permissions.
"""

import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_dashboard_access
from mail_common.models import Domain, Mailbox, Policy, Role, RolePolicy, User, UserRole
from mail_common.schemas.mailbox import MailboxResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mailboxes", tags=["mailboxes"])

# Valid mail-level permissions that can be delegated.
DELEGATABLE_PERMISSIONS = frozenset({"mail:read", "mail:send", "mail:manage"})


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class DelegateGrantRequest(BaseModel):
    """Body for granting mailbox delegation."""

    user_id: uuid.UUID
    permissions: list[str] = Field(
        ...,
        min_length=1,
        description="Permissions to grant (mail:read, mail:send, mail:manage)",
    )


class DelegateResponse(BaseModel):
    """Response for a mailbox delegate."""

    user_id: uuid.UUID
    username: str
    permissions: list[str]
    granted_at: str

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Existing mailbox list endpoint
# ---------------------------------------------------------------------------


@router.get("", response_model=list[MailboxResponse])
async def list_mailboxes(
    type: str | None = Query(None, pattern=r"^(personal|shared|system)$"),
    domain: str | None = Query(None),
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[Mailbox]:
    """List all mailboxes with optional filters.

    Query params:
        type: Filter by mailbox type (personal, shared, system).
        domain: Filter by domain name (e.g., example.com).
        page: Page number (1-indexed).
        per_page: Items per page (max 200).
    """
    stmt = select(Mailbox)

    if type is not None:
        stmt = stmt.where(Mailbox.type == type)

    if domain is not None:
        stmt = stmt.join(Domain, Mailbox.domain_id == Domain.id).where(Domain.name == domain)

    offset = (page - 1) * per_page
    stmt = stmt.order_by(Mailbox.address).offset(offset).limit(per_page)

    result = await session.execute(stmt)
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# Delegation sub-routes
# ---------------------------------------------------------------------------


@router.get("/{mailbox_id}/delegates", response_model=list[DelegateResponse])
async def list_delegates(
    mailbox_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[dict[str, Any]]:
    """List all users who have delegated access to a mailbox.

    Delegates are identified by UserRole entries whose scope includes this
    mailbox address and whose role policies grant mail:* actions.
    """
    mailbox = await session.get(Mailbox, mailbox_id)
    if mailbox is None:
        raise HTTPException(status_code=404, detail="Mailbox not found")

    # Find UserRole entries that have this mailbox in their scope
    result = await session.execute(
        select(UserRole).where(
            UserRole.scope.isnot(None),
        )
    )
    user_roles = result.scalars().all()

    delegates: list[dict[str, Any]] = []
    seen_user_ids: set[uuid.UUID] = set()

    for ur in user_roles:
        scope = ur.scope or {}
        scope_mailboxes: list[str] = scope.get("mailboxes", [])
        if mailbox.address not in scope_mailboxes:
            continue
        if ur.user_id in seen_user_ids:
            continue
        seen_user_ids.add(ur.user_id)

        # Resolve user name
        delegate_user = await session.get(User, ur.user_id)
        if delegate_user is None:
            continue

        # Extract permissions from the role's policies
        permissions = await _extract_mail_permissions(ur.role_id, session)

        delegates.append(
            {
                "user_id": ur.user_id,
                "username": delegate_user.username,
                "permissions": permissions,
                "granted_at": ur.granted_at.isoformat(),
            }
        )

    return delegates


@router.post("/{mailbox_id}/delegates", response_model=DelegateResponse, status_code=201)
async def grant_delegate(
    mailbox_id: uuid.UUID,
    body: DelegateGrantRequest,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    """Grant a user delegated access to a mailbox.

    Creates a dynamic policy + role for the delegation and assigns it
    to the target user with mailbox-scoped access.
    """
    mailbox = await session.get(Mailbox, mailbox_id)
    if mailbox is None or not mailbox.is_active:
        raise HTTPException(status_code=404, detail="Mailbox not found or inactive")

    target_user = await session.get(User, body.user_id)
    if target_user is None:
        raise HTTPException(status_code=404, detail="Target user not found")

    # Validate permissions
    invalid = set(body.permissions) - DELEGATABLE_PERMISSIONS
    if invalid:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid permissions: {', '.join(sorted(invalid))}. "
            f"Allowed: {', '.join(sorted(DELEGATABLE_PERMISSIONS))}",
        )

    # Check for existing delegation
    existing = await session.execute(
        select(UserRole).where(
            UserRole.user_id == body.user_id,
            UserRole.scope.isnot(None),
        )
    )
    for ur in existing.scalars().all():
        scope = ur.scope or {}
        if mailbox.address in scope.get("mailboxes", []):
            raise HTTPException(
                status_code=409,
                detail="User already has delegated access to this mailbox",
            )

    # Create a delegation policy
    policy_name = f"delegate-{mailbox.address}-{target_user.username}"
    policy = Policy(
        name=policy_name,
        description=f"Delegation policy for {target_user.username} on {mailbox.address}",
        document={
            "version": "2024-01-01",
            "statements": [
                {
                    "sid": "delegation",
                    "effect": "allow",
                    "actions": list(body.permissions),
                    "resources": [f"mailbox:{mailbox.address}"],
                }
            ],
        },
        is_system=False,
    )
    session.add(policy)
    await session.flush()

    # Create a delegation role
    role_name = f"delegate-{mailbox.address}-{target_user.username}"
    role = Role(
        name=role_name,
        description=f"Delegated access to {mailbox.address}",
        is_system=False,
    )
    session.add(role)
    await session.flush()

    # Link policy to role
    rp = RolePolicy(role_id=role.id, policy_id=policy.id)
    session.add(rp)

    # Assign role to user with mailbox scope
    granter_id = user.get("sub")
    user_role = UserRole(
        user_id=body.user_id,
        role_id=role.id,
        scope={"mailboxes": [mailbox.address]},
        granted_by=uuid.UUID(granter_id) if granter_id else None,
    )
    session.add(user_role)
    await session.flush()

    logger.info(
        "Delegation granted: %s -> %s (permissions: %s)",
        target_user.username,
        mailbox.address,
        body.permissions,
    )

    return {
        "user_id": body.user_id,
        "username": target_user.username,
        "permissions": list(body.permissions),
        "granted_at": user_role.granted_at.isoformat(),
    }


@router.delete("/{mailbox_id}/delegates/{delegate_user_id}", status_code=204)
async def revoke_delegate(
    mailbox_id: uuid.UUID,
    delegate_user_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    """Revoke a user's delegated access to a mailbox.

    Removes the UserRole entry and the associated delegation Role/Policy.
    """
    mailbox = await session.get(Mailbox, mailbox_id)
    if mailbox is None:
        raise HTTPException(status_code=404, detail="Mailbox not found")

    # Find and remove user roles scoped to this mailbox
    result = await session.execute(
        select(UserRole).where(
            UserRole.user_id == delegate_user_id,
            UserRole.scope.isnot(None),
        )
    )
    found = False
    for ur in result.scalars().all():
        scope = ur.scope or {}
        if mailbox.address in scope.get("mailboxes", []):
            # Also clean up the role and policy
            role = await session.get(Role, ur.role_id)
            if role and not role.is_system:
                # Delete associated policies
                rp_result = await session.execute(
                    select(RolePolicy).where(RolePolicy.role_id == role.id)
                )
                for rp in rp_result.scalars().all():
                    policy = await session.get(Policy, rp.policy_id)
                    if policy and not policy.is_system:
                        await session.delete(policy)
                    await session.delete(rp)
                await session.delete(role)
            await session.delete(ur)
            found = True

    if not found:
        raise HTTPException(status_code=404, detail="Delegation not found")

    await session.flush()
    logger.info(
        "Delegation revoked: user %s from mailbox %s",
        delegate_user_id,
        mailbox.address,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _extract_mail_permissions(role_id: uuid.UUID, session: AsyncSession) -> list[str]:
    """Extract mail:* permissions from a role's policies."""
    rp_result = await session.execute(select(RolePolicy).where(RolePolicy.role_id == role_id))
    permissions: set[str] = set()
    for rp in rp_result.scalars().all():
        policy = await session.get(Policy, rp.policy_id)
        if policy and policy.document:
            for stmt in policy.document.get("statements", []):
                if stmt.get("effect") == "allow":
                    for action in stmt.get("actions", []):
                        if action.startswith("mail:"):
                            permissions.add(action)
    return sorted(permissions)
