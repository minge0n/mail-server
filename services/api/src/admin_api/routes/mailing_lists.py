"""Mailing list and subscriber management endpoints."""

import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_dashboard_access
from mail_common.models.domain import Domain
from mail_common.models.mailing_list import MailingList, Subscriber, SubscriberStatus

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/lists", tags=["mailing-lists"])


class ListCreate(BaseModel):
    domain_id: uuid.UUID
    address: str = Field(..., min_length=3, max_length=255)
    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    reply_preference: str = Field("list", pattern=r"^(list|sender)$")


class ListUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    reply_preference: str | None = None
    is_active: bool | None = None


class ListResponse(BaseModel):
    id: uuid.UUID
    domain_id: uuid.UUID
    address: str
    name: str
    description: str | None
    reply_preference: str
    is_active: bool
    subscriber_count: int = 0
    created_at: str
    model_config = {"from_attributes": True}


class SubscriberCreate(BaseModel):
    address: str = Field(..., min_length=3, max_length=255)
    name: str | None = None
    variables: dict[str, str] = Field(default_factory=dict)


class SubscriberResponse(BaseModel):
    id: uuid.UUID
    list_id: uuid.UUID
    address: str
    name: str | None
    variables: dict
    status: str
    created_at: str
    model_config = {"from_attributes": True}


@router.get("", response_model=list[ListResponse])
async def list_mailing_lists(
    domain_id: uuid.UUID | None = None,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[dict[str, Any]]:
    stmt = select(MailingList)
    if domain_id:
        stmt = stmt.where(MailingList.domain_id == domain_id)
    stmt = stmt.order_by(MailingList.name)
    result = await session.execute(stmt)
    lists = list(result.scalars().all())

    # Get subscriber counts
    items = []
    for ml in lists:
        count_result = await session.execute(
            select(func.count())
            .select_from(Subscriber)
            .where(
                Subscriber.list_id == ml.id,
                Subscriber.status == SubscriberStatus.ACTIVE,
            )
        )
        items.append(
            {
                "id": ml.id,
                "domain_id": ml.domain_id,
                "address": ml.address,
                "name": ml.name,
                "description": ml.description,
                "reply_preference": ml.reply_preference,
                "is_active": ml.is_active,
                "subscriber_count": count_result.scalar_one(),
                "created_at": ml.created_at.isoformat(),
            }
        )
    return items


@router.post("", response_model=ListResponse, status_code=201)
async def create_mailing_list(
    body: ListCreate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    domain = await session.get(Domain, body.domain_id)
    if domain is None:
        raise HTTPException(status_code=400, detail="Domain not found")

    existing = await session.execute(
        select(MailingList).where(MailingList.address == body.address.lower())
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="List address already exists")

    ml = MailingList(
        domain_id=body.domain_id,
        address=body.address.lower(),
        name=body.name,
        description=body.description,
        reply_preference=body.reply_preference,
    )
    session.add(ml)
    await session.flush()
    await session.refresh(ml)
    return {
        "id": ml.id,
        "domain_id": ml.domain_id,
        "address": ml.address,
        "name": ml.name,
        "description": ml.description,
        "reply_preference": ml.reply_preference,
        "is_active": ml.is_active,
        "subscriber_count": 0,
        "created_at": ml.created_at.isoformat(),
    }


@router.patch("/{list_id}", response_model=ListResponse)
async def update_mailing_list(
    list_id: uuid.UUID,
    body: ListUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    ml = await session.get(MailingList, list_id)
    if ml is None:
        raise HTTPException(status_code=404, detail="Mailing list not found")
    if body.name is not None:
        ml.name = body.name
    if body.description is not None:
        ml.description = body.description
    if body.reply_preference is not None:
        ml.reply_preference = body.reply_preference
    if body.is_active is not None:
        ml.is_active = body.is_active
    await session.flush()
    await session.refresh(ml)
    count_result = await session.execute(
        select(func.count())
        .select_from(Subscriber)
        .where(
            Subscriber.list_id == ml.id,
            Subscriber.status == SubscriberStatus.ACTIVE,
        )
    )
    return {
        "id": ml.id,
        "domain_id": ml.domain_id,
        "address": ml.address,
        "name": ml.name,
        "description": ml.description,
        "reply_preference": ml.reply_preference,
        "is_active": ml.is_active,
        "subscriber_count": count_result.scalar_one(),
        "created_at": ml.created_at.isoformat(),
    }


@router.delete("/{list_id}", status_code=204)
async def delete_mailing_list(
    list_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    ml = await session.get(MailingList, list_id)
    if ml is None:
        raise HTTPException(status_code=404, detail="Mailing list not found")
    await session.delete(ml)
    await session.flush()


# --- Subscribers ---


@router.get("/{list_id}/subscribers", response_model=list[SubscriberResponse])
async def list_subscribers(
    list_id: uuid.UUID,
    status: str | None = Query(None, pattern=r"^(active|unsubscribed|bounced|complained)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[Subscriber]:
    stmt = select(Subscriber).where(Subscriber.list_id == list_id)
    if status:
        stmt = stmt.where(Subscriber.status == SubscriberStatus(status))
    offset = (page - 1) * page_size
    stmt = stmt.order_by(Subscriber.created_at.desc()).offset(offset).limit(page_size)
    result = await session.execute(stmt)
    return list(result.scalars().all())


@router.post("/{list_id}/subscribers", response_model=SubscriberResponse, status_code=201)
async def add_subscriber(
    list_id: uuid.UUID,
    body: SubscriberCreate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Subscriber:
    ml = await session.get(MailingList, list_id)
    if ml is None:
        raise HTTPException(status_code=404, detail="Mailing list not found")

    existing = await session.execute(
        select(Subscriber).where(
            Subscriber.list_id == list_id,
            Subscriber.address == body.address.lower(),
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Subscriber already exists")

    sub = Subscriber(
        list_id=list_id,
        address=body.address.lower(),
        name=body.name,
        variables=body.variables,
    )
    session.add(sub)
    await session.flush()
    await session.refresh(sub)
    return sub


@router.delete("/{list_id}/subscribers/{subscriber_id}", status_code=204)
async def remove_subscriber(
    list_id: uuid.UUID,
    subscriber_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    sub = await session.get(Subscriber, subscriber_id)
    if sub is None or sub.list_id != list_id:
        raise HTTPException(status_code=404, detail="Subscriber not found")
    await session.delete(sub)
    await session.flush()
