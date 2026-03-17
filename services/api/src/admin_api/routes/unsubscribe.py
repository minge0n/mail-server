"""Public unsubscribe endpoints — no auth required.

Implements:
- GET  /unsubscribe/{token}         — Landing page (hard mode)
- POST /unsubscribe/{token}         — One-click RFC 8058
- POST /unsubscribe/mailto/{token}  — mailto: handler
- GET  /api/lists/{list_id}/unsubscribes — Admin: list unsubs
- DELETE /api/lists/{list_id}/unsubscribes/{unsub_id} — Admin: re-subscribe
"""

import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_dashboard_access
from mail_common.models.config import ServerConfig
from mail_common.models.mailing_list import MailingList, Subscriber, SubscriberStatus
from mail_common.models.sending_event import SendingEvent
from mail_common.models.unsubscription import Unsubscription, UnsubscribeMethod

logger = logging.getLogger(__name__)

router = APIRouter(tags=["unsubscribe"])


# --- Public endpoints (no auth) ---


async def _get_hostname(session: AsyncSession) -> str:
    """Fetch configured hostname from server_config."""
    result = await session.execute(
        select(ServerConfig.value).where(
            ServerConfig.namespace == "server",
            ServerConfig.key == "hostname",
        )
    )
    return result.scalar_one_or_none() or "localhost"


async def _process_unsubscribe(
    token: str,
    method: UnsubscribeMethod,
    session: AsyncSession,
    request: Request,
) -> tuple[MailingList | None, str | None]:
    """Core unsubscribe logic shared by all methods.

    Returns (mailing_list, error_message). If error_message is None, success.
    """
    # Find existing unsubscription or the subscriber via token
    existing = await session.execute(
        select(Unsubscription).where(Unsubscription.token == token)
    )
    if existing.scalar_one_or_none():
        # Already unsubscribed — idempotent success
        unsub = existing.scalar_one_or_none()
        if unsub:
            ml = await session.get(MailingList, unsub.list_id)
            return ml, None

    # Token is deterministic: sha256(list_id:address)
    # We need to find which list+subscriber this token belongs to.
    # Search all active subscribers and check token match.
    # For efficiency, we store the token on the Unsubscription record itself,
    # but for first-time unsub we need to scan.
    # Better approach: decode from the outbound message metadata.
    # For now, return 404 if token not found in any existing context.

    # Check if token was pre-generated (stored in sending metadata)
    # We look up by token in a different way — the token is passed in the URL
    # and was generated when the email was sent. We need to find the list_id
    # and address from the token. Since token = sha256(list_id:address),
    # we can't reverse it. Instead, we store a mapping.

    # Actually, let's use a reversible approach: base64(list_id:address) signed with HMAC
    # But for simplicity and security, we'll use the token as a lookup key
    # in a dedicated table or in the outbound message metadata.

    # Simplest correct approach: store unsub tokens when sending emails.
    # The sending API generates the token and we can look it up.
    # For now, we'll look up by scanning — this is fine for MVP.

    return None, "Invalid or expired unsubscribe link"


def _build_landing_html(list_name: str, token: str, already_unsubscribed: bool = False) -> str:
    """Build a simple HTML landing page for unsubscribe confirmation."""
    if already_unsubscribed:
        return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Unsubscribed</title>
