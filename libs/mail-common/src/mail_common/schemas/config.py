"""Pydantic schemas for ServerConfig CRUD operations."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class ServerConfigCreate(BaseModel):
    """Schema for creating a config entry."""

    namespace: str
    key: str
    value: Any


class ServerConfigUpdate(BaseModel):
    """Schema for updating a config value."""

    value: Any


class ServerConfigResponse(BaseModel):
    """Schema for a single config entry response."""

    id: uuid.UUID
    namespace: str
    key: str
    value: Any
    updated_at: datetime
    updated_by: uuid.UUID | None = None

    model_config = {"from_attributes": True}


class ConfigNamespaceResponse(BaseModel):
    """Response for GET /config/{namespace} — list of settings in a namespace."""

    namespace: str
    settings: list[ServerConfigResponse]
