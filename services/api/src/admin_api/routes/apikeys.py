"""API key proxy endpoints — proxy to auth service for dashboard convenience.

Canonical API key management lives in the auth service at /auth/me/apikeys.
The Admin API proxies these endpoints so the dashboard has a single backend.
"""

import logging
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from admin_api.deps import require_dashboard_access

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/me/apikeys", tags=["apikeys"])


def _auth_service_url(request: Request) -> str:
    """Get the auth service base URL from app settings."""
    return request.app.state.settings.auth_service_url


def _forward_headers(request: Request) -> dict[str, str]:
    """Build headers to forward to the auth service (Authorization + Accept-Language)."""
    headers: dict[str, str] = {}
    if auth := request.headers.get("Authorization"):
        headers["Authorization"] = auth
    if lang := request.headers.get("Accept-Language"):
        headers["Accept-Language"] = lang
    headers["Content-Type"] = "application/json"
    return headers


@router.post("", status_code=201)
async def create_api_key(
    request: Request,
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Any:
    """Proxy: create a new API key for the current user."""
    body = await request.body()
    base_url = _auth_service_url(request)

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{base_url}/auth/me/apikeys",
            content=body,
            headers=_forward_headers(request),
            timeout=10.0,
        )

    if resp.status_code >= 400:
        raise HTTPException(status_code=resp.status_code, detail=resp.json())
    return resp.json()


@router.get("")
async def list_api_keys(
    request: Request,
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Any:
    """Proxy: list current user's API keys (without raw keys)."""
    base_url = _auth_service_url(request)

    async with httpx.AsyncClient() as client:
        resp = await client.get(
            f"{base_url}/auth/me/apikeys",
            headers=_forward_headers(request),
            timeout=10.0,
        )

    if resp.status_code >= 400:
        raise HTTPException(status_code=resp.status_code, detail=resp.json())
    return resp.json()


@router.delete("/{key_id}", status_code=204)
async def revoke_api_key(
    key_id: str,
    request: Request,
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Response:
    """Proxy: revoke an API key by ID."""
    base_url = _auth_service_url(request)

    async with httpx.AsyncClient() as client:
        resp = await client.delete(
            f"{base_url}/auth/me/apikeys/{key_id}",
            headers=_forward_headers(request),
            timeout=10.0,
        )

    if resp.status_code >= 400:
        raise HTTPException(status_code=resp.status_code, detail=resp.json())
    return Response(status_code=204)
