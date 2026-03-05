"""Domain management endpoints — CRUD + DNS verification.

Domains are managed entities that define which email addresses the server handles.
DNS verification uses dnspython to check MX, SPF, DKIM, and DMARC records.
"""

import logging
import uuid
from typing import Any

import dns.resolver
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_dashboard_access
from mail_common.models import Domain, Mailbox
from mail_common.schemas.domain import DnsVerificationResult, DomainCreate, DomainResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/domains", tags=["domains"])

# Default DKIM selector — configurable via dashboard in production.
DEFAULT_DKIM_SELECTOR = "default"


# ---------------------------------------------------------------------------
# Request / response models local to this module
# ---------------------------------------------------------------------------


class CatchAllRequest(BaseModel):
    """Body for setting a catch-all mailbox."""

    mailbox_id: uuid.UUID


# ---------------------------------------------------------------------------
# DNS verification helpers
# ---------------------------------------------------------------------------


def _check_mx(domain: str) -> bool:
    """Check if the domain has MX records."""
    try:
        answers = dns.resolver.resolve(domain, "MX")
        return len(answers) > 0
    except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.resolver.NoNameservers, Exception):
        return False


def _check_spf(domain: str) -> bool:
    """Check if the domain has an SPF record (v=spf1 in TXT)."""
    try:
        answers = dns.resolver.resolve(domain, "TXT")
        for rdata in answers:
            txt = rdata.to_text().strip('"')
            if txt.startswith("v=spf1"):
                return True
    except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.resolver.NoNameservers, Exception):
        pass
    return False


def _check_dkim(domain: str, selector: str = DEFAULT_DKIM_SELECTOR) -> bool:
    """Check if the domain has a DKIM record at <selector>._domainkey.<domain>."""
    dkim_domain = f"{selector}._domainkey.{domain}"
    try:
        answers = dns.resolver.resolve(dkim_domain, "TXT")
        for rdata in answers:
            txt = rdata.to_text().strip('"')
            if "v=DKIM1" in txt or "p=" in txt:
                return True
    except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.resolver.NoNameservers, Exception):
        pass
    return False


def _check_dmarc(domain: str) -> bool:
    """Check if the domain has a DMARC record at _dmarc.<domain>."""
    dmarc_domain = f"_dmarc.{domain}"
    try:
        answers = dns.resolver.resolve(dmarc_domain, "TXT")
        for rdata in answers:
            txt = rdata.to_text().strip('"')
            if txt.startswith("v=DMARC1"):
                return True
    except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.resolver.NoNameservers, Exception):
        pass
    return False


def verify_domain_dns(
    domain: str, dkim_selector: str = DEFAULT_DKIM_SELECTOR
) -> DnsVerificationResult:
    """Run all DNS checks for a domain and return the results."""
    return DnsVerificationResult(
        domain=domain,
        mx_verified=_check_mx(domain),
        spf_verified=_check_spf(domain),
        dkim_verified=_check_dkim(domain, selector=dkim_selector),
        dmarc_verified=_check_dmarc(domain),
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("", response_model=DomainResponse, status_code=201)
async def register_domain(
    body: DomainCreate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Domain:
    """Register a new managed domain.

    Returns 409 if the domain already exists.
    """
    name = body.name.strip().lower()

    existing = await session.execute(select(Domain).where(Domain.name == name))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="Domain already registered")

    domain = Domain(name=name)
    session.add(domain)
    await session.flush()
    await session.refresh(domain)

    logger.info("Domain registered: %s", name)
    return domain


@router.get("", response_model=list[DomainResponse])
async def list_domains(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[Domain]:
    """List all domains (paginated)."""
    offset = (page - 1) * per_page
    result = await session.execute(
        select(Domain).order_by(Domain.name).offset(offset).limit(per_page)
    )
    return list(result.scalars().all())


@router.get("/{domain_id}", response_model=DomainResponse)
async def get_domain(
    domain_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Domain:
    """Get domain details by ID."""
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")
    return domain


@router.post("/{domain_id}/verify", response_model=DnsVerificationResult)
async def verify_dns(
    domain_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> DnsVerificationResult:
    """Run DNS verification (MX, SPF, DKIM, DMARC) for a domain.

    Updates the domain's verification flags in the database and returns
    the check results.
    """
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")

    result = verify_domain_dns(domain.name)

    # Persist verification status
    domain.mx_verified = result.mx_verified
    domain.spf_verified = result.spf_verified
    domain.dkim_verified = result.dkim_verified
    domain.dmarc_verified = result.dmarc_verified
    await session.flush()

    logger.info(
        "DNS verification for %s: MX=%s SPF=%s DKIM=%s DMARC=%s",
        domain.name,
        result.mx_verified,
        result.spf_verified,
        result.dkim_verified,
        result.dmarc_verified,
    )
    return result


@router.put("/{domain_id}/catch-all", response_model=DomainResponse)
async def set_catch_all(
    domain_id: uuid.UUID,
    body: CatchAllRequest,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Domain:
    """Set the catch-all mailbox for a domain.

    The mailbox must belong to this domain and be active.
    """
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")

    mailbox = await session.get(Mailbox, body.mailbox_id)
    if mailbox is None or not mailbox.is_active:
        raise HTTPException(status_code=404, detail="Mailbox not found or inactive")

    if mailbox.domain_id != domain_id:
        raise HTTPException(
            status_code=400,
            detail="Catch-all mailbox must belong to this domain",
        )

    domain.catch_all_mailbox_id = body.mailbox_id
    await session.flush()
    await session.refresh(domain)

    logger.info("Catch-all set for %s -> %s", domain.name, mailbox.address)
    return domain


@router.delete("/{domain_id}/catch-all", response_model=DomainResponse)
async def remove_catch_all(
    domain_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Domain:
    """Remove the catch-all mailbox from a domain."""
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")

    domain.catch_all_mailbox_id = None
    await session.flush()
    await session.refresh(domain)

    logger.info("Catch-all removed for %s", domain.name)
    return domain


@router.delete("/{domain_id}", status_code=204)
async def delete_domain(
    domain_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    """Delete a domain (soft delete: is_active=False).

    Fails with 400 if the domain still has active mailboxes.
    """
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")

    # Prevent deletion if active mailboxes exist
    result = await session.execute(
        select(Mailbox)
        .where(
            Mailbox.domain_id == domain_id,
            Mailbox.is_active.is_(True),
        )
        .limit(1)
    )
    if result.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=400,
            detail="Cannot delete domain with active mailboxes. Deactivate them first.",
        )

    domain.is_active = False
    await session.flush()

    logger.info("Domain deactivated: %s", domain.name)
