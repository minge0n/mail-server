"""Pydantic schemas for Domain CRUD operations."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class DomainCreate(BaseModel):
    """Schema for creating a domain."""

    name: str = Field(..., min_length=1, max_length=255)


class DomainResponse(BaseModel):
    """Schema for domain response."""

    id: uuid.UUID
    name: str
    is_active: bool
    catch_all_mailbox_id: uuid.UUID | None = None
    mx_verified: bool
    spf_verified: bool
    dkim_verified: bool
    dmarc_verified: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DnsVerificationResult(BaseModel):
    """Result of a DNS verification check."""

    domain: str
    mx_verified: bool
    spf_verified: bool
    dkim_verified: bool
    dmarc_verified: bool
