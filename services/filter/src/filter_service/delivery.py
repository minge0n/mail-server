"""Mail delivery worker — stores messages in DB and notifies IMAP via Redis.

After the filter pipeline produces a verdict, this module handles:
- Storing the :class:`Message` record.
- Creating :class:`ImapFolderMessage` entries per recipient mailbox.
- Updating folder counters (uid_next, message_count) and mailbox used_bytes.
- Publishing new-mail notifications to Redis Pub/Sub for IMAP IDLE.

All operations within a single message delivery are wrapped in a DB
transaction for atomicity.
"""

import logging
import uuid
from typing import Any

import redis.asyncio as aioredis
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filter_service.pipeline import PipelineResult, Verdict
from mail_common.models.domain import Domain
from mail_common.models.mailbox import Mailbox
from mail_common.models.message import (
    ImapFolder,
    ImapFolderMessage,
    Message,
    MessageDirection,
    MessageStatus,
    SpamAction,
)
from mail_common.models.user import EmailAlias
from mail_common.redis import pubsub_publish

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Verdict → DB status/action mapping
# ---------------------------------------------------------------------------

_VERDICT_STATUS: dict[Verdict, MessageStatus] = {
    Verdict.ACCEPT: MessageStatus.DELIVERED,
    Verdict.QUARANTINE: MessageStatus.QUARANTINED,
    Verdict.REJECT: MessageStatus.REJECTED,
}

_VERDICT_SPAM_ACTION: dict[Verdict, SpamAction] = {
    Verdict.ACCEPT: SpamAction.ACCEPT,
    Verdict.QUARANTINE: SpamAction.QUARANTINE,
    Verdict.REJECT: SpamAction.REJECT,
}

