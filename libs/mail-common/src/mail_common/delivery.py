"""Delivery safety utilities — recipient resolution and quota enforcement.

Provides:
- resolve_recipient(): Resolve an email address to a target mailbox
  through aliases and catch-all, with loop detection.
- check_quota(): Atomic quota enforcement before message delivery.
"""

import logging
import uuid
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from mail_common.models import Domain, EmailAlias, Mailbox

logger = logging.getLogger(__name__)

# Maximum alias chain depth before declaring a loop.
DEFAULT_MAX_CHAIN_DEPTH = 10


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class ResolvedRecipient:
    """Result of resolving a recipient address to a mailbox."""

    mailbox_id: uuid.UUID
    address: str
    folder: str = "INBOX"


# ---------------------------------------------------------------------------
# Recipient resolution
# ---------------------------------------------------------------------------


async def resolve_recipient(
    address: str,
    session: AsyncSession,
    depth: int = 0,
    visited: set[str] | None = None,
    max_depth: int = DEFAULT_MAX_CHAIN_DEPTH,
) -> ResolvedRecipient | None:
    """Resolve an email address to a target mailbox.

    Resolution order:
    1. Exact match against mailboxes.address (active mailbox).
    2. Active alias match -> get mailbox_id, recurse with depth+1.
    3. Domain catch-all.

    Loop/depth protection:
    - ``visited`` set tracks addresses already seen in this chain.
    - ``max_depth`` (default 10) caps recursion.
    - On loop detection: log WARNING with full chain and return None.

    Args:
        address: Email address to resolve.
        session: Async database session.
        depth: Current recursion depth (0-indexed).
        visited: Set of addresses already seen in this chain.
        max_depth: Maximum allowed chain depth.

    Returns:
        ResolvedRecipient if resolution succeeds, None otherwise.
    """
    if visited is None:
        visited = set()

    addr = address.strip().lower()

    # Depth check
    if depth >= max_depth:
        logger.warning(
            "Alias chain depth exceeded (%d): chain=%s",
            max_depth,
            " -> ".join(sorted(visited)) + f" -> {addr}",
        )
        return None

    # Cycle detection
    if addr in visited:
        logger.warning(
            "Alias loop detected: chain=%s -> %s",
            " -> ".join(sorted(visited)),
            addr,
        )
        return None

    visited.add(addr)

    # 1. Direct mailbox match
    result = await session.execute(
        select(Mailbox).where(Mailbox.address == addr, Mailbox.is_active.is_(True))
    )
    mailbox = result.scalar_one_or_none()
    if mailbox is not None:
        return ResolvedRecipient(
            mailbox_id=mailbox.id,
            address=mailbox.address,
        )

    # 2. Alias match (active only)
    result = await session.execute(
        select(EmailAlias).where(
            EmailAlias.alias_address == addr,
            EmailAlias.is_active.is_(True),
        )
    )
    alias = result.scalar_one_or_none()
    if alias is not None:
        # Resolve the alias target mailbox
        target_mailbox = await session.get(Mailbox, alias.mailbox_id)
        if target_mailbox is not None and target_mailbox.is_active:
            return ResolvedRecipient(
                mailbox_id=target_mailbox.id,
                address=target_mailbox.address,
            )
        # If the alias points to a mailbox address that itself is an alias
        # (chained aliases), recurse. But since aliases point to mailbox_id
        # directly, we just return the mailbox if found.
        # For chains where an alias target address is another alias, we would
        # need address-based recursion. Let's check if the mailbox address
        # differs and could need further resolution:
        if target_mailbox is not None:
            return await resolve_recipient(
                target_mailbox.address,
                session,
                depth=depth + 1,
                visited=visited,
                max_depth=max_depth,
            )
        return None

    # 3. Domain catch-all
    domain_name = _extract_domain(addr)
    if domain_name:
        result = await session.execute(
            select(Domain).where(
                Domain.name == domain_name,
                Domain.is_active.is_(True),
            )
        )
        domain = result.scalar_one_or_none()
        if domain is not None and domain.catch_all_mailbox_id is not None:
            catch_all = await session.get(Mailbox, domain.catch_all_mailbox_id)
            if catch_all is not None and catch_all.is_active:
                return ResolvedRecipient(
                    mailbox_id=catch_all.id,
                    address=catch_all.address,
                )

    logger.debug("Recipient not found: %s", addr)
    return None


# ---------------------------------------------------------------------------
# Quota enforcement
# ---------------------------------------------------------------------------


async def check_quota(
    mailbox_id: uuid.UUID,
    message_size: int,
    session: AsyncSession,
) -> bool:
    """Check and atomically reserve quota for a message delivery.

    Uses a single atomic SQL UPDATE to prevent race conditions:
      UPDATE mailboxes
      SET used_bytes = used_bytes + :size
      WHERE id = :id
        AND (quota_bytes = 0 OR used_bytes + :size <= quota_bytes)

    Args:
        mailbox_id: Target mailbox UUID.
        message_size: Size of the message in bytes.
        session: Async database session.

    Returns:
        True if quota was successfully reserved (row updated),
        False if the mailbox would exceed its quota.
    """
    if message_size <= 0:
        return True

    result = await session.execute(
        text(
            """
            UPDATE mailboxes
            SET used_bytes = used_bytes + :size
            WHERE id = :id
              AND (quota_bytes = 0 OR used_bytes + :size <= quota_bytes)
            """
        ),
        {"id": str(mailbox_id), "size": message_size},
    )

    rows_affected = result.rowcount  # type: ignore[union-attr]
    if rows_affected == 1:
        logger.debug("Quota reserved: mailbox=%s, size=%d", mailbox_id, message_size)
        return True

    logger.info("Quota exceeded: mailbox=%s, message_size=%d", mailbox_id, message_size)
    return False


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _extract_domain(address: str) -> str:
    """Extract the domain part from an email address."""
    parts = address.rsplit("@", 1)
    if len(parts) == 2:
        return parts[1].lower()
    return ""