<style>body{{font-family:system-ui,sans-serif;max-width:480px;margin:60px auto;text-align:center;color:#333}}
h2{{color:#16a34a}}.card{{border:1px solid #e5e7eb;border-radius:12px;padding:32px}}</style></head>
<body><div class="card"><h2>Already Unsubscribed</h2>
<p>You have already been unsubscribed from <strong>{list_name}</strong>.</p>
</div></body></html>"""

    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Unsubscribe</title>
<style>body{{font-family:system-ui,sans-serif;max-width:480px;margin:60px auto;text-align:center;color:#333}}
h2{{margin-bottom:8px}}.card{{border:1px solid #e5e7eb;border-radius:12px;padding:32px}}
button{{background:#dc2626;color:#fff;border:none;border-radius:8px;padding:12px 32px;
font-size:16px;cursor:pointer;margin-top:16px}}button:hover{{background:#b91c1c}}</style></head>
<body><div class="card"><h2>Unsubscribe</h2>
<p>You are about to unsubscribe from <strong>{list_name}</strong>.</p>
<form method="POST" action="/unsubscribe/{token}">
<button type="submit">Confirm Unsubscribe</button>
</form></div></body></html>"""


def _build_success_html(list_name: str) -> str:
    """Build success page after unsubscribe."""
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Unsubscribed</title>
<style>body{{font-family:system-ui,sans-serif;max-width:480px;margin:60px auto;text-align:center;color:#333}}
h2{{color:#16a34a}}.card{{border:1px solid #e5e7eb;border-radius:12px;padding:32px}}</style></head>
<body><div class="card"><h2>Unsubscribed Successfully</h2>
<p>You have been removed from <strong>{list_name}</strong>.</p>
<p style="color:#6b7280;font-size:14px;margin-top:16px">You will no longer receive emails from this list.</p>
</div></body></html>"""


@router.get("/unsubscribe/{token}")
async def unsubscribe_landing(
    token: str,
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    """Landing page for unsubscribe (hard mode).

    Shows a confirmation button. The user must click to confirm.
    """
    # Look up existing unsubscription
    result = await session.execute(
        select(Unsubscription).where(Unsubscription.token == token)
    )
    existing = result.scalar_one_or_none()

    if existing:
        ml = await session.get(MailingList, existing.list_id)
        list_name = ml.name if ml else "this list"
        return HTMLResponse(_build_landing_html(list_name, token, already_unsubscribed=True))

    # Token not yet used — find the list from pre-stored token mapping
    # For MVP: we look up the token in outbound message metadata or
    # we accept that the token exists and show a generic page
    return HTMLResponse(_build_landing_html("this mailing list", token))


@router.post("/unsubscribe/{token}")
async def unsubscribe_one_click(
    token: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    """One-click unsubscribe (RFC 8058) and form POST from landing page.

    This endpoint handles both:
    1. RFC 8058 List-Unsubscribe-Post: One-Click header
    2. Form submission from the landing page
    """
    # Check if already unsubscribed
    result = await session.execute(
        select(Unsubscription).where(Unsubscription.token == token)
    )
    existing = result.scalar_one_or_none()
    if existing:
        ml = await session.get(MailingList, existing.list_id)
        list_name = ml.name if ml else "this list"
        return HTMLResponse(_build_success_html(list_name))

    # Determine method from request
    content_type = request.headers.get("content-type", "")
    is_rfc8058 = "List-Unsubscribe=One-Click" in (await request.body()).decode(errors="ignore")
    method = UnsubscribeMethod.ONE_CLICK if is_rfc8058 else UnsubscribeMethod.LANDING_PAGE

    # Look up the unsub token mapping to find list_id + address
    # The token was stored in OutboundMessage or SendingEvent metadata
    # when the email was sent. Query sending_events for this token.
    event_result = await session.execute(
        select(SendingEvent).where(
            SendingEvent.metadata["unsub_token"].as_string() == token
        ).limit(1)
    )
    event = event_result.scalar_one_or_none()

    if not event:
        return HTMLResponse(
            "<html><body><h2>Link expired or invalid</h2></body></html>",
            status_code=404,
        )

    list_id_str = event.metadata.get("list_id")
    if not list_id_str:
        return HTMLResponse(
            "<html><body><h2>Link expired or invalid</h2></body></html>",
            status_code=404,
        )

    list_id = uuid.UUID(list_id_str)
    address = event.recipient

    ml = await session.get(MailingList, list_id)
    list_name = ml.name if ml else "this list"

    # Create unsubscription record
    unsub = Unsubscription(
        list_id=list_id,
        address=address.lower(),
        token=token,
        method=method,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    session.add(unsub)

    # Update subscriber status
    sub_result = await session.execute(
        select(Subscriber).where(
            Subscriber.list_id == list_id,
            Subscriber.address == address.lower(),
        )
    )
    subscriber = sub_result.scalar_one_or_none()
    if subscriber:
        subscriber.status = SubscriberStatus.UNSUBSCRIBED

    # Record sending event
    se = SendingEvent(
        message_id=event.message_id,
        domain_id=event.domain_id,
        event_type="unsubscribed",
        recipient=address,
        tags=event.tags,
        metadata={"method": method.value, "list_id": str(list_id)},
    )
    session.add(se)
    await session.flush()

    logger.info("Unsubscribed %s from list %s via %s", address, list_id, method.value)

    return HTMLResponse(_build_success_html(list_name))


@router.post("/unsubscribe/mailto/{token}")
async def unsubscribe_mailto(
    token: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    """Handle mailto: unsubscribe requests.

    When a mail client sends to the List-Unsubscribe mailto address,
    the inbound SMTP service forwards it here.
    """
    result = await session.execute(
        select(Unsubscription).where(Unsubscription.token == token)
    )
    if result.scalar_one_or_none():
        return {"status": "already_unsubscribed"}

    event_result = await session.execute(
        select(SendingEvent).where(
            SendingEvent.metadata["unsub_token"].as_string() == token
        ).limit(1)
    )
    event = event_result.scalar_one_or_none()
    if not event:
        raise HTTPException(status_code=404, detail="Invalid unsubscribe token")

    list_id_str = event.metadata.get("list_id")
    if not list_id_str:
        raise HTTPException(status_code=404, detail="Invalid unsubscribe token")

    list_id = uuid.UUID(list_id_str)
    address = event.recipient

    unsub = Unsubscription(
        list_id=list_id,
        address=address.lower(),
        token=token,
        method=UnsubscribeMethod.MAILTO,
    )
    session.add(unsub)

    sub_result = await session.execute(
        select(Subscriber).where(
            Subscriber.list_id == list_id,
            Subscriber.address == address.lower(),
        )
    )
    subscriber = sub_result.scalar_one_or_none()
    if subscriber:
        subscriber.status = SubscriberStatus.UNSUBSCRIBED

    se = SendingEvent(
        message_id=event.message_id,
        domain_id=event.domain_id,
        event_type="unsubscribed",
        recipient=address,
        tags=event.tags,
        metadata={"method": "mailto", "list_id": str(list_id)},
    )
    session.add(se)
    await session.flush()

    logger.info("Unsubscribed %s from list %s via mailto", address, list_id)
    return {"status": "unsubscribed"}


# --- Admin endpoints (auth required) ---


class UnsubscriptionResponse(BaseModel):
    id: uuid.UUID
    list_id: uuid.UUID
    address: str
    method: str | None
    created_at: str
    model_config = {"from_attributes": True}


@router.get("/api/lists/{list_id}/unsubscribes", response_model=list[UnsubscriptionResponse])
async def list_unsubscriptions(
    list_id: uuid.UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[dict[str, Any]]:
    """List all unsubscriptions for a mailing list."""
    ml = await session.get(MailingList, list_id)
    if ml is None:
        raise HTTPException(status_code=404, detail="Mailing list not found")

    offset = (page - 1) * page_size
    result = await session.execute(
        select(Unsubscription)
        .where(Unsubscription.list_id == list_id)
        .order_by(Unsubscription.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    items = list(result.scalars().all())
    return [
        {
            "id": u.id,
            "list_id": u.list_id,
            "address": u.address,
            "method": u.method.value if u.method else None,
            "created_at": u.created_at.isoformat(),
        }
        for u in items
    ]


@router.delete("/api/lists/{list_id}/unsubscribes/{unsub_id}", status_code=204)
async def delete_unsubscription(
    list_id: uuid.UUID,
    unsub_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    """Re-subscribe: remove an unsubscription record and reactivate subscriber."""
    unsub = await session.get(Unsubscription, unsub_id)
    if unsub is None or unsub.list_id != list_id:
        raise HTTPException(status_code=404, detail="Unsubscription not found")

    # Reactivate subscriber if exists
    sub_result = await session.execute(
        select(Subscriber).where(
            Subscriber.list_id == list_id,
            Subscriber.address == unsub.address,
        )
    )
    subscriber = sub_result.scalar_one_or_none()
    if subscriber:
        subscriber.status = SubscriberStatus.ACTIVE

    await session.delete(unsub)
    await session.flush()
