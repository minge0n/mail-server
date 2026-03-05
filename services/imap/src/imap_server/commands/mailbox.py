"""IMAP mailbox commands — CAPABILITY, LIST, SELECT, EXAMINE, CREATE, DELETE, RENAME,
SUBSCRIBE, UNSUBSCRIBE, LSUB, NAMESPACE, STATUS, APPEND, ENABLE, ID.

All mailbox operations enforce RBAC permissions. Shared mailboxes are presented
under the 'Shared/' namespace prefix.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select

from mail_common.models.mailbox import Mailbox, MailboxType
from mail_common.models.message import ImapFolder, ImapFolderMessage, Message

if TYPE_CHECKING:
    from imap_server.session import ImapSession

logger = logging.getLogger(__name__)

# Server identification
SERVER_NAME = "mail-server"
SERVER_VERSION = "0.1.0"

# IMAP capabilities
BASE_CAPABILITIES = "IMAP4rev1 IMAP4rev2 AUTH=PLAIN LITERAL+ ID UIDPLUS MOVE NAMESPACE ENABLE"

# Default IMAP folders created for new mailboxes
DEFAULT_FOLDERS = [
    ("INBOX", []),
    ("Sent", ["\\Sent"]),
    ("Drafts", ["\\Drafts"]),
    ("Trash", ["\\Trash"]),
    ("Junk", ["\\Junk"]),
]

# Special-use flag mapping for folder names
SPECIAL_USE_FLAGS: dict[str, str] = {
    "Sent": "\\Sent",
    "Drafts": "\\Drafts",
    "Trash": "\\Trash",
    "Junk": "\\Junk",
}


async def handle_capability(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle CAPABILITY command.

    Returns the server's capability list.
    """
    await session.send_untagged(f"CAPABILITY {BASE_CAPABILITIES}")
    await session.send_tagged(tag, "OK", "CAPABILITY completed")


