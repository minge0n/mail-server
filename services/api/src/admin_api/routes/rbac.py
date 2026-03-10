"""RBAC Admin API routes — Role, Policy, and UserRole management.

Endpoints:
- Role CRUD: GET/POST /roles, GET/PATCH/DELETE /roles/{id}
- Policy attach/detach: POST/DELETE /roles/{id}/policies/{policy_id}
- Policy CRUD: GET/POST /policies, GET/PUT/DELETE /policies/{id}
- User role management: GET/POST/DELETE /users/{user_id}/roles
- RBAC simulation: POST /rbac/simulate
- Internal permission check: POST /internal/check-permission

See .plans/rbac-system.md and .plans/phase05-auth-users.md (Track 5C).
"""

import logging
import uuid
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from admin_api.deps import get_session, require_dashboard_access
from mail_common.models.rbac import Policy, Role, RolePolicy, UserRole
from mail_common.models.user import User
from mail_common.schemas.rbac import (
    PolicyCreate,
    PolicyResponse,
    PolicyUpdate,
    RbacSimulateRequest,
    RbacSimulateResponse,
    RoleCreate,
    RoleResponse,
    RoleUpdate,
    UserRoleAssign,
    UserRoleResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["rbac"])


# ---------------------------------------------------------------------------
# Role CRUD
# ---------------------------------------------------------------------------


