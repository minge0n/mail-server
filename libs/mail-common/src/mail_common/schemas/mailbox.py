"""Pydantic schemas for mailbox CRUD and portal self-service operations."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class MailboxCreate(BaseModel):
    """Schema for creating a mailbox."""

    address: str = Field(..., min_length=3, max_length=255)
    domain_id: uuid.UUID
    owner_id: uuid.UUID | None = None
    type: str = Field(..., pattern=r"^(personal|shared|system)$")
    quota_bytes: int = Field(0, ge=0)


class MailboxResponse(BaseModel):
    """Schema for mailbox response."""

    id: uuid.UUID
    address: str
    domain_id: uuid.UUID
    owner_id: uuid.UUID | None
    type: str
    quota_bytes: int
    used_bytes: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class MailboxUpdate(BaseModel):
    """Schema for updating a mailbox."""

    quota_bytes: int | None = Field(None, ge=0)
    is_active: bool | None = None


class MailboxCapabilities(BaseModel):
    """Per-mailbox capability flags for portal self-service views."""

    can_read: bool
    can_send: bool
    can_manage: bool
    can_view_history: bool
    can_view_delivery_log: bool
    can_view_audit: bool


class PortalMailboxResponse(BaseModel):
    """Mailbox representation for portal `/me/mailboxes` responses."""

    id: uuid.UUID
    address: str
    type: str
    domain_name: str
    quota_bytes: int
    used_bytes: int
    is_active: bool
    access_type: str = Field(pattern=r"^(owner|delegated)$")
    capabilities: MailboxCapabilities
