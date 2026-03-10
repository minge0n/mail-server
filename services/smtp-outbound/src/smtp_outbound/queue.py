"""Outbound queue worker: polls the ``outbound_messages`` table and delivers mail.

Status flow: PENDING → SENDING → SENT / FAILED / DEFERRED
Retry schedule (exponential backoff per RFC 5321 §4.5.4.1):
  1st: 30min, 2nd: 1h, 3rd: 4h, 4th: 12h, 5th: 24h, 6th: 48h, 7th: 48h
  Max 7 retries (~5.5 days total)

Error classification:
  - 4xx → DEFERRED (temporary, retry later)
  - 5xx → FAILED (permanent, no retry)
  - Connection error → DEFERRED
  - NXDOMAIN → FAILED

On SENT: save to ``messages`` table (direction=outbound, status=sent),
         add to sender's Sent folder.
On final FAILED: generate DSN bounce (see bounce.py).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import redis.asyncio as aioredis
from aiokafka import AIOKafkaProducer
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mail_common.models.mailbox import Mailbox
from mail_common.models.message import (
    ImapFolder,
    ImapFolderMessage,
    Message,
    MessageDirection,
    MessageStatus,
)
from mail_common.models.queue import OutboundMessage, OutboundStatus
from mail_common.redis import pubsub_publish
from smtp_outbound.bounce import BounceGenerator
from smtp_outbound.direct import DirectDelivery
from smtp_outbound.dkim_signer import DkimSigner
from smtp_outbound.relay import RelayDelivery

if TYPE_CHECKING:
    from smtp_outbound.main import SmtpOutboundConfig

logger = logging.getLogger(__name__)

# Retry intervals in seconds (RFC 5321 §4.5.4.1: ≥30 min first, ≥4–5 days total)
RETRY_INTERVALS: list[int] = [
    1800,  # 30 minutes
    3600,  # 1 hour
    14400,  # 4 hours
    43200,  # 12 hours
    86400,  # 24 hours
    172800,  # 48 hours
    172800,  # 48 hours
]

MAX_RETRIES = len(RETRY_INTERVALS)  # 7


class QueueWorker:
    """Outbound mail queue worker.

    Polls the ``outbound_messages`` DB table at a configurable interval,
    picks up PENDING and DEFERRED (due) entries, and delivers them
    via relay or direct MX.
    """

    def __init__(
        self,
        config: SmtpOutboundConfig,
        session_factory: async_sessionmaker[AsyncSession],
        kafka_producer: AIOKafkaProducer,
        redis: aioredis.Redis,
    ) -> None:
        self._config = config
        self._session_factory = session_factory
        self._kafka_producer = kafka_producer
        self._redis = redis

        # Delivery engines
        self._relay = RelayDelivery(config) if config.relay_host else None
        self._direct = DirectDelivery(config, redis=redis)
        self._dkim_signer = DkimSigner(config)
        self._bounce_generator = BounceGenerator(config)

        # Concurrency control
        self._semaphore = asyncio.Semaphore(config.queue_max_concurrent)

    async def run(self, shutdown_event: asyncio.Event) -> None:
        """Main loop: poll for deliverable messages until shutdown.

        Args:
            shutdown_event: Set when the service is shutting down.
        """
        logger.info(
            "Queue worker started (poll_interval=%ds, max_concurrent=%d)",
            self._config.queue_poll_interval,
            self._config.queue_max_concurrent,
        )

        while not shutdown_event.is_set():
            try:
                await self._process_batch()
            except Exception:
                logger.exception("Queue worker batch processing error")

            # Wait for poll interval or shutdown
            try:
                await asyncio.wait_for(
                    shutdown_event.wait(),
                    timeout=self._config.queue_poll_interval,
                )
                break  # shutdown_event was set
            except TimeoutError:
                pass  # normal — poll interval elapsed

        logger.info("Queue worker stopped")

    async def _process_batch(self) -> None:
        """Pick up deliverable messages and spawn delivery tasks."""
        now = datetime.now(UTC)

        async with self._session_factory() as db_session:
            # Fetch messages ready for delivery:
            # - PENDING (new)
            # - DEFERRED with next_retry_at <= now
            stmt = (
                select(OutboundMessage)
                .where(
                    (OutboundMessage.status == OutboundStatus.PENDING)
                    | (
                        (OutboundMessage.status == OutboundStatus.DEFERRED)
                        & (OutboundMessage.next_retry_at <= now)
                    )
                )
                .limit(self._config.queue_max_concurrent * 2)
            )
            result = await db_session.execute(stmt)
            entries = list(result.scalars().all())

        if not entries:
            return

        logger.info("Queue worker picked up %d messages for delivery", len(entries))

        # Spawn delivery tasks with concurrency limit
        tasks = [asyncio.create_task(self._deliver_one(entry)) for entry in entries]
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _deliver_one(self, entry: OutboundMessage) -> None:
        """Deliver a single outbound message with concurrency control."""
        async with self._semaphore:
            session_id = str(entry.id)[:16]
            extra = {"session_id": session_id, "correlation_id": str(entry.id)}

            # Mark as SENDING
            async with self._session_factory() as db_session:
                await db_session.execute(
                    update(OutboundMessage)
                    .where(OutboundMessage.id == entry.id)
                    .values(status=OutboundStatus.SENDING)
                )
                await db_session.commit()

            try:
                # Load the raw message from the Message table
                async with self._session_factory() as db_session:
                    msg_stmt = select(Message).where(Message.id == entry.message_id)
                    msg_result = await db_session.execute(msg_stmt)
                    message = msg_result.scalar_one_or_none()

                if message is None:
                    logger.error(
                        "Message %s not found for outbound entry %s",
                        entry.message_id,
                        entry.id,
                        extra=extra,
                    )
                    await self._mark_failed(entry, "Original message not found in database")
                    return

                raw_message = message.raw

                # Apply DKIM signing
                raw_message = await self._dkim_signer.sign(
                    raw_message, entry.sender, session_id=session_id
                )

                # Deliver via relay or direct
                if self._relay is not None:
                    result = await self._relay.deliver(
                        sender=entry.sender,
                        recipient=entry.recipient,
                        raw_message=raw_message,
                        session_id=session_id,
                    )
                    success = result.success
                    response_code = result.response_code
                    error_msg = result.error or ""
                else:
                    result_direct = await self._direct.deliver(
                        sender=entry.sender,
                        recipient=entry.recipient,
                        raw_message=raw_message,
                        session_id=session_id,
                    )
                    success = result_direct.success
                    response_code = result_direct.response_code
                    error_msg = result_direct.error or ""

                if success:
                    await self._mark_sent(entry, message)
                else:
                    await self._handle_failure(entry, message, response_code, error_msg)

            except Exception as exc:
                logger.exception(
                    "Delivery failed for outbound entry %s: %s",
                    entry.id,
                    exc,
                    extra=extra,
                )
                await self._handle_failure(entry, None, 0, f"Internal error: {exc}")

    # ------------------------------------------------------------------
    # Status transitions
    # ------------------------------------------------------------------

    async def _mark_sent(self, entry: OutboundMessage, message: Message) -> None:
        """Mark the outbound entry as SENT and update the message.

        Also stores the message in the sender's Sent folder.
        """
        async with self._session_factory() as db_session:
            # Update outbound entry
            await db_session.execute(
                update(OutboundMessage)
                .where(OutboundMessage.id == entry.id)
                .values(status=OutboundStatus.SENT)
            )

            # Update message status
            await db_session.execute(
                update(Message)
                .where(Message.id == entry.message_id)
                .values(status=MessageStatus.DELIVERED)
            )

            # Add to sender's Sent folder
            await self._add_to_sent_folder(db_session, entry.sender, entry.message_id)

            await db_session.commit()

        logger.info(
            "Message delivered: outbound_id=%s sender=%s recipient=%s",
            entry.id,
            entry.sender,
            entry.recipient,
        )

    async def _handle_failure(
        self,
        entry: OutboundMessage,
        message: Message | None,
        response_code: int,
        error_msg: str,
    ) -> None:
        """Handle a delivery failure: classify as DEFERRED or FAILED.

        Error classification:
        - 4xx → DEFERRED (temporary)
        - 5xx → FAILED (permanent)
        - Connection error (code 0) → DEFERRED
        - NXDOMAIN (in error msg) → FAILED
        """
        is_permanent = self._is_permanent_failure(response_code, error_msg)
        retry_count = entry.retry_count + 1

        if is_permanent or retry_count > MAX_RETRIES:
            # Final failure
            await self._mark_failed(entry, error_msg)

            # Generate DSN bounce (only if original sender is not null)
            if entry.sender and message is not None:
                await self._generate_bounce(entry, message, error_msg, response_code)
        else:
            # Temporary failure — schedule retry
            interval = RETRY_INTERVALS[min(retry_count - 1, len(RETRY_INTERVALS) - 1)]
            next_retry = datetime.now(UTC) + timedelta(seconds=interval)

            async with self._session_factory() as db_session:
                await db_session.execute(
                    update(OutboundMessage)
                    .where(OutboundMessage.id == entry.id)
                    .values(
                        status=OutboundStatus.DEFERRED,
                        retry_count=retry_count,
                        next_retry_at=next_retry,
                        last_error=error_msg[:2000],
                    )
                )
                await db_session.commit()

            logger.info(
                "Message deferred: outbound_id=%s retry=%d/%d next_retry=%s error=%s",
                entry.id,
                retry_count,
                MAX_RETRIES,
                next_retry.isoformat(),
                error_msg[:200],
            )

    async def _mark_failed(self, entry: OutboundMessage, error_msg: str) -> None:
        """Mark an outbound entry as permanently FAILED."""
        async with self._session_factory() as db_session:
            await db_session.execute(
                update(OutboundMessage)
                .where(OutboundMessage.id == entry.id)
                .values(
                    status=OutboundStatus.FAILED,
                    last_error=error_msg[:2000],
                )
            )

            # Update message status to FAILED
            await db_session.execute(
                update(Message)
                .where(Message.id == entry.message_id)
                .values(status=MessageStatus.FAILED)
            )

            await db_session.commit()

        logger.warning(
            "Message permanently failed: outbound_id=%s sender=%s recipient=%s error=%s",
            entry.id,
            entry.sender,
            entry.recipient,
            error_msg[:200],
        )

    @staticmethod
    def _is_permanent_failure(response_code: int, error_msg: str) -> bool:
        """Determine if a failure is permanent (no retry)."""
        # 5xx codes are permanent
        if 500 <= response_code < 600:
            return True
        # NXDOMAIN is permanent
        if "NXDOMAIN" in error_msg.upper():
            return True
        # No MX records is permanent
        return "no mx records" in error_msg.lower()

    # ------------------------------------------------------------------
    # Sent folder + bounce
    # ------------------------------------------------------------------

    async def _add_to_sent_folder(
        self,
        db_session: AsyncSession,
        sender_address: str,
        message_id: object,
    ) -> None:
        """Add the delivered message to the sender's Sent IMAP folder.

        Finds (or creates) the ``Sent`` folder for the sender's mailbox
        and inserts an :class:`ImapFolderMessage` entry.
        """
        if not sender_address or "@" not in sender_address:
            return

        # Look up sender's mailbox
        stmt = select(Mailbox).where(
            Mailbox.address == sender_address.lower(),
            Mailbox.is_active.is_(True),
        )
        result = await db_session.execute(stmt)
        mailbox = result.scalar_one_or_none()

        if mailbox is None:
            logger.debug("Sender mailbox not found for %s, skipping Sent folder", sender_address)
            return

        # Find or create the Sent folder
        folder_stmt = select(ImapFolder).where(
            ImapFolder.mailbox_id == mailbox.id,
            ImapFolder.name == "Sent",
        )
        folder_result = await db_session.execute(folder_stmt)
        sent_folder = folder_result.scalar_one_or_none()

        if sent_folder is None:
            sent_folder = ImapFolder(
                mailbox_id=mailbox.id,
                name="Sent",
                uid_validity=1,
                uid_next=1,
            )
            db_session.add(sent_folder)
            await db_session.flush()

        # Assign UID and insert message link
        uid = sent_folder.uid_next
        sent_folder.uid_next = uid + 1
        sent_folder.message_count += 1

        folder_msg = ImapFolderMessage(
            folder_id=sent_folder.id,
            message_id=message_id,  # type: ignore[arg-type]
            uid=uid,
            flags=["\\Seen"],
        )
        db_session.add(folder_msg)

        # Notify IMAP IDLE (Redis Pub/Sub)
        try:
            await pubsub_publish(
                self._redis,
                f"mailbox:{mailbox.id}:new",
                {
                    "folder": "Sent",
                    "uid": uid,
                    "message_id": str(message_id),
                },
            )
        except Exception as exc:
            logger.debug("Failed to publish Sent notification: %s", exc)

    async def _generate_bounce(
        self,
        entry: OutboundMessage,
        message: Message,
        error_msg: str,
        response_code: int,
    ) -> None:
        """Generate and deliver a DSN bounce to the sender's INBOX.

        Double bounce prevention: if original MAIL FROM is <>, discard.
        """
        if not entry.sender:
            logger.debug("Skipping bounce for null sender (double bounce prevention)")
            return

        bounce_raw = self._bounce_generator.generate(
            original_sender=entry.sender,
            original_recipient=entry.recipient,
            original_message=message.raw,
            error_message=error_msg,
            response_code=response_code,
        )

        # Deliver bounce to sender's INBOX
        async with self._session_factory() as db_session:
            # Store bounce message
            bounce_msg = Message(
                sender="",  # null sender (MAIL FROM:<>)
                recipients=[{"address": entry.sender, "mailbox_id": "", "folder": "INBOX"}],
                subject="Undelivered Mail Returned to Sender",
                raw=bounce_raw,
                size=len(bounce_raw),
                direction=MessageDirection.INBOUND,
                status=MessageStatus.DELIVERED,
            )
            db_session.add(bounce_msg)
            await db_session.flush()

            # Add to sender's INBOX
            await self._add_to_inbox(db_session, entry.sender, bounce_msg.id)
            await db_session.commit()

        logger.info(
            "Bounce generated for failed delivery: sender=%s recipient=%s",
            entry.sender,
            entry.recipient,
        )

    async def _add_to_inbox(
        self,
        db_session: AsyncSession,
        address: str,
        message_id: object,
    ) -> None:
        """Add a message to the recipient's INBOX folder."""
        stmt = select(Mailbox).where(
            Mailbox.address == address.lower(),
            Mailbox.is_active.is_(True),
        )
        result = await db_session.execute(stmt)
        mailbox = result.scalar_one_or_none()

        if mailbox is None:
            return

        folder_stmt = select(ImapFolder).where(
            ImapFolder.mailbox_id == mailbox.id,
            ImapFolder.name == "INBOX",
        )
        folder_result = await db_session.execute(folder_stmt)
        inbox = folder_result.scalar_one_or_none()

        if inbox is None:
            inbox = ImapFolder(
                mailbox_id=mailbox.id,
                name="INBOX",
                uid_validity=1,
                uid_next=1,
            )
            db_session.add(inbox)
            await db_session.flush()

        uid = inbox.uid_next
        inbox.uid_next = uid + 1
        inbox.message_count += 1
        inbox.recent_count += 1

        folder_msg = ImapFolderMessage(
            folder_id=inbox.id,
            message_id=message_id,  # type: ignore[arg-type]
            uid=uid,
            flags=["\\Recent"],
        )
        db_session.add(folder_msg)

        try:
            await pubsub_publish(
                self._redis,
                f"mailbox:{mailbox.id}:new",
                {
                    "folder": "INBOX",
                    "uid": uid,
                    "message_id": str(message_id),
                },
            )
        except Exception as exc:
            logger.debug("Failed to publish INBOX notification: %s", exc)
