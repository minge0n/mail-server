"""Pydantic schemas for User, EmailAlias, and AuthProviderLink."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class UserCreate(BaseModel):
    """Schema for creating a new user."""

    username: str = Field(..., min_length=1, max_length=255)
    primary_email: str = Field(..., min_length=3, max_length=255)
    display_name: str | None = None
    password: str | None = Field(None, min_length=8)
    preferred_language: str = Field("en", pattern=r"^(ko|en)$")


class UserUpdate(BaseModel):
    """Schema for updating a user."""

    display_name: str | None = None
    preferred_language: str | None = Field(None, pattern=r"^(ko|en)$")
    status: str | None = Field(None, pattern=r"^(active|suspended|deleted)$")


class UserResponse(BaseModel):
    """Schema for user response."""

    id: uuid.UUID
    username: str
    primary_email: str
    display_name: str | None
    status: str
    preferred_language: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AliasCreate(BaseModel):
    """Schema for creating an email alias."""

    mailbox_id: uuid.UUID
    alias_address: str = Field(..., min_length=3, max_length=255)


class AliasResponse(BaseModel):
    """Schema for email alias response."""

    id: uuid.UUID
    mailbox_id: uuid.UUID
    alias_address: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class AuthProviderInfo(BaseModel):
    """Schema for auth provider information."""

    provider_type: str
    provider_name: str
    provider_user_id: str | None = None

    model_config = {"from_attributes": True}