_VERDICT_FOLDER: dict[Verdict, str] = {
    Verdict.ACCEPT: "INBOX",
    Verdict.QUARANTINE: "Junk",
    Verdict.REJECT: "INBOX",  # stored for audit, folder informational
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def deliver_message(
    *,
    pipeline_result: PipelineResult,
    sender: str,
    recipients: list[dict[str, str]],
    raw: bytes,
    size: int,
    session_factory: async_sessionmaker[AsyncSession],
    redis: aioredis.Redis,
    correlation_id: str = "",
) -> list[dict[str, Any]]:
    """Store a message and deliver it to each recipient's mailbox.

    Args:
        pipeline_result: The completed pipeline result with verdict and score.
        sender: Envelope sender address.
        recipients: List of per-recipient dicts (address, mailbox_id, folder).
        raw: Raw message bytes.
        size: Raw message size.
        session_factory: Async DB session factory.
        redis: Async Redis connection for Pub/Sub notifications.
        correlation_id: Request-scoped ID for structured logging.

    Returns:
        A list of delivery result dicts, one per recipient.
    """
    verdict = pipeline_result.verdict
    status = _VERDICT_STATUS[verdict]
    spam_action = _VERDICT_SPAM_ACTION[verdict]
    delivery_folder = _VERDICT_FOLDER[verdict]
    delivery_results: list[dict[str, Any]] = []

    async with session_factory() as session, session.begin():
        # --- 1. Store the Message record ---
        message = Message(
            id=uuid.uuid4(),
            sender=sender,
            recipients=recipients,
            subject=None,  # extracted later if needed
            raw=raw,
            size=size,
            direction=MessageDirection.INBOUND,
            status=status,
            spam_score=pipeline_result.total_score,
            spam_action=spam_action,
        )
        session.add(message)

        # --- 2. Deliver to each recipient ---
        if verdict == Verdict.REJECT:
            # Rejected mail: store the Message for audit but do NOT
            # deliver to any mailbox folder.
            logger.info(
                "Message rejected (score=%.2f) — stored for audit only",
                pipeline_result.total_score,
                extra={"correlation_id": correlation_id},
            )
            for rcpt in recipients:
                delivery_results.append(
                    {
                        "mailbox_id": rcpt.get("mailbox_id", ""),
                        "folder": delivery_folder,
                        "success": True,
                        "status": "rejected",
                    }
                )
        else:
            for rcpt in recipients:
                result = await _deliver_to_mailbox(
                    session=session,
                    message=message,
                    recipient=rcpt,
                    folder_name=delivery_folder,
                    correlation_id=correlation_id,
                )
                delivery_results.append(result)

    # --- 3. Redis Pub/Sub notifications (outside the DB transaction) ---
    if verdict != Verdict.REJECT:
        for result in delivery_results:
            if result.get("success"):
                mailbox_id = result.get("mailbox_id", "")
                if mailbox_id:
                    try:
                        await pubsub_publish(
                            redis,
                            f"mailbox:{mailbox_id}:new",
                            {
                                "message_id": str(message.id),
                                "folder": delivery_folder,
                            },
                        )
                    except Exception:
                        logger.warning(
                            "Failed to publish new-mail notification for mailbox %s",
                            mailbox_id,
                            extra={"correlation_id": correlation_id},
                            exc_info=True,
                        )

    return delivery_results


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _deliver_to_mailbox(
    *,
    session: AsyncSession,
    message: Message,
    recipient: dict[str, str],
    folder_name: str,
    correlation_id: str,
) -> dict[str, Any]:
    """Deliver a single message to one recipient mailbox.

    Steps:
    1. Resolve mailbox_id (from recipient dict, or by address lookup).
    2. Check quota.
    3. Find or create the target IMAP folder.
    4. Assign a UID and create ImapFolderMessage.
    5. Update folder and mailbox counters.
    """
    address = recipient.get("address", "")
    mailbox_id_str = recipient.get("mailbox_id", "")

    # --- Resolve mailbox ---
    mailbox = await _resolve_mailbox(session, mailbox_id_str, address)
    if mailbox is None:
        logger.warning(
            "Recipient mailbox not found for %s — skipping delivery",
            address,
            extra={"correlation_id": correlation_id},
        )
        return {
            "mailbox_id": mailbox_id_str,
            "folder": folder_name,
            "success": False,
            "error": f"Mailbox not found: {address}",
        }

    if not mailbox.is_active:
        logger.warning(
            "Mailbox %s is inactive — skipping delivery",
            mailbox.address,
            extra={"correlation_id": correlation_id},
        )
        return {
            "mailbox_id": str(mailbox.id),
            "folder": folder_name,
            "success": False,
            "error": f"Mailbox inactive: {mailbox.address}",
        }

    # --- Quota check ---
    if mailbox.quota_bytes > 0 and mailbox.used_bytes + message.size > mailbox.quota_bytes:
        logger.warning(
            "Mailbox %s over quota (%d + %d > %d) — rejecting delivery",
            mailbox.address,
            mailbox.used_bytes,
            message.size,
            mailbox.quota_bytes,
            extra={"correlation_id": correlation_id},
        )
        return {
            "mailbox_id": str(mailbox.id),
            "folder": folder_name,
            "success": False,
            "error": f"Over quota: {mailbox.address}",
        }

    # --- Find or create target folder ---
    folder = await _get_or_create_folder(session, mailbox.id, folder_name)

    # --- Assign UID and create ImapFolderMessage ---
    uid = folder.uid_next
    folder_msg = ImapFolderMessage(
        id=uuid.uuid4(),
        folder_id=folder.id,
        message_id=message.id,
        uid=uid,
        flags=["\\Recent"],
    )
    session.add(folder_msg)

    # --- Update folder counters ---
    folder.uid_next = uid + 1
    folder.message_count += 1
    folder.recent_count += 1

    # --- Update mailbox used_bytes ---
    await session.execute(
        update(Mailbox)
        .where(Mailbox.id == mailbox.id)
        .values(used_bytes=Mailbox.used_bytes + message.size)
    )

    logger.info(
        "Delivered to %s folder=%s uid=%d",
        mailbox.address,
        folder_name,
        uid,
        extra={"correlation_id": correlation_id},
    )

    return {
        "mailbox_id": str(mailbox.id),
        "folder": folder_name,
        "success": True,
        "uid": uid,
    }


async def _resolve_mailbox(
    session: AsyncSession,
    mailbox_id_str: str,
    address: str,
) -> Mailbox | None:
    """Resolve a mailbox by ID (preferred) or address lookup.

    Resolution order:
    1. Direct mailbox_id lookup.
    2. mailboxes.address exact match.
    3. email_aliases.alias_address exact match → alias.mailbox_id.
    4. Postmaster/abuse routing (Domain.postmaster_mailbox_id / abuse_mailbox_id).
    5. Domain catch-all (deferred — returns None if not found).
    """
    # 1. By mailbox_id
    if mailbox_id_str:
        try:
            mid = uuid.UUID(mailbox_id_str)
        except ValueError:
            pass
        else:
            result = await session.execute(select(Mailbox).where(Mailbox.id == mid))
            mailbox = result.scalar_one_or_none()
            if mailbox is not None:
                return mailbox

    # 2. By address
    if address:
        result = await session.execute(select(Mailbox).where(Mailbox.address == address.lower()))
        mailbox = result.scalar_one_or_none()
        if mailbox is not None:
            return mailbox

        # 3. By alias
        result = await session.execute(
            select(EmailAlias).where(
                EmailAlias.alias_address == address.lower(),
                EmailAlias.is_active == True,  # noqa: E712
            )
        )
        alias = result.scalar_one_or_none()
        if alias is not None:
            result = await session.execute(select(Mailbox).where(Mailbox.id == alias.mailbox_id))
            return result.scalar_one_or_none()

        # 4. Postmaster/abuse routing
        if "@" in address:
            local_part, domain_name = address.lower().rsplit("@", 1)
            if local_part in ("postmaster", "abuse"):
                domain_result = await session.execute(
                    select(Domain).where(
                        Domain.name == domain_name,
                        Domain.is_active.is_(True),
                    )
                )
                domain_obj = domain_result.scalar_one_or_none()
                if domain_obj is not None:
                    target_id: uuid.UUID | None = None
                    if local_part == "postmaster":
                        target_id = domain_obj.postmaster_mailbox_id
                    elif local_part == "abuse":
                        target_id = domain_obj.abuse_mailbox_id
                    if target_id is not None:
                        mb_result = await session.execute(
                            select(Mailbox).where(
                                Mailbox.id == target_id,
                                Mailbox.is_active.is_(True),
                            )
                        )
                        mb = mb_result.scalar_one_or_none()
                        if mb is not None:
                            return mb

    return None


async def _get_or_create_folder(
    session: AsyncSession,
    mailbox_id: uuid.UUID,
    folder_name: str,
) -> ImapFolder:
    """Return the named IMAP folder for a mailbox, creating it if absent."""
    result = await session.execute(
        select(ImapFolder).where(
            ImapFolder.mailbox_id == mailbox_id,
            ImapFolder.name == folder_name,
        )
    )
    folder = result.scalar_one_or_none()

    if folder is not None:
        return folder

    # Auto-create missing folder (e.g. INBOX or Junk)
    import random

    folder = ImapFolder(
        id=uuid.uuid4(),
        mailbox_id=mailbox_id,
        name=folder_name,
        uid_validity=random.randint(1, 2**31 - 1),
        uid_next=1,
        message_count=0,
        recent_count=0,
    )
    session.add(folder)
    await session.flush()  # Ensure ID is populated
    logger.info("Auto-created folder %s for mailbox %s", folder_name, mailbox_id)
    return folder
