"""Pydantic schemas for API key CRUD operations."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class ApiKeyCreate(BaseModel):
    """Schema for creating an API key."""

    name: str = Field(..., min_length=1, max_length=255)
    allowed_protocols: list[str] = Field(default=["smtp", "imap"])
    expires_at: datetime | None = None


class ApiKeyResponse(BaseModel):
    """Schema for API key response (does NOT include the raw key)."""

    id: uuid.UUID
    name: str
    key_prefix: str
    allowed_protocols: list[str]
    expires_at: datetime | None
    last_used_at: datetime | None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class ApiKeyCreateResponse(ApiKeyResponse):
    """Schema for API key creation response — includes the raw key (shown once)."""

    key: str  # Full plaintext key, returned only on creation
