"""Pydantic schemas for RBAC (Role, Policy, UserRole) operations."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class PolicyStatement(BaseModel):
    """A single statement in an RBAC policy document."""

    sid: str | None = None
    effect: str = Field(..., pattern=r"^(allow|deny)$")
    actions: list[str] = Field(..., min_length=1)
    resources: list[str] = Field(..., min_length=1)


class PolicyDocument(BaseModel):
    """The JSON document structure for a Policy."""

    version: str = "2024-01-01"
    statements: list[PolicyStatement] = Field(..., min_length=1)


class RoleCreate(BaseModel):
    """Schema for creating a role."""

    name: str = Field(..., min_length=1, max_length=100)
    description: str | None = None


class RoleResponse(BaseModel):
    """Schema for role response."""

    id: uuid.UUID
    name: str
    description: str | None
    is_system: bool
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class RoleUpdate(BaseModel):
    """Schema for updating a role."""

    description: str | None = None
    is_active: bool | None = None


class PolicyCreate(BaseModel):
    """Schema for creating a policy."""

    name: str = Field(..., min_length=1, max_length=100)
    description: str | None = None
    document: PolicyDocument


class PolicyResponse(BaseModel):
    """Schema for policy response."""

    id: uuid.UUID
    name: str
    description: str | None
    document: dict[str, Any]
    is_system: bool
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class PolicyUpdate(BaseModel):
    """Schema for updating a policy."""

    description: str | None = None
    document: PolicyDocument | None = None
    is_active: bool | None = None


class UserRoleAssign(BaseModel):
    """Request to assign a role to a user."""

    role_id: uuid.UUID
    scope: dict[str, Any] | None = None


class UserRoleResponse(BaseModel):
    """Schema for user role assignment response."""

    id: uuid.UUID
    role_id: uuid.UUID
    role_name: str
    scope: dict[str, Any] | None
    granted_by: uuid.UUID | None
    granted_at: datetime

    model_config = {"from_attributes": True}


class RbacSimulateRequest(BaseModel):
    """Request to simulate an RBAC permission check."""

    user_id: uuid.UUID
    action: str
    resource: str


class RbacSimulateResponse(BaseModel):
    """Response from an RBAC simulation."""

    allowed: bool
    reason: str
    matched_statement: dict[str, Any] | None = None
    matched_policy: str | None = None
    matched_role: str | None = None
