"""Sending statistics and analytics endpoints."""

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_dashboard_access
from mail_common.models.sending_event import SendingEvent

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/stats", tags=["statistics"])


class DailyStats(BaseModel):
    date: str
    queued: int = 0
    delivered: int = 0
    bounced: int = 0
    failed: int = 0
    opened: int = 0
    clicked: int = 0
    complained: int = 0
    unsubscribed: int = 0


class StatsOverview(BaseModel):
    total_sent: int
    total_delivered: int
    total_bounced: int
    total_failed: int
    total_opened: int
    total_clicked: int
    delivery_rate: float
    open_rate: float
    click_rate: float


class StatsSummary(BaseModel):
    overview: StatsOverview
    daily: list[DailyStats]


@router.get("/summary", response_model=StatsSummary)
async def get_stats_summary(
    domain_id: uuid.UUID | None = None,
    days: int = Query(30, ge=1, le=90),
    tag: str | None = None,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> StatsSummary:
    """Get sending statistics summary with daily breakdown."""
    since = datetime.now(timezone.utc) - timedelta(days=days)

    # Base filter
    base_filter = [SendingEvent.created_at >= since]
    if domain_id:
        base_filter.append(SendingEvent.domain_id == domain_id)

    # Aggregate totals by event type
    stmt = (
        select(SendingEvent.event_type, func.count())
        .where(*base_filter)
        .group_by(SendingEvent.event_type)
    )

    # If tag filter, we need to check JSON contains
    if tag:
        stmt = stmt.where(SendingEvent.tags.contains([tag]))

    result = await session.execute(stmt)
    totals: dict[str, int] = {}
    for event_type, count in result.all():
        totals[event_type] = count

    total_sent = totals.get("queued", 0)
    total_delivered = totals.get("delivered", 0)
    total_bounced = totals.get("bounced", 0)
    total_failed = totals.get("failed", 0)
    total_opened = totals.get("opened", 0)
    total_clicked = totals.get("clicked", 0)

    overview = StatsOverview(
        total_sent=total_sent,
        total_delivered=total_delivered,
        total_bounced=total_bounced,
        total_failed=total_failed,
        total_opened=total_opened,
        total_clicked=total_clicked,
        delivery_rate=round(total_delivered / max(total_sent, 1) * 100, 1),
        open_rate=round(total_opened / max(total_delivered, 1) * 100, 1),
        click_rate=round(total_clicked / max(total_delivered, 1) * 100, 1),
    )

    # Daily breakdown
    daily_stmt = (
        select(
            func.date_trunc("day", SendingEvent.created_at).label("day"),
            SendingEvent.event_type,
            func.count().label("cnt"),
        )
        .where(*base_filter)
        .group_by("day", SendingEvent.event_type)
        .order_by("day")
    )
    if tag:
        daily_stmt = daily_stmt.where(SendingEvent.tags.contains([tag]))

    daily_result = await session.execute(daily_stmt)
    daily_map: dict[str, dict[str, int]] = {}
    for day, event_type, cnt in daily_result.all():
        day_str = day.strftime("%Y-%m-%d")
        if day_str not in daily_map:
            daily_map[day_str] = {}
        daily_map[day_str][event_type] = cnt

    daily = [
        DailyStats(
            date=day_str, **{k: v for k, v in events.items() if k in DailyStats.model_fields}
        )
        for day_str, events in sorted(daily_map.items())
    ]

    return StatsSummary(overview=overview, daily=daily)


@router.get("/events")
async def list_events(
    domain_id: uuid.UUID | None = None,
    event_type: str | None = None,
    tag: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    """List individual sending events with filters."""
    stmt = select(SendingEvent)
    count_stmt = select(func.count()).select_from(SendingEvent)

    if domain_id:
        stmt = stmt.where(SendingEvent.domain_id == domain_id)
        count_stmt = count_stmt.where(SendingEvent.domain_id == domain_id)
    if event_type:
        stmt = stmt.where(SendingEvent.event_type == event_type)
        count_stmt = count_stmt.where(SendingEvent.event_type == event_type)
    if tag:
        stmt = stmt.where(SendingEvent.tags.contains([tag]))
        count_stmt = count_stmt.where(SendingEvent.tags.contains([tag]))

    total = (await session.execute(count_stmt)).scalar_one()
    offset = (page - 1) * page_size
    stmt = stmt.order_by(SendingEvent.created_at.desc()).offset(offset).limit(page_size)
    result = await session.execute(stmt)
    events = list(result.scalars().all())

    return {
        "items": [
            {
                "id": str(e.id),
                "message_id": str(e.message_id),
                "event_type": e.event_type,
                "recipient": e.recipient,
                "tags": e.tags,
                "metadata": e.metadata,
                "created_at": e.created_at.isoformat(),
            }
            for e in events
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }
