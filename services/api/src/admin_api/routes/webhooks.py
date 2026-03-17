"""Webhook management and tracking pixel/click endpoints."""

import hashlib
import hmac
import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_dashboard_access
from mail_common.models.domain import Domain
from mail_common.models.tracking import TrackingEvent
from mail_common.models.webhook import Webhook, WebhookDelivery

logger = logging.getLogger(__name__)

router = APIRouter(tags=["webhooks"])


# --- Webhook CRUD ---


class WebhookCreate(BaseModel):
    domain_id: uuid.UUID
    url: str
    description: str | None = None
    event_types: list[str] = Field(
        default_factory=lambda: [
            "delivered",
            "bounced",
            "failed",
            "opened",
            "clicked",
        ]
    )


class WebhookResponse(BaseModel):
    id: uuid.UUID
    domain_id: uuid.UUID
    url: str
    description: str | None
    event_types: list[str]
    is_active: bool
    created_at: str
    model_config = {"from_attributes": True}


class WebhookUpdate(BaseModel):
    url: str | None = None
    event_types: list[str] | None = None
    is_active: bool | None = None


@router.get("/api/webhooks", response_model=list[WebhookResponse])
async def list_webhooks(
    domain_id: uuid.UUID | None = None,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[Webhook]:
    stmt = select(Webhook)
    if domain_id:
        stmt = stmt.where(Webhook.domain_id == domain_id)
    stmt = stmt.order_by(Webhook.created_at.desc())
    result = await session.execute(stmt)
    return list(result.scalars().all())


@router.post("/api/webhooks", response_model=WebhookResponse, status_code=201)
async def create_webhook(
    body: WebhookCreate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Webhook:
    domain = await session.get(Domain, body.domain_id)
    if domain is None:
        raise HTTPException(status_code=400, detail="Domain not found")

    # Generate signing secret
    secret = uuid.uuid4().hex

    webhook = Webhook(
        domain_id=body.domain_id,
        url=body.url,
        description=body.description,
        secret=secret,
        event_types=body.event_types,
    )
    session.add(webhook)
    await session.flush()
    await session.refresh(webhook)
    return webhook


@router.patch("/api/webhooks/{webhook_id}", response_model=WebhookResponse)
async def update_webhook(
    webhook_id: uuid.UUID,
    body: WebhookUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Webhook:
    webhook = await session.get(Webhook, webhook_id)
    if webhook is None:
        raise HTTPException(status_code=404, detail="Webhook not found")
    if body.url is not None:
        webhook.url = body.url
    if body.event_types is not None:
        webhook.event_types = body.event_types
    if body.is_active is not None:
        webhook.is_active = body.is_active
    await session.flush()
    await session.refresh(webhook)
    return webhook


@router.delete("/api/webhooks/{webhook_id}", status_code=204)
async def delete_webhook(
    webhook_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    webhook = await session.get(Webhook, webhook_id)
    if webhook is None:
        raise HTTPException(status_code=404, detail="Webhook not found")
    await session.delete(webhook)
    await session.flush()


# --- Tracking endpoints (public, no auth) ---

TRANSPARENT_PIXEL = (
    b"\x47\x49\x46\x38\x39\x61\x01\x00\x01\x00\x80\x00\x00"
    b"\xff\xff\xff\x00\x00\x00\x21\xf9\x04\x00\x00\x00\x00"
    b"\x00\x2c\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02"
    b"\x44\x01\x00\x3b"
)


@router.get("/t/o/{message_id}")
async def track_open(
    message_id: uuid.UUID,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Record an email open event and return a 1x1 transparent pixel."""
    event = TrackingEvent(
        message_id=message_id,
        event_type="open",
        recipient="",  # Could be enriched from query params
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    session.add(event)
    await session.flush()

    return Response(content=TRANSPARENT_PIXEL, media_type="image/gif")


@router.get("/t/c/{message_id}")
async def track_click(
    message_id: uuid.UUID,
    url: str = Query(...),
    request: Request = None,  # type: ignore[assignment]
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Record a click event and redirect to the original URL."""
    from fastapi.responses import RedirectResponse

    event = TrackingEvent(
        message_id=message_id,
        event_type="click",
        recipient="",
        url=url,
        ip_address=request.client.host if request and request.client else None,
        user_agent=request.headers.get("user-agent") if request else None,
    )
    session.add(event)
    await session.flush()

    return RedirectResponse(url=url, status_code=302)