@router.get("/roles", response_model=list[RoleResponse])
async def list_roles(
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[Role]:
    """List all roles."""
    result = await session.execute(select(Role).order_by(Role.name))
    return list(result.scalars().all())


@router.post("/roles", response_model=RoleResponse, status_code=201)
async def create_role(
    body: RoleCreate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Role:
    """Create a new role (non-system)."""
    # Check for name conflict
    existing = await session.execute(select(Role).where(Role.name == body.name))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Role with name '{body.name}' already exists",
        )

    role = Role(
        name=body.name,
        description=body.description,
        is_system=False,
        is_active=True,
    )
    session.add(role)
    await session.flush()
    logger.info("Role created: %s (id=%s) by user %s", role.name, role.id, user.get("sub"))
    return role


@router.get("/roles/{role_id}", response_model=RoleResponse)
async def get_role(
    role_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Role:
    """Get a role by ID."""
    result = await session.execute(select(Role).where(Role.id == role_id))
    role = result.scalar_one_or_none()
    if role is None:
        raise HTTPException(status_code=404, detail="Role not found")
    return role


@router.patch("/roles/{role_id}", response_model=RoleResponse)
async def update_role(
    role_id: uuid.UUID,
    body: RoleUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Role:
    """Update a role. System roles cannot be modified."""
    result = await session.execute(select(Role).where(Role.id == role_id))
    role = result.scalar_one_or_none()
    if role is None:
        raise HTTPException(status_code=404, detail="Role not found")

    if role.is_system:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="System roles cannot be modified",
        )

    if body.description is not None:
        role.description = body.description
    if body.is_active is not None:
        role.is_active = body.is_active

    await session.flush()
    logger.info("Role updated: %s (id=%s) by user %s", role.name, role.id, user.get("sub"))
    return role


@router.delete("/roles/{role_id}", status_code=204)
async def delete_role(
    role_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    """Delete a role. System roles cannot be deleted."""
    result = await session.execute(select(Role).where(Role.id == role_id))
    role = result.scalar_one_or_none()
    if role is None:
        raise HTTPException(status_code=404, detail="Role not found")

    if role.is_system:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="System roles cannot be deleted",
        )

    await session.delete(role)
    await session.flush()
    logger.info("Role deleted: %s (id=%s) by user %s", role.name, role.id, user.get("sub"))


# ---------------------------------------------------------------------------
# Policy attach/detach to roles
# ---------------------------------------------------------------------------


@router.post("/roles/{role_id}/policies/{policy_id}", status_code=201)
async def attach_policy_to_role(
    role_id: uuid.UUID,
    policy_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, str]:
    """Attach a policy to a role."""
    # Verify role exists
    role_result = await session.execute(select(Role).where(Role.id == role_id))
    role = role_result.scalar_one_or_none()
    if role is None:
        raise HTTPException(status_code=404, detail="Role not found")

    if role.is_system:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot modify system role policies",
        )

    # Verify policy exists
    policy_result = await session.execute(select(Policy).where(Policy.id == policy_id))
    policy = policy_result.scalar_one_or_none()
    if policy is None:
        raise HTTPException(status_code=404, detail="Policy not found")

    # Check for existing attachment
    existing = await session.execute(
        select(RolePolicy).where(
            RolePolicy.role_id == role_id,
            RolePolicy.policy_id == policy_id,
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Policy already attached to this role",
        )

    rp = RolePolicy(role_id=role_id, policy_id=policy_id)
    session.add(rp)
    await session.flush()

    logger.info(
        "Policy '%s' attached to role '%s' by user %s",
        policy.name,
        role.name,
        user.get("sub"),
    )
    return {"status": "attached"}


@router.delete("/roles/{role_id}/policies/{policy_id}", status_code=204)
async def detach_policy_from_role(
    role_id: uuid.UUID,
    policy_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    """Detach a policy from a role."""
    # Verify role exists and is not system
    role_result = await session.execute(select(Role).where(Role.id == role_id))
    role = role_result.scalar_one_or_none()
    if role is None:
        raise HTTPException(status_code=404, detail="Role not found")

    if role.is_system:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot modify system role policies",
        )

    result = await session.execute(
        select(RolePolicy).where(
            RolePolicy.role_id == role_id,
            RolePolicy.policy_id == policy_id,
        )
    )
    rp = result.scalar_one_or_none()
    if rp is None:
        raise HTTPException(status_code=404, detail="Policy not attached to this role")

    await session.delete(rp)
    await session.flush()
    logger.info(
        "Policy detached from role '%s' by user %s",
        role.name,
        user.get("sub"),
    )


# ---------------------------------------------------------------------------
# Policy CRUD
# ---------------------------------------------------------------------------


@router.get("/policies", response_model=list[PolicyResponse])
async def list_policies(
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[Policy]:
    """List all policies."""
    result = await session.execute(select(Policy).order_by(Policy.name))
    return list(result.scalars().all())


@router.post("/policies", response_model=PolicyResponse, status_code=201)
async def create_policy(
    body: PolicyCreate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Policy:
    """Create a new policy with a validated policy document."""
    from mail_common.schemas.policy_validator import validate_policy_document

    # Check name conflict
    existing = await session.execute(select(Policy).where(Policy.name == body.name))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Policy with name '{body.name}' already exists",
        )

    # Validate policy document
    doc_dict = body.document.model_dump()
    validation = validate_policy_document(doc_dict)
    if not validation.valid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Invalid policy document",
                "errors": validation.errors,
                "warnings": validation.warnings,
            },
        )

    policy = Policy(
        name=body.name,
        description=body.description,
        document=doc_dict,
        is_system=False,
        is_active=True,
    )
    session.add(policy)
    await session.flush()
    logger.info("Policy created: %s (id=%s) by user %s", policy.name, policy.id, user.get("sub"))
    return policy


@router.get("/policies/{policy_id}", response_model=PolicyResponse)
async def get_policy(
    policy_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Policy:
    """Get a policy by ID."""
    result = await session.execute(select(Policy).where(Policy.id == policy_id))
    policy = result.scalar_one_or_none()
    if policy is None:
        raise HTTPException(status_code=404, detail="Policy not found")
    return policy


@router.put("/policies/{policy_id}", response_model=PolicyResponse)
async def update_policy(
    policy_id: uuid.UUID,
    body: PolicyUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Policy:
    """Update a policy. System policies cannot be modified."""
    from mail_common.schemas.policy_validator import validate_policy_document

    result = await session.execute(select(Policy).where(Policy.id == policy_id))
    policy = result.scalar_one_or_none()
    if policy is None:
        raise HTTPException(status_code=404, detail="Policy not found")

    if policy.is_system:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="System policies cannot be modified",
        )

    if body.description is not None:
        policy.description = body.description

    if body.document is not None:
        doc_dict = body.document.model_dump()
        validation = validate_policy_document(doc_dict)
        if not validation.valid:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "message": "Invalid policy document",
                    "errors": validation.errors,
                    "warnings": validation.warnings,
                },
            )
        policy.document = doc_dict

    if body.is_active is not None:
        policy.is_active = body.is_active

    await session.flush()
    logger.info("Policy updated: %s (id=%s) by user %s", policy.name, policy.id, user.get("sub"))
    return policy


@router.delete("/policies/{policy_id}", status_code=204)
async def delete_policy(
    policy_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    """Delete a policy. System policies cannot be deleted."""
    result = await session.execute(select(Policy).where(Policy.id == policy_id))
    policy = result.scalar_one_or_none()
    if policy is None:
        raise HTTPException(status_code=404, detail="Policy not found")

    if policy.is_system:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="System policies cannot be deleted",
        )

    await session.delete(policy)
    await session.flush()
    logger.info("Policy deleted: %s (id=%s) by user %s", policy.name, policy.id, user.get("sub"))


# ---------------------------------------------------------------------------
# User role management
# ---------------------------------------------------------------------------


@router.get("/users/{user_id}/roles", response_model=list[UserRoleResponse])
async def list_user_roles(
    user_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[dict[str, Any]]:
    """List all roles assigned to a user."""
    # Verify user exists
    user_result = await session.execute(select(User).where(User.id == user_id))
    if user_result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="User not found")

    result = await session.execute(
        select(UserRole)
        .options(selectinload(UserRole.role))
        .where(UserRole.user_id == user_id)
        .order_by(UserRole.granted_at)
    )
    user_roles = result.scalars().all()

    return [
        {
            "id": ur.id,
            "role_id": ur.role_id,
            "role_name": ur.role.name,
            "scope": ur.scope,
            "granted_by": ur.granted_by,
            "granted_at": ur.granted_at,
        }
        for ur in user_roles
    ]


