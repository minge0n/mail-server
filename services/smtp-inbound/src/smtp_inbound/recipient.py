"""Recipient resolution for inbound SMTP.

Resolves an email address to a local mailbox by checking (in order):
1. Direct mailbox address match
2. Email alias match (active aliases only)
3. Domain catch-all mailbox

Includes alias-chain loop detection (max depth 10, visited-address cycle check).
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mail_common.models.domain import Domain
from mail_common.models.mailbox import Mailbox
from mail_common.models.user import EmailAlias
from mail_common.redis import cache_get, cache_set

logger = logging.getLogger(__name__)

# Maximum alias chain depth before we declare a loop
MAX_ALIAS_DEPTH = 10

# Redis cache TTL for recipient lookups (seconds)
_CACHE_TTL = 300  # 5 minutes


@dataclass(frozen=True, slots=True)
class ResolvedRecipient:
    """The result of a successful recipient resolution.

    Attributes:
        address: The original recipient address from RCPT TO.
        mailbox_id: UUID of the resolved mailbox.
        mailbox_address: Canonical address of the resolved mailbox.
        domain: Domain portion of the original address.
    """

    address: str
    mailbox_id: uuid.UUID
    mailbox_address: str
    domain: str


async def resolve_recipient(
    address: str,
    db_session: AsyncSession,
    redis: aioredis.Redis,
) -> ResolvedRecipient | None:
    """Resolve an email address to a local mailbox.

    Resolution order:
    1. Exact mailbox address match (``mailboxes.address``)
    2. Alias chain resolution (``email_aliases.alias_address``, active only)
    3. Domain catch-all (``domains.catch_all_mailbox_id``)

    Args:
        address: The recipient email address to resolve.
        db_session: An active async SQLAlchemy session.
        redis: Redis connection for caching.

    Returns:
        A :class:`ResolvedRecipient` on success, or ``None`` if the address
        does not resolve to any managed mailbox.
    """
    if not address or "@" not in address:
        return None

    domain = address.rsplit("@", 1)[1].lower()
    normalised = address.lower()

    # --- Check cache first ---
    cache_key = f"rcpt:{normalised}"
    cached = await cache_get(redis, cache_key)
    if cached is not None:
        if cached == "__none__":
            return None
        return ResolvedRecipient(
            address=address,
            mailbox_id=uuid.UUID(cached["mailbox_id"]),
            mailbox_address=cached["mailbox_address"],
            domain=domain,
        )

    # --- 1. Direct mailbox match ---
    result = await _lookup_mailbox(normalised, db_session)
    if result is not None:
        resolved = ResolvedRecipient(
            address=address,
            mailbox_id=result.id,
            mailbox_address=result.address,
            domain=domain,
        )
        await _cache_resolved(redis, cache_key, resolved)
        return resolved

    # --- 2. Alias chain resolution ---
    result = await _resolve_alias_chain(normalised, db_session)
    if result is not None:
        resolved = ResolvedRecipient(
            address=address,
            mailbox_id=result.id,
            mailbox_address=result.address,
            domain=domain,
        )
        await _cache_resolved(redis, cache_key, resolved)
        return resolved

    # --- 3. Postmaster/abuse routing ---
    local_part = normalised.rsplit("@", 1)[0]
    result = await _lookup_operational_routing(local_part, domain, db_session)
    if result is not None:
        resolved = ResolvedRecipient(
            address=address,
            mailbox_id=result.id,
            mailbox_address=result.address,
            domain=domain,
        )
        await _cache_resolved(redis, cache_key, resolved)
        return resolved

    # --- 4. Domain catch-all ---
    result = await _lookup_catch_all(domain, db_session)
    if result is not None:
        resolved = ResolvedRecipient(
            address=address,
            mailbox_id=result.id,
            mailbox_address=result.address,
            domain=domain,
        )
        await _cache_resolved(redis, cache_key, resolved)
        return resolved

    # --- No match ---
    await cache_set(redis, cache_key, "__none__", ttl=_CACHE_TTL)
    return None


# ---------------------------------------------------------------------------
# Internal lookup helpers
# ---------------------------------------------------------------------------


async def _lookup_mailbox(address: str, db_session: AsyncSession) -> Mailbox | None:
    """Look up an active mailbox by exact address."""
    stmt = select(Mailbox).where(Mailbox.address == address, Mailbox.is_active.is_(True))
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()


async def _resolve_alias_chain(
    address: str,
    db_session: AsyncSession,
) -> Mailbox | None:
    """Follow an alias chain to its target mailbox.

    Enforces max depth (10) and visited-set cycle detection.
    """
    visited: set[str] = set()
    current = address

    for _depth in range(MAX_ALIAS_DEPTH):
        if current in visited:
            logger.warning(
                "Alias cycle detected at %s (visited: %s)",
                current,
                visited,
            )
            return None
        visited.add(current)

        stmt = select(EmailAlias).where(
            EmailAlias.alias_address == current,
            EmailAlias.is_active.is_(True),
        )
        result = await db_session.execute(stmt)
        alias = result.scalar_one_or_none()

        if alias is None:
            # Not an alias — no further chain
            return None

        # The alias points to a mailbox; fetch it
        mbox_stmt = select(Mailbox).where(
            Mailbox.id == alias.mailbox_id, Mailbox.is_active.is_(True)
        )
        mbox_result = await db_session.execute(mbox_stmt)
        mailbox = mbox_result.scalar_one_or_none()

        if mailbox is not None:
            return mailbox

        # The target mailbox is inactive or deleted.
        # Check if the mailbox address is itself an alias (chain continues).
        # Fetch the mailbox address to continue resolution.
        mbox_any_stmt = select(Mailbox.address).where(Mailbox.id == alias.mailbox_id)
        mbox_any_result = await db_session.execute(mbox_any_stmt)
        mbox_addr = mbox_any_result.scalar_one_or_none()

        if mbox_addr is None:
            return None

        current = mbox_addr

    logger.warning(
        "Alias chain depth exceeded for %s (max %d)",
        address,
        MAX_ALIAS_DEPTH,
    )
    return None


async def _lookup_catch_all(domain: str, db_session: AsyncSession) -> Mailbox | None:
    """Look up the catch-all mailbox for a domain.

    Only returns a result if the domain is active and has a configured
    catch-all mailbox that is itself active.
    """
    stmt = (
        select(Mailbox)
        .join(Domain, Domain.catch_all_mailbox_id == Mailbox.id)
        .where(
            Domain.name == domain,
            Domain.is_active.is_(True),
            Mailbox.is_active.is_(True),
        )
    )
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()


async def _lookup_operational_routing(
    local_part: str,
    domain: str,
    db_session: AsyncSession,
) -> Mailbox | None:
    """Look up postmaster/abuse routing for a domain.

    If the local part is ``postmaster`` and the domain has
    ``postmaster_mailbox_id`` configured, return that mailbox.
    Same for ``abuse`` and ``abuse_mailbox_id``.
    """
    if local_part not in ("postmaster", "abuse"):
        return None

    stmt = select(Domain).where(Domain.name == domain, Domain.is_active.is_(True))
    result = await db_session.execute(stmt)
    domain_obj = result.scalar_one_or_none()
    if domain_obj is None:
        return None

    target_id: uuid.UUID | None = None
    if local_part == "postmaster":
        target_id = domain_obj.postmaster_mailbox_id
    elif local_part == "abuse":
        target_id = domain_obj.abuse_mailbox_id

    if target_id is None:
        return None

    mb_result = await db_session.execute(
        select(Mailbox).where(Mailbox.id == target_id, Mailbox.is_active.is_(True))
    )
    return mb_result.scalar_one_or_none()


async def is_managed_domain(domain: str, db_session: AsyncSession) -> bool:
    """Check whether a domain is managed and active."""
    stmt = select(Domain.id).where(Domain.name == domain, Domain.is_active.is_(True))
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none() is not None


# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------


async def _cache_resolved(
    redis: aioredis.Redis,
    key: str,
    resolved: ResolvedRecipient,
) -> None:
    """Cache a successful resolution result."""
    await cache_set(
        redis,
        key,
        {
            "mailbox_id": str(resolved.mailbox_id),
            "mailbox_address": resolved.mailbox_address,
        },
        ttl=_CACHE_TTL,
    )
