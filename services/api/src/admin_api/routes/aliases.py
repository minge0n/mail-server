"""Alias management endpoints — CRUD for email aliases on mailboxes.

Aliases point to Mailboxes (not Users).  Resolution: alias_address -> mailbox.
"""

import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_dashboard_access
from mail_common.models import Domain, EmailAlias, Mailbox
from mail_common.schemas.user import AliasResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["aliases"])

# Addresses that must not be used as aliases (RFC 2142 / abuse prevention).
RESERVED_LOCAL_PARTS = frozenset(
    {
        "postmaster",
        "abuse",
        "mailer-daemon",
        "noreply",
        "no-reply",
        "hostmaster",
        "webmaster",
    }
)


# ---------------------------------------------------------------------------
# Pydantic models local to this route (keeps schemas lean)
# ---------------------------------------------------------------------------


class AliasCreate(BaseModel):
    """Body for creating a new alias."""

    alias_address: str = Field(..., min_length=3, max_length=255)


class AliasResolveResponse(BaseModel):
    """Response for alias resolution."""

    alias_address: str
    mailbox_id: uuid.UUID
    mailbox_address: str

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _extract_domain(address: str) -> str:
    """Return the domain part of an email address."""
    parts = address.rsplit("@", 1)
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError(f"Invalid email address: {address}")
    return parts[1]


def _extract_local(address: str) -> str:
    """Return the local part of an email address."""
    return address.rsplit("@", 1)[0].lower()


# ---------------------------------------------------------------------------
# Routes — nested under /mailboxes/{mailbox_id}/aliases
# ---------------------------------------------------------------------------

mailbox_aliases_router = APIRouter(
    prefix="/mailboxes/{mailbox_id}/aliases",
    tags=["aliases"],
)


@mailbox_aliases_router.post("", response_model=AliasResponse, status_code=201)
async def create_alias(
    mailbox_id: uuid.UUID,
    body: AliasCreate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> EmailAlias:
    """Create a new alias for a mailbox.

    Validations:
    - Mailbox must exist and be active.
    - Domain of the alias must be a managed domain.
    - Alias address must not be a reserved address.
    - Alias address must not already exist.
    - Alias count must not exceed mailbox.max_aliases (0 = unlimited).
    """
    # 1. Look up the mailbox
    mailbox = await session.get(Mailbox, mailbox_id)
    if mailbox is None or not mailbox.is_active:
        raise HTTPException(status_code=404, detail="Mailbox not found or inactive")

    address = body.alias_address.strip().lower()

    # 2. Validate email format
    try:
        alias_domain = _extract_domain(address)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid alias address format") from None

    # 3. Domain must be managed
    result = await session.execute(
        select(Domain).where(Domain.name == alias_domain, Domain.is_active.is_(True))
    )
    if result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=400,
            detail=f"Domain '{alias_domain}' is not a managed domain",
        )

    # 4. Reserved address check
    local_part = _extract_local(address)
    if local_part in RESERVED_LOCAL_PARTS:
        raise HTTPException(
            status_code=400,
            detail=f"'{local_part}' is a reserved address and cannot be used as an alias",
        )

    # 5. Duplicate check
    dup = await session.execute(select(EmailAlias).where(EmailAlias.alias_address == address))
    if dup.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="Alias address already exists")

    # 6. Count limit (max_aliases: 0 = unlimited)
    if mailbox.max_aliases > 0:
        count_result = await session.execute(
            select(func.count())
            .select_from(EmailAlias)
            .where(
                EmailAlias.mailbox_id == mailbox_id,
                EmailAlias.is_active.is_(True),
            )
        )
        current_count = count_result.scalar_one()
        if current_count >= mailbox.max_aliases:
            raise HTTPException(
                status_code=400,
                detail=f"Alias limit reached ({mailbox.max_aliases})",
            )

    alias = EmailAlias(mailbox_id=mailbox_id, alias_address=address)
    session.add(alias)
    await session.flush()
    await session.refresh(alias)

    logger.info("Alias created: %s -> mailbox %s", address, mailbox_id)
    return alias


@mailbox_aliases_router.get("", response_model=list[AliasResponse])
async def list_aliases(
    mailbox_id: uuid.UUID,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[EmailAlias]:
    """List aliases for a mailbox (paginated)."""
    mailbox = await session.get(Mailbox, mailbox_id)
    if mailbox is None:
        raise HTTPException(status_code=404, detail="Mailbox not found")

    offset = (page - 1) * per_page
    result = await session.execute(
        select(EmailAlias)
        .where(EmailAlias.mailbox_id == mailbox_id)
        .order_by(EmailAlias.alias_address)
        .offset(offset)
        .limit(per_page)
    )
    return list(result.scalars().all())


@mailbox_aliases_router.delete("/{alias_id}", status_code=204)
async def deactivate_alias(
    mailbox_id: uuid.UUID,
    alias_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    """Deactivate an alias (soft delete: is_active=False)."""
    result = await session.execute(
        select(EmailAlias).where(
            EmailAlias.id == alias_id,
            EmailAlias.mailbox_id == mailbox_id,
        )
    )
    alias = result.scalar_one_or_none()
    if alias is None:
        raise HTTPException(status_code=404, detail="Alias not found")

    alias.is_active = False
    await session.flush()

    logger.info("Alias deactivated: %s (id=%s)", alias.alias_address, alias_id)


# ---------------------------------------------------------------------------
# Top-level alias resolution — GET /aliases/resolve?address=xxx
# ---------------------------------------------------------------------------


@router.get("/aliases/resolve", response_model=AliasResolveResponse)
async def resolve_alias(
    address: str = Query(..., min_length=3),
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    """Resolve an address to its target mailbox.

    Checks:
    1. Direct mailbox match (address is a mailbox).
    2. Active alias match.
    3. Domain catch-all.
    Returns 404 if no resolution found.
    """
    addr = address.strip().lower()

    # 1. Direct mailbox
    result = await session.execute(
        select(Mailbox).where(Mailbox.address == addr, Mailbox.is_active.is_(True))
    )
    mailbox = result.scalar_one_or_none()
    if mailbox is not None:
        return {
            "alias_address": addr,
            "mailbox_id": mailbox.id,
            "mailbox_address": mailbox.address,
        }

    # 2. Active alias
    result = await session.execute(
        select(EmailAlias).where(
            EmailAlias.alias_address == addr,
            EmailAlias.is_active.is_(True),
        )
    )
    alias = result.scalar_one_or_none()
    if alias is not None:
        mailbox = await session.get(Mailbox, alias.mailbox_id)
        if mailbox is not None:
            return {
                "alias_address": addr,
                "mailbox_id": mailbox.id,
                "mailbox_address": mailbox.address,
            }

    # 3. Domain catch-all
    try:
        domain_name = _extract_domain(addr)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid address format") from None

    result = await session.execute(
        select(Domain).where(Domain.name == domain_name, Domain.is_active.is_(True))
    )
    domain = result.scalar_one_or_none()
    if domain is not None and domain.catch_all_mailbox_id is not None:
        mailbox = await session.get(Mailbox, domain.catch_all_mailbox_id)
        if mailbox is not None:
            return {
                "alias_address": addr,
                "mailbox_id": mailbox.id,
                "mailbox_address": mailbox.address,
            }

    raise HTTPException(status_code=404, detail="Address could not be resolved")
