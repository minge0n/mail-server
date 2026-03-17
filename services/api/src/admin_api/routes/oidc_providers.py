"""OIDC provider management endpoints.

This keeps the admin API import graph complete so the API service can start.
The auth service remains the public source for login discovery endpoints.
"""

import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_dashboard_access
from mail_common.models.oidc_provider import OidcProvider

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/oidc-providers", tags=["oidc-providers"])


class OidcProviderCreate(BaseModel):
    """Body for creating an OIDC provider."""

    name: str = Field(..., min_length=1, max_length=255)
    slug: str = Field(..., min_length=1, max_length=255)
    issuer_url: str = Field(..., min_length=1)
    discovery_url: str | None = None
    client_id: str = Field(..., min_length=1, max_length=255)
    client_secret: str = Field(..., min_length=1)
    scopes: str = Field("openid email profile", min_length=1, max_length=500)
    is_active: bool = True
    display_order: int = 0


class OidcProviderUpdate(BaseModel):
    """Body for updating an OIDC provider."""

    name: str | None = Field(None, min_length=1, max_length=255)
    slug: str | None = Field(None, min_length=1, max_length=255)
    issuer_url: str | None = Field(None, min_length=1)
    discovery_url: str | None = None
    client_id: str | None = Field(None, min_length=1, max_length=255)
    client_secret: str | None = Field(None, min_length=1)
    scopes: str | None = Field(None, min_length=1, max_length=500)
    is_active: bool | None = None
    display_order: int | None = None


class OidcProviderResponse(BaseModel):
    """OIDC provider response model without secrets."""

    id: uuid.UUID
    name: str
    slug: str
    issuer_url: str
    discovery_url: str | None
    client_id: str
    scopes: str
    is_active: bool
    display_order: int
    created_at: Any
    updated_at: Any

    model_config = {"from_attributes": True}


def _to_response(provider: OidcProvider) -> dict[str, Any]:
    return {
        "id": provider.id,
        "name": provider.name,
        "slug": provider.slug,
        "issuer_url": provider.issuer_url,
        "discovery_url": provider.discovery_url,
        "client_id": provider.client_id,
        "scopes": provider.scopes,
        "is_active": provider.is_active,
        "display_order": provider.display_order,
        "created_at": provider.created_at,
        "updated_at": provider.updated_at,
    }


@router.get("", response_model=list[OidcProviderResponse])
async def list_oidc_providers(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[dict[str, Any]]:
    offset = (page - 1) * per_page
    result = await session.execute(
        select(OidcProvider)
        .order_by(OidcProvider.display_order, OidcProvider.name)
        .offset(offset)
        .limit(per_page)
    )
    return [_to_response(provider) for provider in result.scalars().all()]


@router.post("", response_model=OidcProviderResponse, status_code=201)
async def create_oidc_provider(
    body: OidcProviderCreate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    existing = await session.execute(select(OidcProvider).where(OidcProvider.slug == body.slug))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="OIDC provider slug already exists")

    provider = OidcProvider(
        name=body.name,
        slug=body.slug,
        issuer_url=body.issuer_url,
        discovery_url=body.discovery_url,
        client_id=body.client_id,
        scopes=body.scopes,
        is_active=body.is_active,
        display_order=body.display_order,
    )
    provider.set_client_secret(body.client_secret)

    session.add(provider)
    await session.flush()
    await session.refresh(provider)

    logger.info("OIDC provider created: %s (slug=%s)", provider.name, provider.slug)
    return _to_response(provider)


@router.get("/{provider_id}", response_model=OidcProviderResponse)
async def get_oidc_provider(
    provider_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    provider = await session.get(OidcProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="OIDC provider not found")
    return _to_response(provider)


@router.patch("/{provider_id}", response_model=OidcProviderResponse)
async def update_oidc_provider(
    provider_id: uuid.UUID,
    body: OidcProviderUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    provider = await session.get(OidcProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="OIDC provider not found")

    update_data = body.model_dump(exclude_unset=True)

    if "slug" in update_data and update_data["slug"] != provider.slug:
        existing = await session.execute(
            select(OidcProvider).where(OidcProvider.slug == update_data["slug"])
        )
        if existing.scalar_one_or_none() is not None:
            raise HTTPException(status_code=409, detail="OIDC provider slug already exists")

    if "client_secret" in update_data:
        secret = update_data.pop("client_secret")
        if secret:
            provider.set_client_secret(secret)

    for field, value in update_data.items():
        setattr(provider, field, value)

    await session.flush()
    await session.refresh(provider)

    logger.info("OIDC provider updated: %s (id=%s)", provider.name, provider.id)
    return _to_response(provider)


@router.delete("/{provider_id}", status_code=204)
async def delete_oidc_provider(
    provider_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    provider = await session.get(OidcProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="OIDC provider not found")

    await session.delete(provider)
    await session.flush()

    logger.info("OIDC provider deleted: %s (id=%s)", provider.name, provider.id)