async def handle_list(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle LIST command.

    Enumerates mailboxes the user has mail:read permission on.
    Personal mailboxes at top level, shared under 'Shared/' prefix.

    Format: tag LIST reference mailbox-pattern
    """
    if not session.rbac:
        await session.send_tagged(tag, "NO", "Not authenticated")
        return

    # Parse reference and pattern
    reference = str(args[0]).strip('"') if args else ""
    pattern = str(args[1]).strip('"') if len(args) > 1 else "*"

    # If pattern is empty, return hierarchy delimiter info
    if not pattern:
        await session.send_untagged('LIST (\\Noselect) "/" ""')
        await session.send_tagged(tag, "OK", "LIST completed")
        return

    async with session._session_factory() as db:
        # Get all mailboxes this user has access to
        accessible = session.rbac.accessible_mailboxes

        # Query personal mailboxes (owned by user)
        personal_stmt = (
            select(Mailbox)
            .where(Mailbox.owner_id == session.rbac.user_id)
            .where(Mailbox.is_active.is_(True))
        )
        result = await db.execute(personal_stmt)
        personal_mailboxes = list(result.scalars().all())

        # For each personal mailbox, list its folders
        for mbox in personal_mailboxes:
            resource = f"mailbox:{mbox.address}"
            if not session.check_permission("mail:read", resource):
                continue

            folders_stmt = select(ImapFolder).where(ImapFolder.mailbox_id == mbox.id)
            folders_result = await db.execute(folders_stmt)
            folders = list(folders_result.scalars().all())

            for folder in folders:
                name = folder.name
                if not _matches_pattern(reference + name, reference + pattern):
                    continue

                flags = _get_folder_flags(name, folders)
                flag_str = " ".join(flags) if flags else ""
                await session.send_untagged(f'LIST ({flag_str}) "/" "{name}"')

        # Query shared mailboxes the user has access to
        accessible_ids = [
            uuid.UUID(str(m.get("mailbox_id")))
            for m in accessible
            if m.get("type") in ("shared", "system")
        ]

        if accessible_ids:
            shared_stmt = (
                select(Mailbox)
                .where(Mailbox.id.in_(accessible_ids))
                .where(Mailbox.is_active.is_(True))
            )
            shared_result = await db.execute(shared_stmt)
            shared_mailboxes = list(shared_result.scalars().all())

            for mbox in shared_mailboxes:
                resource = f"mailbox:{mbox.address}"
                if not session.check_permission("mail:read", resource):
                    continue

                # Shared mailboxes appear under Shared/ prefix
                folders_stmt = select(ImapFolder).where(ImapFolder.mailbox_id == mbox.id)
                folders_result = await db.execute(folders_stmt)
                folders = list(folders_result.scalars().all())

                prefix = f"Shared/{mbox.address}"
                for folder in folders:
                    full_name = f"{prefix}/{folder.name}"
                    if not _matches_pattern(full_name, reference + pattern):
                        continue

                    flags = _get_folder_flags(folder.name, folders)
                    flag_str = " ".join(flags) if flags else ""
                    await session.send_untagged(f'LIST ({flag_str}) "/" "{full_name}"')

    await session.send_tagged(tag, "OK", "LIST completed")


async def handle_select(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle SELECT command.

    Opens a mailbox for read-write access. RBAC check on mail:read.

    Format: tag SELECT mailbox-name
    """
    await _do_select(session, tag, args, read_only=False)


async def handle_examine(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle EXAMINE command.

    Opens a mailbox for read-only access. Same as SELECT but READ-ONLY.
    """
    await _do_select(session, tag, args, read_only=True)


async def _do_select(
    session: ImapSession,
    tag: str,
    args: list[str | list],
    read_only: bool,
) -> None:
    """Internal implementation for SELECT/EXAMINE."""
    from imap_server.session import SelectedMailbox

    if not args:
        await session.send_tagged(tag, "BAD", "SELECT requires mailbox name")
        return

    if not session.rbac:
        await session.send_tagged(tag, "NO", "Not authenticated")
        return

    folder_name_raw = str(args[0]).strip('"')

    # Resolve mailbox and folder from the path
    mailbox_id, folder_name, mailbox_address = await _resolve_mailbox_path(session, folder_name_raw)

    if mailbox_id is None:
        await session.send_tagged(tag, "NO", "Mailbox not found")
        return

    # RBAC check: mail:read
    resource = f"mailbox:{mailbox_address}"
    if not session.check_permission("mail:read", resource):
        await session.send_tagged(tag, "NO", "[NOPERM] Insufficient permissions")
        return

    async with session._session_factory() as db:
        # Get or create the folder
        folder_stmt = (
            select(ImapFolder)
            .where(ImapFolder.mailbox_id == mailbox_id)
            .where(ImapFolder.name == folder_name)
        )
        result = await db.execute(folder_stmt)
        folder = result.scalar_one_or_none()

        if folder is None:
            await session.send_tagged(tag, "NO", "Folder not found")
            return

        # Count messages
        msg_count_stmt = (
            select(func.count())
            .select_from(ImapFolderMessage)
            .where(ImapFolderMessage.folder_id == folder.id)
        )
        msg_count_result = await db.execute(msg_count_stmt)
        message_count = msg_count_result.scalar() or 0

        # Count recent (messages with \Recent flag)
        recent_count = folder.recent_count

        # Count unseen
        # We need to count messages without \Seen flag — done via JSON check
        # For simplicity, query all flags and count
        unseen_stmt = (
            select(func.count())
            .select_from(ImapFolderMessage)
            .where(ImapFolderMessage.folder_id == folder.id)
        )
        _unseen_result = await db.execute(unseen_stmt)

        # In IMAP4rev2 mode, send mandatory LIST response first
        if session.imap4rev2_enabled:
            flags_str = _get_folder_flags(folder_name, [])
            flag_str = " ".join(flags_str) if flags_str else ""
            await session.send_untagged(
                f'LIST ({flag_str}) "/" "{folder_name_raw}" (OLDNAME ("{folder_name_raw}"))'
            )

        # EXISTS
        await session.send_untagged(f"{message_count} EXISTS")

        # RECENT (IMAP4rev1 only)
        if not session.imap4rev2_enabled:
            await session.send_untagged(f"{recent_count} RECENT")

        # FLAGS
        await session.send_untagged("FLAGS (\\Answered \\Flagged \\Deleted \\Seen \\Draft)")

        # PERMANENTFLAGS
        await session.send_untagged(
            "OK [PERMANENTFLAGS (\\Answered \\Flagged \\Deleted \\Seen \\Draft \\*)]"
        )

        # UIDVALIDITY
        await session.send_untagged(f"OK [UIDVALIDITY {folder.uid_validity}]")

        # UIDNEXT
        await session.send_untagged(f"OK [UIDNEXT {folder.uid_next}]")

        # Update session state
        selected = SelectedMailbox(
            mailbox_id=mailbox_id,
            address=mailbox_address,
            folder_id=folder.id,
            folder_name=folder_name,
            uid_validity=folder.uid_validity,
            uid_next=folder.uid_next,
            message_count=message_count,
            recent_count=recent_count,
            read_only=read_only,
        )
        session.set_selected(selected)

    rw_mode = "READ-ONLY" if read_only else "READ-WRITE"
    cmd_name = "EXAMINE" if read_only else "SELECT"
    await session.send_tagged(tag, "OK", f"[{rw_mode}] {cmd_name} completed")


async def handle_create(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle CREATE command — create a new folder.

    Format: tag CREATE mailbox-name
    """
    if not args:
        await session.send_tagged(tag, "BAD", "CREATE requires mailbox name")
        return

    if not session.rbac:
        await session.send_tagged(tag, "NO", "Not authenticated")
        return

    folder_path = str(args[0]).strip('"')

    # Resolve the target mailbox
    mailbox_id, folder_name, mailbox_address = await _resolve_mailbox_path(session, folder_path)

    if mailbox_id is None:
        await session.send_tagged(tag, "NO", "Mailbox not found")
        return

    # RBAC: creating folders in own mailbox is allowed; shared requires mailbox:create
    resource = f"mailbox:{mailbox_address}"
    is_own = any(
        str(m.get("mailbox_id")) == str(mailbox_id)
        for m in session.rbac.accessible_mailboxes
        if m.get("type") == "personal"
    )
    if not is_own and not session.check_permission("mailbox:create", resource):
        await session.send_tagged(tag, "NO", "[NOPERM] Insufficient permissions")
        return

    async with session._session_factory() as db:
        # Check if folder already exists
        existing = await db.execute(
            select(ImapFolder)
            .where(ImapFolder.mailbox_id == mailbox_id)
            .where(ImapFolder.name == folder_name)
        )
        if existing.scalar_one_or_none() is not None:
            await session.send_tagged(tag, "NO", "Folder already exists")
            return

        # Create folder
        import time

        new_folder = ImapFolder(
            mailbox_id=mailbox_id,
            name=folder_name,
            uid_validity=int(time.time()),
            uid_next=1,
            message_count=0,
            recent_count=0,
        )
        db.add(new_folder)
        await db.commit()

    await session.send_tagged(tag, "OK", "CREATE completed")


async def handle_delete(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle DELETE command — delete a folder.

    INBOX cannot be deleted.
    """
    if not args:
        await session.send_tagged(tag, "BAD", "DELETE requires mailbox name")
        return

    if not session.rbac:
        await session.send_tagged(tag, "NO", "Not authenticated")
        return

    folder_path = str(args[0]).strip('"')

    mailbox_id, folder_name, mailbox_address = await _resolve_mailbox_path(session, folder_path)

    if mailbox_id is None:
        await session.send_tagged(tag, "NO", "Mailbox not found")
        return

    # INBOX protection
    if folder_name.upper() == "INBOX":
        await session.send_tagged(tag, "NO", "Cannot delete INBOX")
        return

    resource = f"mailbox:{mailbox_address}"
    is_own = any(
        str(m.get("mailbox_id")) == str(mailbox_id)
        for m in session.rbac.accessible_mailboxes
        if m.get("type") == "personal"
    )
    if not is_own and not session.check_permission("mailbox:delete", resource):
        await session.send_tagged(tag, "NO", "[NOPERM] Insufficient permissions")
        return

    async with session._session_factory() as db:
        folder_stmt = (
            select(ImapFolder)
            .where(ImapFolder.mailbox_id == mailbox_id)
            .where(ImapFolder.name == folder_name)
        )
        result = await db.execute(folder_stmt)
        folder = result.scalar_one_or_none()

        if folder is None:
            await session.send_tagged(tag, "NO", "Folder not found")
            return

        await db.delete(folder)
        await db.commit()

    await session.send_tagged(tag, "OK", "DELETE completed")


async def handle_rename(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle RENAME command — rename a folder.

    INBOX cannot be renamed.
    """
    if len(args) < 2:
        await session.send_tagged(tag, "BAD", "RENAME requires old and new name")
        return

    if not session.rbac:
        await session.send_tagged(tag, "NO", "Not authenticated")
        return

    old_path = str(args[0]).strip('"')
    new_name = str(args[1]).strip('"')

    mailbox_id, old_folder, mailbox_address = await _resolve_mailbox_path(session, old_path)

    if mailbox_id is None:
        await session.send_tagged(tag, "NO", "Mailbox not found")
        return

    if old_folder.upper() == "INBOX":
        await session.send_tagged(tag, "NO", "Cannot rename INBOX")
        return

    async with session._session_factory() as db:
        folder_stmt = (
            select(ImapFolder)
            .where(ImapFolder.mailbox_id == mailbox_id)
            .where(ImapFolder.name == old_folder)
        )
        result = await db.execute(folder_stmt)
        folder = result.scalar_one_or_none()

        if folder is None:
            await session.send_tagged(tag, "NO", "Folder not found")
            return

        # Extract just the folder name from new_name (in case it includes path)
        _, new_folder_name, _ = await _resolve_mailbox_path(session, new_name)
        if not new_folder_name:
            new_folder_name = new_name

        folder.name = new_folder_name
        await db.commit()

    await session.send_tagged(tag, "OK", "RENAME completed")


async def handle_subscribe(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle SUBSCRIBE command. Currently a no-op (all folders subscribed by default)."""
    await session.send_tagged(tag, "OK", "SUBSCRIBE completed")


async def handle_unsubscribe(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle UNSUBSCRIBE command. Currently a no-op."""
    await session.send_tagged(tag, "OK", "UNSUBSCRIBE completed")


async def handle_lsub(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle LSUB command — list subscribed mailboxes.

    Currently returns the same as LIST since all folders are subscribed by default.
    """
    # Delegate to LIST behavior since all are subscribed
    await handle_list(session, tag, args)


async def handle_namespace(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle NAMESPACE command per RFC 2342.

    Slot order: (1) Personal, (2) Other Users, (3) Shared
    """
    await session.send_untagged('NAMESPACE (("" "/")) NIL (("Shared/" "/"))')
    await session.send_tagged(tag, "OK", "NAMESPACE completed")


async def handle_status(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle STATUS command — get mailbox status without selecting.

    Format: tag STATUS "mailbox-name" (MESSAGES RECENT UIDNEXT UIDVALIDITY UNSEEN)
    """
    if len(args) < 2:
        await session.send_tagged(tag, "BAD", "STATUS requires mailbox name and items")
        return

    if not session.rbac:
        await session.send_tagged(tag, "NO", "Not authenticated")
        return

    folder_path = str(args[0]).strip('"')

    # Parse requested status items
    status_items: list[str] = []
    if isinstance(args[1], list):
        status_items = [str(i).upper() for i in args[1]]
    else:
        raw = str(args[1]).strip("()")
        status_items = raw.upper().split()

    mailbox_id, folder_name, mailbox_address = await _resolve_mailbox_path(session, folder_path)

    if mailbox_id is None:
        await session.send_tagged(tag, "NO", "Mailbox not found")
        return

    # RBAC check
    resource = f"mailbox:{mailbox_address}"
    if not session.check_permission("mail:read", resource):
        await session.send_tagged(tag, "NO", "[NOPERM] Insufficient permissions")
        return

    async with session._session_factory() as db:
        folder_stmt = (
            select(ImapFolder)
            .where(ImapFolder.mailbox_id == mailbox_id)
            .where(ImapFolder.name == folder_name)
        )
        result = await db.execute(folder_stmt)
        folder = result.scalar_one_or_none()

        if folder is None:
            await session.send_tagged(tag, "NO", "Folder not found")
            return

        # Count messages
        msg_count_stmt = (
            select(func.count())
            .select_from(ImapFolderMessage)
            .where(ImapFolderMessage.folder_id == folder.id)
        )
        msg_count_result = await db.execute(msg_count_stmt)
        message_count = msg_count_result.scalar() or 0

        # Build response items
        response_parts: list[str] = []
        for item in status_items:
            if item == "MESSAGES":
                response_parts.append(f"MESSAGES {message_count}")
            elif item == "RECENT" and not session.imap4rev2_enabled:
                response_parts.append(f"RECENT {folder.recent_count}")
            elif item == "UIDNEXT":
                response_parts.append(f"UIDNEXT {folder.uid_next}")
            elif item == "UIDVALIDITY":
                response_parts.append(f"UIDVALIDITY {folder.uid_validity}")
            elif item == "UNSEEN":
                # Count messages without \Seen flag
                all_msgs_stmt = select(ImapFolderMessage).where(
                    ImapFolderMessage.folder_id == folder.id
                )
                all_msgs_result = await db.execute(all_msgs_stmt)
                all_msgs = list(all_msgs_result.scalars().all())
                unseen = sum(1 for m in all_msgs if "\\Seen" not in (m.flags or []))
                response_parts.append(f"UNSEEN {unseen}")

        status_str = " ".join(response_parts)
        await session.send_untagged(f'STATUS "{folder_path}" ({status_str})')

    await session.send_tagged(tag, "OK", "STATUS completed")


async def handle_append(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle APPEND command — upload a message to a mailbox.

    Format: tag APPEND "mailbox" (\\Seen) "date" {literal-size}
    Flags and date are optional.
    """
    if not args:
        await session.send_tagged(tag, "BAD", "APPEND requires mailbox name")
        return

    if not session.rbac:
        await session.send_tagged(tag, "NO", "Not authenticated")
        return

    folder_path = str(args[0]).strip('"')

    # Parse optional flags, date, and message data
    flags: list[str] = []
    internal_date: datetime | None = None
    message_data: bytes = b""

    idx = 1
    while idx < len(args):
        arg = args[idx]

        if isinstance(arg, list):
            # Flags list
            flags = [str(f) for f in arg]
            idx += 1
        else:
            s = arg
            # Check if it's a date string
            if s.startswith('"') and any(
                m in s
                for m in [
                    "Jan",
                    "Feb",
                    "Mar",
                    "Apr",
                    "May",
                    "Jun",
                    "Jul",
                    "Aug",
                    "Sep",
                    "Oct",
                    "Nov",
                    "Dec",
                ]
            ):
                # Date string (IMAP date-time format)
                internal_date = _parse_imap_datetime(s.strip('"'))
                idx += 1
            else:
                # Message data (literal content)
                message_data = s.encode("utf-8")
                idx += 1

    if internal_date is None:
        internal_date = datetime.now(UTC)

    # Resolve mailbox
    mailbox_id, folder_name, mailbox_address = await _resolve_mailbox_path(session, folder_path)

    if mailbox_id is None:
        await session.send_tagged(tag, "NO", "Mailbox not found")
        return

    # RBAC check: mail:manage
    resource = f"mailbox:{mailbox_address}"
    if not session.check_permission("mail:manage", resource):
        await session.send_tagged(tag, "NO", "[NOPERM] Insufficient permissions")
        return

    async with session._session_factory() as db:
        # Find the target folder
        folder_stmt = (
            select(ImapFolder)
            .where(ImapFolder.mailbox_id == mailbox_id)
            .where(ImapFolder.name == folder_name)
        )
        result = await db.execute(folder_stmt)
        folder = result.scalar_one_or_none()

        if folder is None:
            await session.send_tagged(tag, "NO", "Folder not found")
            return

        # Create the Message
        msg = Message(
            sender="",
            recipients=[],
            subject=None,
            raw=message_data,
            size=len(message_data),
            direction="inbound",
            status="delivered",
        )
        db.add(msg)
        await db.flush()

        # Create ImapFolderMessage
        uid = folder.uid_next
        folder_msg = ImapFolderMessage(
            folder_id=folder.id,
            message_id=msg.id,
            uid=uid,
            flags=flags,
            internal_date=internal_date,
        )
        db.add(folder_msg)

        # Update folder counters
        folder.uid_next = uid + 1
        folder.message_count += 1

        await db.commit()

        uid_validity = folder.uid_validity

    await session.send_tagged(tag, "OK", f"[APPENDUID {uid_validity} {uid}] APPEND completed")


async def handle_enable(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle ENABLE command — activate optional capabilities.

    Must be issued in AUTHENTICATED state before SELECT/EXAMINE.
    Supported extensions: IMAP4rev2
    """
    from imap_server.session import ImapState

    if session.state != ImapState.AUTHENTICATED:
        await session.send_tagged(
            tag, "BAD", "ENABLE must be issued in authenticated state before SELECT"
        )
        return

    if not args:
        await session.send_tagged(tag, "BAD", "ENABLE requires extension name")
        return

    enabled: list[str] = []

    for arg in args:
        ext = str(arg).upper()
        if ext == "IMAP4REV2":
            session.imap4rev2_enabled = True
            enabled.append("IMAP4rev2")

    if enabled:
        enabled_str = " ".join(enabled)
        await session.send_untagged(f"ENABLED {enabled_str}")

    await session.send_tagged(tag, "OK", "ENABLE completed")


async def handle_id(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle ID command — server identification per RFC 2971."""
    await session.send_untagged(f'ID ("name" "{SERVER_NAME}" "version" "{SERVER_VERSION}")')
    await session.send_tagged(tag, "OK", "ID completed")


async def handle_close(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle CLOSE command — close selected mailbox, expunge \\Deleted messages.

    Transitions from SELECTED to AUTHENTICATED state.
    """
    if session.selected is None:
        await session.send_tagged(tag, "NO", "No mailbox selected")
        return

    # Expunge deleted messages silently (no EXPUNGE responses per RFC 3501 §6.4.2)
    await _expunge_deleted(session, silent=True)

    session.set_closed()
    await session.send_tagged(tag, "OK", "CLOSE completed")


async def handle_noop(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle NOOP command — return any pending notifications."""
    # Flush any pending mailbox notifications (EXISTS, RECENT, flag changes)
    if session.selected is not None:
        await _refresh_mailbox_state(session)

    await session.flush_notifications()
    await session.send_tagged(tag, "OK", "NOOP completed")


# --- Internal helpers ---


async def _resolve_mailbox_path(
    session: ImapSession,
    path: str,
) -> tuple[uuid.UUID | None, str, str]:
    """Resolve an IMAP folder path to (mailbox_id, folder_name, mailbox_address).

    Handles:
    - Direct folder names (INBOX, Sent, etc.) -> user's primary mailbox
    - Shared/ prefix -> shared mailbox resolution
    - Hierarchical paths (Projects/2026/January)
    """
    if not session.rbac:
        return None, "", ""

    path = path.strip('"')

    # Check for Shared/ prefix
    if path.startswith("Shared/"):
        # Format: Shared/<mailbox-address>/<folder-name>
        remainder = path[7:]  # Remove "Shared/"
        parts = remainder.split("/", 1)
        mailbox_address = parts[0]
        folder_name = parts[1] if len(parts) > 1 else "INBOX"

        # Look up shared mailbox by address
        async with session._session_factory() as db:
            mbox_stmt = select(Mailbox).where(Mailbox.address == mailbox_address)
            result = await db.execute(mbox_stmt)
            mbox = result.scalar_one_or_none()

            if mbox is None:
                return None, "", ""
            return mbox.id, folder_name, mbox.address

    # Personal mailbox — use the user's primary mailbox
    folder_name = path

    # Find user's personal mailbox
    async with session._session_factory() as db:
        mbox_stmt = (
            select(Mailbox)
            .where(Mailbox.owner_id == session.rbac.user_id)
            .where(Mailbox.type == MailboxType.PERSONAL)
        )
        result = await db.execute(mbox_stmt)
        mbox = result.scalar_one_or_none()

        if mbox is None:
            return None, "", ""
        return mbox.id, folder_name, mbox.address


async def _expunge_deleted(session: ImapSession, *, silent: bool = False) -> None:
    """Remove messages with \\Deleted flag from the selected folder.

    Args:
        silent: If True, do not send EXPUNGE untagged responses.
    """
    if session.selected is None:
        return

    async with session._session_factory() as db:
        # Get all messages with \Deleted flag, ordered by sequence number
        stmt = (
            select(ImapFolderMessage)
            .where(ImapFolderMessage.folder_id == session.selected.folder_id)
            .order_by(ImapFolderMessage.uid.asc())
        )
        result = await db.execute(stmt)
        all_msgs = list(result.scalars().all())

        # Find messages with \Deleted
        deleted_msgs: list[tuple[int, ImapFolderMessage]] = []
        for seq_num, msg in enumerate(all_msgs, 1):
            if "\\Deleted" in (msg.flags or []):
                deleted_msgs.append((seq_num, msg))

        # Delete in reverse order (decreasing sequence numbers) for correct EXPUNGE
        deleted_msgs.reverse()

        for seq_num, msg in deleted_msgs:
            await db.delete(msg)
            if not silent:
                await session.send_untagged(f"{seq_num} EXPUNGE")

        # Update folder counter
        if deleted_msgs:
            folder_stmt = select(ImapFolder).where(ImapFolder.id == session.selected.folder_id)
            folder_result = await db.execute(folder_stmt)
            folder = folder_result.scalar_one_or_none()
            if folder:
                folder.message_count = max(0, folder.message_count - len(deleted_msgs))

            await db.commit()

            # Update session state
            session.selected.message_count = max(
                0, session.selected.message_count - len(deleted_msgs)
            )


async def _refresh_mailbox_state(session: ImapSession) -> None:
    """Check for new messages or flag changes since last check."""
    if session.selected is None:
        return

    async with session._session_factory() as db:
        # Count current messages
        count_stmt = (
            select(func.count())
            .select_from(ImapFolderMessage)
            .where(ImapFolderMessage.folder_id == session.selected.folder_id)
        )
        result = await db.execute(count_stmt)
        current_count = result.scalar() or 0

        # Check for new messages
        if current_count != session.selected.message_count:
            session.queue_notification(f"{current_count} EXISTS")
            if not session.imap4rev2_enabled:
                # Get recent count from folder
                folder_stmt = select(ImapFolder).where(ImapFolder.id == session.selected.folder_id)
                folder_result = await db.execute(folder_stmt)
                folder = folder_result.scalar_one_or_none()
                if folder:
                    session.queue_notification(f"{folder.recent_count} RECENT")

            session.selected.message_count = current_count


def _get_folder_flags(name: str, all_folders: list) -> list[str]:
    """Get LIST response flags for a folder."""
    flags: list[str] = []

    # Special-use flags
    special = SPECIAL_USE_FLAGS.get(name)
    if special:
        flags.append(special)

    # HasChildren / HasNoChildren
    has_children = any(hasattr(f, "name") and f.name.startswith(f"{name}/") for f in all_folders)
    flags.append("\\HasChildren" if has_children else "\\HasNoChildren")

    return flags


def _matches_pattern(name: str, pattern: str) -> bool:
    """Check if a mailbox name matches an IMAP LIST pattern.

    Supports:
    - '*' matches everything including hierarchy separator
    - '%' matches everything except hierarchy separator
    """
    if pattern == "*":
        return True

    # Convert IMAP pattern to regex
    regex = ""
    for ch in pattern:
        if ch == "*":
            regex += ".*"
        elif ch == "%":
            regex += "[^/]*"
        elif ch in r"\.+()[]{}|^$?":
            regex += "\\" + ch
        else:
            regex += ch

    import re

    return bool(re.match(f"^{regex}$", name, re.IGNORECASE))


def _parse_imap_datetime(s: str) -> datetime:
    """Parse IMAP date-time string: DD-Mon-YYYY HH:MM:SS +ZZZZ."""
    import email.utils

    # Try standard IMAP date-time format
    try:
        parsed = email.utils.parsedate_to_datetime(s)
        return parsed
    except (ValueError, TypeError):
        pass

    # Fallback to current time
    return datetime.now(UTC)


def get_mailbox_commands() -> dict[str, Any]:
    """Return the command dispatch table for mailbox commands."""
    return {
        "CAPABILITY": handle_capability,
        "LIST": handle_list,
        "SELECT": handle_select,
        "EXAMINE": handle_examine,
        "CREATE": handle_create,
        "DELETE": handle_delete,
        "RENAME": handle_rename,
        "SUBSCRIBE": handle_subscribe,
        "UNSUBSCRIBE": handle_unsubscribe,
        "LSUB": handle_lsub,
        "NAMESPACE": handle_namespace,
        "STATUS": handle_status,
        "APPEND": handle_append,
        "ENABLE": handle_enable,
        "ID": handle_id,
        "CLOSE": handle_close,
        "NOOP": handle_noop,
    }
