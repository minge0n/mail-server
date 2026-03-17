"""Suppression list management endpoints."""

import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_dashboard_access
from mail_common.models.domain import Domain
from mail_common.models.suppression import Suppression, SuppressionType

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/suppressions", tags=["suppressions"])


class SuppressionCreate(BaseModel):
    domain_id: uuid.UUID
    address: str = Field(..., min_length=3, max_length=255)
    type: str = Field("manual", pattern=r"^(bounce|complaint|unsubscribe|manual)$")
    reason: str | None = None


class SuppressionResponse(BaseModel):
    id: uuid.UUID
    domain_id: uuid.UUID
    address: str
    type: str
    reason: str | None
    error_code: str | None
    created_at: str
    model_config = {"from_attributes": True}


class PaginatedSuppressions(BaseModel):
    items: list[SuppressionResponse]
    total: int
    page: int
    page_size: int


@router.get("", response_model=PaginatedSuppressions)
async def list_suppressions(
    domain_id: uuid.UUID | None = None,
    type: str | None = Query(None, pattern=r"^(bounce|complaint|unsubscribe|manual)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> PaginatedSuppressions:
    stmt = select(Suppression)
    count_stmt = select(func.count()).select_from(Suppression)

    if domain_id:
        stmt = stmt.where(Suppression.domain_id == domain_id)
        count_stmt = count_stmt.where(Suppression.domain_id == domain_id)
    if type:
        stmt = stmt.where(Suppression.type == SuppressionType(type))
        count_stmt = count_stmt.where(Suppression.type == SuppressionType(type))

    total = (await session.execute(count_stmt)).scalar_one()
    offset = (page - 1) * page_size
    stmt = stmt.order_by(Suppression.created_at.desc()).offset(offset).limit(page_size)
    result = await session.execute(stmt)
    items = list(result.scalars().all())

    return PaginatedSuppressions(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=SuppressionResponse, status_code=201)
async def create_suppression(
    body: SuppressionCreate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Suppression:
    domain = await session.get(Domain, body.domain_id)
    if domain is None:
        raise HTTPException(status_code=400, detail="Domain not found")

    # Check if already suppressed
    existing = await session.execute(
        select(Suppression).where(
            Suppression.domain_id == body.domain_id,
            Suppression.address == body.address.lower(),
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Address already suppressed")

    suppression = Suppression(
        domain_id=body.domain_id,
        address=body.address.lower(),
        type=SuppressionType(body.type),
        reason=body.reason,
    )
    session.add(suppression)
    await session.flush()
    await session.refresh(suppression)
    logger.info("Suppression added: %s (%s)", body.address, body.type)
    return suppression


@router.delete("/{suppression_id}", status_code=204)
async def delete_suppression(
    suppression_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    suppression = await session.get(Suppression, suppression_id)
    if suppression is None:
        raise HTTPException(status_code=404, detail="Suppression not found")
    await session.delete(suppression)
    await session.flush()
    logger.info("Suppression removed: %s", suppression.address)


@router.delete("/address/{address}", status_code=204)
async def delete_suppression_by_address(
    address: str,
    domain_id: uuid.UUID = Query(...),
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    result = await session.execute(
        select(Suppression).where(
            Suppression.domain_id == domain_id,
            Suppression.address == address.lower(),
        )
    )
    suppression = result.scalar_one_or_none()
    if suppression is None:
        raise HTTPException(status_code=404, detail="Suppression not found")
    await session.delete(suppression)
    await session.flush()
