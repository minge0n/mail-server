"""Outbound queue management endpoints — monitoring, retry, flush.

Provides admin visibility into the outbound mail queue and controls
for force-retrying or deleting queued messages.
"""

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_dashboard_access
from mail_common.models.queue import OutboundMessage, OutboundStatus

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/queue", tags=["queue"])


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class QueueStatsResponse(BaseModel):
    """Aggregate queue statistics by status."""

    pending: int = 0
    sending: int = 0
    sent: int = 0
    failed: int = 0
    deferred: int = 0
    total: int = 0


class QueueMessageResponse(BaseModel):
    """Single queue message response."""

    id: uuid.UUID
    message_id: uuid.UUID
    sender: str
    recipient: str
    status: str
    retry_count: int
    next_retry_at: datetime | None
    last_error: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class FlushResult(BaseModel):
    """Result of a queue flush operation."""

    updated_count: int


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("/stats", response_model=QueueStatsResponse)
async def queue_stats(
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, int]:
    """Get queue message counts grouped by status."""
    result = await session.execute(
        select(OutboundMessage.status, func.count()).group_by(OutboundMessage.status)
    )
    counts: dict[str, int] = {}
    total = 0
    for status_val, count in result.all():
        counts[status_val.value if hasattr(status_val, "value") else status_val] = count
        total += count

    return {
        "pending": counts.get("pending", 0),
        "sending": counts.get("sending", 0),
        "sent": counts.get("sent", 0),
        "failed": counts.get("failed", 0),
        "deferred": counts.get("deferred", 0),
        "total": total,
    }


@router.get("/messages", response_model=list[QueueMessageResponse])
async def list_queue_messages(
    status_filter: str | None = Query(
        None,
        alias="status",
        pattern=r"^(pending|sending|sent|failed|deferred)$",
    ),
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[OutboundMessage]:
    """List queue messages with optional status filter and pagination."""
    stmt = select(OutboundMessage)

    if status_filter is not None:
        stmt = stmt.where(OutboundMessage.status == OutboundStatus(status_filter))

    offset = (page - 1) * per_page
    stmt = stmt.order_by(OutboundMessage.created_at.desc()).offset(offset).limit(per_page)

    result = await session.execute(stmt)
    return list(result.scalars().all())


@router.get("/messages/{message_id}", response_model=QueueMessageResponse)
async def get_queue_message(
    message_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> OutboundMessage:
    """Get details of a single queue message."""
    msg = await session.get(OutboundMessage, message_id)
    if msg is None:
        raise HTTPException(status_code=404, detail="Queue message not found")
    return msg


@router.post("/messages/{message_id}/retry", response_model=QueueMessageResponse)
async def retry_queue_message(
    message_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> OutboundMessage:
    """Force retry a failed or deferred queue message.

    Resets the message to pending status with next_retry_at = now,
    so it will be picked up by the outbound worker immediately.
    """
    msg = await session.get(OutboundMessage, message_id)
    if msg is None:
        raise HTTPException(status_code=404, detail="Queue message not found")

    if msg.status not in (OutboundStatus.FAILED, OutboundStatus.DEFERRED):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot retry message in '{msg.status.value}' status. "
            "Only 'failed' or 'deferred' messages can be retried.",
        )

    msg.status = OutboundStatus.PENDING
    msg.next_retry_at = datetime.now(UTC)
    msg.last_error = None
    await session.flush()
    await session.refresh(msg)

    logger.info("Queue message force-retried: %s", message_id)
    return msg


@router.delete("/messages/{message_id}", status_code=204)
async def delete_queue_message(
    message_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    """Delete a queue message permanently."""
    msg = await session.get(OutboundMessage, message_id)
    if msg is None:
        raise HTTPException(status_code=404, detail="Queue message not found")

    await session.delete(msg)
    await session.flush()

    logger.info("Queue message deleted: %s", message_id)


@router.post("/flush", response_model=FlushResult)
async def flush_deferred(
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, int]:
    """Flush all deferred messages — reset them to pending for immediate retry.

    Updates all messages with status=deferred to status=pending and
    sets next_retry_at to now.
    """
    result = await session.execute(
        update(OutboundMessage)
        .where(OutboundMessage.status == OutboundStatus.DEFERRED)
        .values(
            status=OutboundStatus.PENDING,
            next_retry_at=datetime.now(UTC),
            last_error=None,
        )
    )

    count = result.rowcount  # type: ignore[union-attr]
    await session.flush()

    logger.info("Queue flush: %d deferred messages reset to pending", count)
    return {"updated_count": count}
