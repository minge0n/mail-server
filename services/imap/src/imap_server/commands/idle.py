"""IMAP IDLE command — real-time mailbox notifications via Redis Pub/Sub.

Subscribes to Redis channel `mailbox:{mailbox_id}:new` for new mail notifications.
29-minute timeout per RFC 2177 recommendation.
Client sends DONE to terminate IDLE.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from typing import TYPE_CHECKING, Any

import redis.asyncio as aioredis
from redis.asyncio.client import PubSub

if TYPE_CHECKING:
    from imap_server.session import ImapSession

logger = logging.getLogger(__name__)

# IDLE timeout: 29 minutes per RFC 2177 recommendation
IDLE_TIMEOUT_SECONDS = 29 * 60

# Redis pool — set at server startup
_redis_pool: aioredis.Redis | None = None


def configure(redis_pool: aioredis.Redis) -> None:
    """Configure the Redis pool for IDLE Pub/Sub subscriptions."""
    global _redis_pool
    _redis_pool = redis_pool


async def handle_idle(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle IDLE command per RFC 2177.

    Flow:
    1. Server sends `+ idling`
    2. Subscribe to Redis Pub/Sub channel `mailbox:{mailbox_id}:new`
    3. Wait for either:
       a. Redis notification -> send `* n EXISTS` etc.
       b. Client sends `DONE` -> terminate
       c. 29-minute timeout -> terminate
    """
    if session.selected is None:
        await session.send_tagged(tag, "NO", "No mailbox selected")
        return

    if _redis_pool is None:
        await session.send_tagged(tag, "NO", "IDLE not available (no Redis connection)")
        return

    # Send continuation response
    await session.send_continuation("idling")

    # Subscribe to mailbox notifications
    channel_name = f"mailbox:{session.selected.mailbox_id}:new"

    pubsub = _redis_pool.pubsub()
    await pubsub.subscribe(channel_name)

    try:
        # Create tasks for:
        # 1. Listening for Redis messages
        # 2. Listening for client DONE
        done_event = asyncio.Event()

        redis_task = asyncio.create_task(_listen_redis(session, pubsub, done_event))
        client_task = asyncio.create_task(_listen_client_done(session, done_event))

        # Wait with timeout
        try:
            await asyncio.wait_for(done_event.wait(), timeout=IDLE_TIMEOUT_SECONDS)
        except TimeoutError:
            logger.debug(
                "IDLE timeout after %d seconds",
                IDLE_TIMEOUT_SECONDS,
                extra={"session_id": session.session_id},
            )

        # Cancel pending tasks
        redis_task.cancel()
        client_task.cancel()

        with contextlib.suppress(asyncio.CancelledError):
            await redis_task
        with contextlib.suppress(asyncio.CancelledError):
            await client_task

    finally:
        # Unsubscribe and close pubsub
        await pubsub.unsubscribe(channel_name)
        await pubsub.aclose()

    await session.send_tagged(tag, "OK", "IDLE completed")


async def _listen_redis(
    session: ImapSession,
    pubsub: PubSub,
    done_event: asyncio.Event,
) -> None:
    """Listen for Redis Pub/Sub messages and send IMAP notifications."""
    try:
        while not done_event.is_set():
            message = await pubsub.get_message(
                ignore_subscribe_messages=True,
                timeout=1.0,
            )
            if message is None:
                continue

            if message["type"] == "message":
                data = message.get("data", "")
                if isinstance(data, bytes):
                    data = data.decode("utf-8", errors="replace")

                try:
                    notification = json.loads(str(data))
                except (json.JSONDecodeError, TypeError):
                    notification = {"type": "new_message"}

                event_type = notification.get("type", "new_message")

                if event_type == "new_message":
                    # Refresh message count and send EXISTS
                    await _send_exists_notification(session)

                elif event_type == "flag_change":
                    # Send FETCH notification with updated flags
                    seq_num = notification.get("seq_num")
                    flags = notification.get("flags", [])
                    if seq_num and flags:
                        flags_str = " ".join(flags)
                        await session.send_untagged(f"{seq_num} FETCH (FLAGS ({flags_str}))")

    except asyncio.CancelledError:
        pass
    except Exception:
        logger.exception(
            "Error in Redis listener",
            extra={"session_id": session.session_id},
        )


async def _listen_client_done(
    session: ImapSession,
    done_event: asyncio.Event,
) -> None:
    """Listen for the client's DONE command to terminate IDLE."""
    try:
        while not done_event.is_set():
            line = await session.parser._read_line()
            if line is None:
                # EOF — client disconnected
                done_event.set()
                return

            if line.strip().upper() == "DONE":
                done_event.set()
                return

            # Any other command during IDLE is a protocol error
            # We can't send a tagged BAD here since we don't have a tag
            # The client should only send DONE during IDLE
            logger.warning(
                "Unexpected input during IDLE: %s",
                line,
                extra={"session_id": session.session_id},
            )

    except asyncio.CancelledError:
        pass
    except Exception:
        logger.exception(
            "Error listening for DONE",
            extra={"session_id": session.session_id},
        )
        done_event.set()


async def _send_exists_notification(session: ImapSession) -> None:
    """Refresh mailbox state and send EXISTS notification."""
    if session.selected is None:
        return

    from sqlalchemy import func, select

    from mail_common.models.message import ImapFolder, ImapFolderMessage

    async with session._session_factory() as db:
        count_stmt = (
            select(func.count())
            .select_from(ImapFolderMessage)
            .where(ImapFolderMessage.folder_id == session.selected.folder_id)
        )
        result = await db.execute(count_stmt)
        current_count = result.scalar() or 0

        if current_count != session.selected.message_count:
            await session.send_untagged(f"{current_count} EXISTS")

            if not session.imap4rev2_enabled:
                folder_stmt = select(ImapFolder).where(ImapFolder.id == session.selected.folder_id)
                folder_result = await db.execute(folder_stmt)
                folder = folder_result.scalar_one_or_none()
                if folder:
                    await session.send_untagged(f"{folder.recent_count} RECENT")

            session.selected.message_count = current_count


def get_idle_commands() -> dict[str, Any]:
    """Return the command dispatch table for IDLE."""
    return {
        "IDLE": handle_idle,
    }