@router.post("/users/{user_id}/roles", response_model=UserRoleResponse, status_code=201)
async def assign_role_to_user(
    user_id: uuid.UUID,
    body: UserRoleAssign,
    session: AsyncSession = Depends(get_session),
    current_user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    """Assign a role to a user, with optional scope."""
    # Verify user exists
    user_result = await session.execute(select(User).where(User.id == user_id))
    if user_result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="User not found")

    # Verify role exists
    role_result = await session.execute(select(Role).where(Role.id == body.role_id))
    role = role_result.scalar_one_or_none()
    if role is None:
        raise HTTPException(status_code=404, detail="Role not found")

    # Check for duplicate assignment (same user + role + scope)
    existing = await session.execute(
        select(UserRole).where(
            UserRole.user_id == user_id,
            UserRole.role_id == body.role_id,
        )
    )
    existing_ur = existing.scalar_one_or_none()
    if existing_ur is not None and existing_ur.scope == body.scope:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User already has this role with the same scope",
        )

    granter_id_str = current_user.get("sub")
    granter_id = uuid.UUID(granter_id_str) if granter_id_str else None

    ur = UserRole(
        user_id=user_id,
        role_id=body.role_id,
        scope=body.scope,
        granted_by=granter_id,
    )
    session.add(ur)
    await session.flush()

    # TODO: Invalidate RBAC cache for this user via Redis

    logger.info(
        "Role '%s' assigned to user %s by %s (scope=%s)",
        role.name,
        user_id,
        granter_id,
        body.scope,
    )

    return {
        "id": ur.id,
        "role_id": ur.role_id,
        "role_name": role.name,
        "scope": ur.scope,
        "granted_by": ur.granted_by,
        "granted_at": ur.granted_at,
    }


@router.delete("/users/{user_id}/roles/{user_role_id}", status_code=204)
async def remove_role_from_user(
    user_id: uuid.UUID,
    user_role_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    """Remove a role assignment from a user."""
    result = await session.execute(
        select(UserRole).where(
            UserRole.id == user_role_id,
            UserRole.user_id == user_id,
        )
    )
    ur = result.scalar_one_or_none()
    if ur is None:
        raise HTTPException(status_code=404, detail="User role assignment not found")

    await session.delete(ur)
    await session.flush()
    logger.info(
        "Role assignment %s removed from user %s by %s",
        user_role_id,
        user_id,
        user.get("sub"),
    )


# ---------------------------------------------------------------------------
# RBAC simulation
# ---------------------------------------------------------------------------


@router.post("/rbac/simulate", response_model=RbacSimulateResponse)
async def simulate_rbac(
    body: RbacSimulateRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> RbacSimulateResponse:
    """Simulate an RBAC permission check for a given user/action/resource.

    Proxies to the auth service's /internal/simulate endpoint which runs
    the PolicyEngine and returns full decision detail.
    """
    auth_url = request.app.state.settings.auth_service_url

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{auth_url}/internal/simulate",
            json={
                "user_id": str(body.user_id),
                "action": body.action,
                "resource": body.resource,
            },
            timeout=10.0,
        )
        resp.raise_for_status()
        data = resp.json()

    return RbacSimulateResponse(
        allowed=data["allowed"],
        reason=data["reason"],
        matched_statement=data.get("matched_statement"),
        matched_policy=data.get("matched_policy"),
        matched_role=data.get("matched_role"),
    )


# ---------------------------------------------------------------------------
# Internal permission check (for SMTP/IMAP services)
# ---------------------------------------------------------------------------


class InternalCheckPermissionRequest(BaseModel):
    """POST /internal/check-permission request body."""

    user_id: uuid.UUID
    action: str
    resource: str


class InternalCheckPermissionResponse(BaseModel):
    """POST /internal/check-permission response body."""

    allowed: bool
    reason: str
    matched_policy: str | None = None
    matched_role: str | None = None


@router.post("/internal/check-permission", response_model=InternalCheckPermissionResponse)
async def internal_check_permission(
    body: InternalCheckPermissionRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> InternalCheckPermissionResponse:
    """Internal endpoint for SMTP/IMAP services to check RBAC permissions.

    Proxies to the auth service's /internal/check-permission endpoint.
    This endpoint does NOT require dashboard authentication (internal network only).
    """
    auth_url = request.app.state.settings.auth_service_url

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{auth_url}/internal/check-permission",
            json={
                "user_id": str(body.user_id),
                "action": body.action,
                "resource": body.resource,
            },
            timeout=10.0,
        )
        resp.raise_for_status()
        data = resp.json()

    return InternalCheckPermissionResponse(
        allowed=data["allowed"],
        reason=data["reason"],
        matched_policy=data.get("matched_policy"),
        matched_role=data.get("matched_role"),
    )
