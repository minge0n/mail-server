"""IMAP message commands — FETCH, STORE, COPY, MOVE, EXPUNGE, UID EXPUNGE, NOOP.

FETCH is the most complex IMAP command. This module handles all data items:
FLAGS, UID, RFC822.SIZE, INTERNALDATE, ENVELOPE, BODY[], BODY.PEEK[],
BODY[HEADER], BODY[TEXT], BODY[HEADER.FIELDS (...)], BODY[n], BODYSTRUCTURE.
"""

from __future__ import annotations

import email
import email.header
import email.message
import email.policy
import email.utils
import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from imap_server.parser import (
    BodySection,
    expand_sequence_set,
    format_nstring,
    parse_fetch_items,
    parse_store_flags,
)
from mail_common.models.message import ImapFolder, ImapFolderMessage

if TYPE_CHECKING:
    from imap_server.session import ImapSession

logger = logging.getLogger(__name__)


# --- FETCH ---


async def handle_fetch(
    session: ImapSession,
    tag: str,
    args: list[str | list],
    *,
    uid_mode: bool = False,
) -> None:
    """Handle FETCH command.

    Format: tag FETCH sequence-set data-items
    UID variant: tag UID FETCH sequence-set data-items
    """
    if session.selected is None:
        await session.send_tagged(tag, "NO", "No mailbox selected")
        return

    if len(args) < 2:
        await session.send_tagged(tag, "BAD", "FETCH requires sequence set and data items")
        return

    seq_str = str(args[0])
    data_args = args[1:]

    # Parse fetch items
    fetch_items = parse_fetch_items(data_args)

    async with session._session_factory() as db:
        # Get all messages in the selected folder, ordered by UID
        stmt = (
            select(ImapFolderMessage)
            .options(selectinload(ImapFolderMessage.message))
            .where(ImapFolderMessage.folder_id == session.selected.folder_id)
            .order_by(ImapFolderMessage.uid.asc())
        )
        result = await db.execute(stmt)
        all_msgs = list(result.scalars().all())

        if not all_msgs:
            await session.send_tagged(tag, "OK", "FETCH completed")
            return

        # Resolve sequence set
        if uid_mode:
            max_uid = max(m.uid for m in all_msgs)
            target_uids = set(expand_sequence_set(seq_str, max_uid))
            target_msgs = [(seq + 1, m) for seq, m in enumerate(all_msgs) if m.uid in target_uids]
        else:
            max_seq = len(all_msgs)
            target_seqs = set(expand_sequence_set(seq_str, max_seq))
            target_msgs = [
                (seq + 1, m) for seq, m in enumerate(all_msgs) if (seq + 1) in target_seqs
            ]

        # Track if we need to set \Seen flag for non-PEEK body fetches
        msgs_to_mark_seen: list[ImapFolderMessage] = []

        for seq_num, folder_msg in target_msgs:
            response_parts: list[str] = []
            raw_parts: list[tuple[str, bytes]] = []  # (header, data) for literals

            for item in fetch_items:
                if isinstance(item, BodySection):
                    part_resp, literal_data = await _fetch_body_section(folder_msg, item)
                    if literal_data is not None:
                        raw_parts.append((part_resp, literal_data))
                    else:
                        response_parts.append(part_resp)

                    # Mark \Seen for non-PEEK fetches
                    if not item.peek and "\\Seen" not in (folder_msg.flags or []):
                        msgs_to_mark_seen.append(folder_msg)

                elif item == "FLAGS":
                    flags_str = " ".join(folder_msg.flags or [])
                    response_parts.append(f"FLAGS ({flags_str})")

                elif item == "UID":
                    response_parts.append(f"UID {folder_msg.uid}")

                elif item == "RFC822.SIZE":
                    response_parts.append(f"RFC822.SIZE {folder_msg.message.size}")

                elif item == "INTERNALDATE":
                    date_str = _format_imap_datetime(folder_msg.internal_date)
                    response_parts.append(f'INTERNALDATE "{date_str}"')

                elif item == "ENVELOPE":
                    env = _build_envelope(folder_msg.message.raw)
                    response_parts.append(f"ENVELOPE {env}")

                elif item == "BODYSTRUCTURE":
                    bs = _build_bodystructure(folder_msg.message.raw)
                    response_parts.append(f"BODYSTRUCTURE {bs}")

                elif item == "BODY":
                    # BODY without brackets — same as BODYSTRUCTURE but non-extensible
                    bs = _build_bodystructure(folder_msg.message.raw)
                    response_parts.append(f"BODY {bs}")

                elif item.startswith("RFC822"):
                    # RFC822, RFC822.HEADER, RFC822.TEXT
                    part_resp, literal_data = _fetch_rfc822_variant(folder_msg, item)
                    if literal_data is not None:
                        raw_parts.append((part_resp, literal_data))
                    else:
                        response_parts.append(part_resp)

            # Build the complete FETCH response
            # Combine inline parts and literal parts
            if raw_parts:
                # Responses with literals need special formatting
                all_parts_str = " ".join(response_parts)
                for hdr, _data in raw_parts:
                    if all_parts_str:
                        all_parts_str += f" {hdr}"
                    else:
                        all_parts_str = hdr

                await session.send_untagged(f"{seq_num} FETCH ({all_parts_str}")
                # Send each literal
                for _, _data in raw_parts:
                    await session.send_raw(_data)
                await session.send_raw(b")\r\n")
            else:
                parts_str = " ".join(response_parts)
                await session.send_untagged(f"{seq_num} FETCH ({parts_str})")

        # Auto-set \Seen flag for non-PEEK body fetches
        if msgs_to_mark_seen and not session.selected.read_only:
            for fm in msgs_to_mark_seen:
                if "\\Seen" not in (fm.flags or []):
                    fm.flags = list(fm.flags or []) + ["\\Seen"]
            await db.commit()

    await session.send_tagged(tag, "OK", "FETCH completed")


async def handle_uid_fetch(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle UID FETCH variant."""
    await handle_fetch(session, tag, args, uid_mode=True)


# --- STORE ---


async def handle_store(
    session: ImapSession,
    tag: str,
    args: list[str | list],
    *,
    uid_mode: bool = False,
) -> None:
    """Handle STORE command.

    Format: tag STORE sequence-set +FLAGS (\\Seen)
    Variants: +FLAGS, -FLAGS, FLAGS, and .SILENT versions.
    """
    if session.selected is None:
        await session.send_tagged(tag, "NO", "No mailbox selected")
        return

    if session.selected.read_only:
        await session.send_tagged(tag, "NO", "Mailbox is READ-ONLY")
        return

    # RBAC check: mail:manage
    resource = f"mailbox:{session.selected.address}"
    if not session.check_permission("mail:manage", resource):
        await session.send_tagged(tag, "NO", "[NOPERM] Insufficient permissions")
        return

    if len(args) < 2:
        await session.send_tagged(tag, "BAD", "STORE requires sequence set, operation, and flags")
        return

    seq_str = str(args[0])
    operation, new_flags, silent = parse_store_flags(args[1:])

    async with session._session_factory() as db:
        stmt = (
            select(ImapFolderMessage)
            .where(ImapFolderMessage.folder_id == session.selected.folder_id)
            .order_by(ImapFolderMessage.uid.asc())
        )
        result = await db.execute(stmt)
        all_msgs = list(result.scalars().all())

        if not all_msgs:
            await session.send_tagged(tag, "OK", "STORE completed")
            return

        # Resolve targets
        if uid_mode:
            max_uid = max(m.uid for m in all_msgs)
            target_uids = set(expand_sequence_set(seq_str, max_uid))
            targets = [(seq + 1, m) for seq, m in enumerate(all_msgs) if m.uid in target_uids]
        else:
            max_seq = len(all_msgs)
            target_seqs = set(expand_sequence_set(seq_str, max_seq))
            targets = [(seq + 1, m) for seq, m in enumerate(all_msgs) if (seq + 1) in target_seqs]

        for seq_num, folder_msg in targets:
            current_flags = list(folder_msg.flags or [])

            if operation == "+FLAGS":
                for f in new_flags:
                    if f not in current_flags:
                        current_flags.append(f)
            elif operation == "-FLAGS":
                current_flags = [f for f in current_flags if f not in new_flags]
            elif operation == "FLAGS":
                current_flags = list(new_flags)

            folder_msg.flags = current_flags

            # Send FETCH response unless .SILENT
            if not silent:
                flags_str = " ".join(current_flags)
                await session.send_untagged(f"{seq_num} FETCH (FLAGS ({flags_str}))")

        await db.commit()

    await session.send_tagged(tag, "OK", "STORE completed")


async def handle_uid_store(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle UID STORE variant."""
    await handle_store(session, tag, args, uid_mode=True)


# --- COPY ---


async def handle_copy(
    session: ImapSession,
    tag: str,
    args: list[str | list],
    *,
    uid_mode: bool = False,
) -> None:
    """Handle COPY command.

    Copy messages to another folder. RBAC check on both source and target.
    Response includes COPYUID.
    """
    if session.selected is None:
        await session.send_tagged(tag, "NO", "No mailbox selected")
        return

    if len(args) < 2:
        await session.send_tagged(tag, "BAD", "COPY requires sequence set and target mailbox")
        return

    seq_str = str(args[0])
    target_path = str(args[1]).strip('"')

    # RBAC: check mail:manage on source
    source_resource = f"mailbox:{session.selected.address}"
    if not session.check_permission("mail:manage", source_resource):
        await session.send_tagged(tag, "NO", "[NOPERM] Insufficient permissions")
        return

    # Resolve target mailbox
    from imap_server.commands.mailbox import _resolve_mailbox_path

    target_mbox_id, target_folder_name, target_address = await _resolve_mailbox_path(
        session, target_path
    )

    if target_mbox_id is None:
        await session.send_tagged(tag, "NO", "[TRYCREATE] Target mailbox not found")
        return

    # RBAC: check mail:manage on target
    target_resource = f"mailbox:{target_address}"
    if not session.check_permission("mail:manage", target_resource):
        await session.send_tagged(tag, "NO", "[NOPERM] Insufficient permissions on target")
        return

    async with session._session_factory() as db:
        # Get source messages
        src_stmt = (
            select(ImapFolderMessage)
            .where(ImapFolderMessage.folder_id == session.selected.folder_id)
            .order_by(ImapFolderMessage.uid.asc())
        )
        result = await db.execute(src_stmt)
        all_msgs = list(result.scalars().all())

        if not all_msgs:
            await session.send_tagged(tag, "OK", "COPY completed")
            return

        # Resolve sequence set
        if uid_mode:
            max_uid = max(m.uid for m in all_msgs)
            target_uids_set = set(expand_sequence_set(seq_str, max_uid))
            targets = [m for m in all_msgs if m.uid in target_uids_set]
        else:
            max_seq = len(all_msgs)
            target_seqs = set(expand_sequence_set(seq_str, max_seq))
            targets = [m for seq, m in enumerate(all_msgs, 1) if seq in target_seqs]

        if not targets:
            await session.send_tagged(tag, "OK", "COPY completed")
            return

        # Get target folder
        target_folder_stmt = (
            select(ImapFolder)
            .where(ImapFolder.mailbox_id == target_mbox_id)
            .where(ImapFolder.name == target_folder_name)
        )
        target_result = await db.execute(target_folder_stmt)
        target_folder = target_result.scalar_one_or_none()

        if target_folder is None:
            await session.send_tagged(tag, "NO", "[TRYCREATE] Target folder not found")
            return

        # Copy messages
        src_uids: list[int] = []
        dest_uids: list[int] = []

        for src_msg in targets:
            new_uid = target_folder.uid_next
            target_folder.uid_next += 1
            target_folder.message_count += 1

            new_fm = ImapFolderMessage(
                folder_id=target_folder.id,
                message_id=src_msg.message_id,
                uid=new_uid,
                flags=list(src_msg.flags or []),
                internal_date=src_msg.internal_date,
            )
            db.add(new_fm)

            src_uids.append(src_msg.uid)
            dest_uids.append(new_uid)

        await db.commit()

        src_uid_str = ",".join(str(u) for u in src_uids)
        dest_uid_str = ",".join(str(u) for u in dest_uids)

    await session.send_tagged(
        tag,
        "OK",
        f"[COPYUID {target_folder.uid_validity} {src_uid_str} {dest_uid_str}] COPY completed",
    )


async def handle_uid_copy(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle UID COPY variant."""
    await handle_copy(session, tag, args, uid_mode=True)


# --- MOVE ---


async def handle_move(
    session: ImapSession,
    tag: str,
    args: list[str | list],
    *,
    uid_mode: bool = False,
) -> None:
    """Handle MOVE command per RFC 6851.

    Atomic move: copies to target, removes from source.
    Does NOT set \\Deleted flag. Sends EXPUNGE responses.
    """
    if session.selected is None:
        await session.send_tagged(tag, "NO", "No mailbox selected")
        return

    if session.selected.read_only:
        await session.send_tagged(tag, "NO", "Mailbox is READ-ONLY")
        return

    if len(args) < 2:
        await session.send_tagged(tag, "BAD", "MOVE requires sequence set and target mailbox")
        return

    seq_str = str(args[0])
    target_path = str(args[1]).strip('"')

    # RBAC on both source and target
    source_resource = f"mailbox:{session.selected.address}"
    if not session.check_permission("mail:manage", source_resource):
        await session.send_tagged(tag, "NO", "[NOPERM] Insufficient permissions")
        return

    from imap_server.commands.mailbox import _resolve_mailbox_path

    target_mbox_id, target_folder_name, target_address = await _resolve_mailbox_path(
        session, target_path
    )

    if target_mbox_id is None:
        await session.send_tagged(tag, "NO", "[TRYCREATE] Target mailbox not found")
        return

    target_resource = f"mailbox:{target_address}"
    if not session.check_permission("mail:manage", target_resource):
        await session.send_tagged(tag, "NO", "[NOPERM] Insufficient permissions on target")
        return

    async with session._session_factory() as db:
        # Get source messages
        src_stmt = (
            select(ImapFolderMessage)
            .where(ImapFolderMessage.folder_id == session.selected.folder_id)
            .order_by(ImapFolderMessage.uid.asc())
        )
        result = await db.execute(src_stmt)
        all_msgs = list(result.scalars().all())

        if not all_msgs:
            await session.send_tagged(tag, "OK", "MOVE completed")
            return

        if uid_mode:
            max_uid = max(m.uid for m in all_msgs)
            target_uids_set = set(expand_sequence_set(seq_str, max_uid))
            targets_with_seq = [
                (seq + 1, m) for seq, m in enumerate(all_msgs) if m.uid in target_uids_set
            ]
        else:
            max_seq = len(all_msgs)
            target_seqs = set(expand_sequence_set(seq_str, max_seq))
            targets_with_seq = [
                (seq + 1, m) for seq, m in enumerate(all_msgs) if (seq + 1) in target_seqs
            ]

        if not targets_with_seq:
            await session.send_tagged(tag, "OK", "MOVE completed")
            return

        # Get target folder
        target_folder_stmt = (
            select(ImapFolder)
            .where(ImapFolder.mailbox_id == target_mbox_id)
            .where(ImapFolder.name == target_folder_name)
        )
        target_result = await db.execute(target_folder_stmt)
        target_folder = target_result.scalar_one_or_none()

        if target_folder is None:
            await session.send_tagged(tag, "NO", "[TRYCREATE] Target folder not found")
            return

        # Copy to target and track UIDs
        src_uids: list[int] = []
        dest_uids: list[int] = []

        for _, src_msg in targets_with_seq:
            new_uid = target_folder.uid_next
            target_folder.uid_next += 1
            target_folder.message_count += 1

            new_fm = ImapFolderMessage(
                folder_id=target_folder.id,
                message_id=src_msg.message_id,
                uid=new_uid,
                flags=list(src_msg.flags or []),
                internal_date=src_msg.internal_date,
            )
            db.add(new_fm)

            src_uids.append(src_msg.uid)
            dest_uids.append(new_uid)

        # Remove from source (no \Deleted flag — RFC 6851)
        # Update source folder counter
        source_folder_stmt = select(ImapFolder).where(ImapFolder.id == session.selected.folder_id)
        source_folder_result = await db.execute(source_folder_stmt)
        source_folder = source_folder_result.scalar_one_or_none()

        for _, src_msg in targets_with_seq:
            await db.delete(src_msg)

        if source_folder:
            source_folder.message_count = max(
                0, source_folder.message_count - len(targets_with_seq)
            )

        await db.commit()

        # Send EXPUNGE responses in decreasing order
        seq_nums = [seq for seq, _ in targets_with_seq]
        for seq_num in sorted(seq_nums, reverse=True):
            await session.send_untagged(f"{seq_num} EXPUNGE")

        # Update session state
        session.selected.message_count = max(
            0, session.selected.message_count - len(targets_with_seq)
        )

        src_uid_str = ",".join(str(u) for u in src_uids)
        dest_uid_str = ",".join(str(u) for u in dest_uids)

    await session.send_tagged(
        tag,
        "OK",
        f"[COPYUID {target_folder.uid_validity} {src_uid_str} {dest_uid_str}] MOVE completed",
    )


async def handle_uid_move(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle UID MOVE variant."""
    await handle_move(session, tag, args, uid_mode=True)


# --- EXPUNGE ---


async def handle_expunge(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle EXPUNGE command.

    Remove messages with \\Deleted flag. RBAC check: mail:manage.
    Sequence numbers reported in decreasing order.
    """
    if session.selected is None:
        await session.send_tagged(tag, "NO", "No mailbox selected")
        return

    if session.selected.read_only:
        await session.send_tagged(tag, "NO", "Mailbox is READ-ONLY")
        return

    resource = f"mailbox:{session.selected.address}"
    if not session.check_permission("mail:manage", resource):
        await session.send_tagged(tag, "NO", "[NOPERM] Insufficient permissions")
        return

    from imap_server.commands.mailbox import _expunge_deleted

    await _expunge_deleted(session, silent=False)
    await session.send_tagged(tag, "OK", "EXPUNGE completed")


async def handle_uid_expunge(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle UID EXPUNGE command per RFC 4315 (UIDPLUS).

    Only expunge messages with the specified UIDs that have \\Deleted flag.
    Other \\Deleted messages are left untouched.
    """
    if session.selected is None:
        await session.send_tagged(tag, "NO", "No mailbox selected")
        return

    if session.selected.read_only:
        await session.send_tagged(tag, "NO", "Mailbox is READ-ONLY")
        return

    resource = f"mailbox:{session.selected.address}"
    if not session.check_permission("mail:manage", resource):
        await session.send_tagged(tag, "NO", "[NOPERM] Insufficient permissions")
        return

    if not args:
        await session.send_tagged(tag, "BAD", "UID EXPUNGE requires UID set")
        return

    uid_set_str = str(args[0])

    async with session._session_factory() as db:
        stmt = (
            select(ImapFolderMessage)
            .where(ImapFolderMessage.folder_id == session.selected.folder_id)
            .order_by(ImapFolderMessage.uid.asc())
        )
        result = await db.execute(stmt)
        all_msgs = list(result.scalars().all())

        if not all_msgs:
            await session.send_tagged(tag, "OK", "UID EXPUNGE completed")
            return

        max_uid = max(m.uid for m in all_msgs)
        target_uids = set(expand_sequence_set(uid_set_str, max_uid))

        # Find messages that are both in the UID set AND have \Deleted
        to_expunge: list[tuple[int, ImapFolderMessage]] = []
        for seq, msg in enumerate(all_msgs, 1):
            if msg.uid in target_uids and "\\Deleted" in (msg.flags or []):
                to_expunge.append((seq, msg))

        # Delete in reverse order
        to_expunge.reverse()

        for seq_num, msg in to_expunge:
            await db.delete(msg)
            await session.send_untagged(f"{seq_num} EXPUNGE")

        if to_expunge:
            folder_stmt = select(ImapFolder).where(ImapFolder.id == session.selected.folder_id)
            folder_result = await db.execute(folder_stmt)
            folder = folder_result.scalar_one_or_none()
            if folder:
                folder.message_count = max(0, folder.message_count - len(to_expunge))

            await db.commit()

            session.selected.message_count = max(
                0, session.selected.message_count - len(to_expunge)
            )

    await session.send_tagged(tag, "OK", "UID EXPUNGE completed")


# --- FETCH helpers ---


async def _fetch_body_section(
    folder_msg: ImapFolderMessage,
    section: BodySection,
) -> tuple[str, bytes | None]:
    """Fetch a BODY[section] or BODY.PEEK[section] item.

    Returns (response_header, literal_data).
    If literal_data is not None, it must be sent after the header.
    """
    raw = folder_msg.message.raw
    msg = email.message_from_bytes(raw, policy=email.policy.compat32)

    peek_str = "BODY.PEEK" if section.peek else "BODY"
    section_str = section.section

    if section.section_type == "HEADER":
        data = _get_headers(msg, section.part_number)
    elif section.section_type == "TEXT":
        data = _get_text(msg, section.part_number)
    elif section.section_type == "HEADER.FIELDS":
        data = _get_header_fields(msg, section.header_fields, section.part_number)
    elif section.section_type == "HEADER.FIELDS.NOT":
        data = _get_header_fields_not(msg, section.header_fields, section.part_number)
    elif section.section_type == "MIME":
        data = _get_mime_headers(msg, section.part_number)
    elif section.part_number and not section.section_type:
        data = _get_part(msg, section.part_number)
    else:
        # Full message
        data = raw

    if section.partial:
        start, length = section.partial
        data = data[start : start + length]

    # Format: BODY[section] {literal-size}\r\nliteral-data
    if section_str:
        header = f"{peek_str}[{section_str}] {{{len(data)}}}\r\n"
    else:
        header = f"{peek_str}[] {{{len(data)}}}\r\n"

    return header, data


def _get_headers(msg: email.message.Message, part_number: str = "") -> bytes:
    """Get all headers of a message or MIME part."""
    target = _get_mime_part(msg, part_number) if part_number else msg
    if target is None:
        return b""
    # Get headers as bytes
    header_text = ""
    for key, value in target.items():
        header_text += f"{key}: {value}\r\n"
    header_text += "\r\n"
    return header_text.encode("utf-8", errors="replace")


def _get_text(msg: email.message.Message, part_number: str = "") -> bytes:
    """Get the body text (everything after headers) of a message or MIME part."""
    target = _get_mime_part(msg, part_number) if part_number else msg
    if target is None:
        return b""
    payload = target.get_payload(decode=False)
    if isinstance(payload, bytes):
        return payload
    if isinstance(payload, str):
        return payload.encode("utf-8", errors="replace")
    return b""


def _get_header_fields(
    msg: email.message.Message,
    fields: list[str],
    part_number: str = "",
) -> bytes:
    """Get only specified header fields."""
    target = _get_mime_part(msg, part_number) if part_number else msg
    if target is None:
        return b"\r\n"
    result = ""
    for field_name in fields:
        values = target.get_all(field_name)
        if values:
            for val in values:
                result += f"{field_name}: {val}\r\n"
    result += "\r\n"
    return result.encode("utf-8", errors="replace")


def _get_header_fields_not(
    msg: email.message.Message,
    exclude_fields: list[str],
    part_number: str = "",
) -> bytes:
    """Get all header fields except the specified ones."""
    target = _get_mime_part(msg, part_number) if part_number else msg
    if target is None:
        return b"\r\n"
    exclude_lower = {f.lower() for f in exclude_fields}
    result = ""
    for key, value in target.items():
        if key.lower() not in exclude_lower:
            result += f"{key}: {value}\r\n"
    result += "\r\n"
    return result.encode("utf-8", errors="replace")


def _get_mime_headers(msg: email.message.Message, part_number: str) -> bytes:
    """Get MIME headers of a specific part."""
    part = _get_mime_part(msg, part_number)
    if part is None:
        return b""
    result = ""
    for key, value in part.items():
        result += f"{key}: {value}\r\n"
    result += "\r\n"
    return result.encode("utf-8", errors="replace")


def _get_part(msg: email.message.Message, part_number: str) -> bytes:
    """Get the content of a specific MIME part by number (e.g., '1', '1.2')."""
    part = _get_mime_part(msg, part_number)
    if part is None:
        return b""
    raw_payload: bytes | None = part.get_payload(decode=True)  # type: ignore[assignment]
    if raw_payload is None:
        fallback = part.get_payload(decode=False)
        if isinstance(fallback, str):
            return fallback.encode("utf-8", errors="replace")
        if isinstance(fallback, bytes):
            return fallback
        return b""
    return raw_payload


def _get_mime_part(
    msg: email.message.Message,
    part_number: str,
) -> email.message.Message | None:
    """Navigate to a specific MIME part by number string like '1.2.3'."""
    if not part_number:
        return msg

    parts = [int(p) for p in part_number.split(".")]
    current = msg

    for part_idx in parts:
        if not isinstance(current, email.message.Message):
            return None
        if current.is_multipart():
            sub_parts = current.get_payload()
            if isinstance(sub_parts, list) and 0 < part_idx <= len(sub_parts):
                current = sub_parts[part_idx - 1]  # type: ignore[assignment]  # list of Messages
            else:
                return None
        elif part_idx == 1:
            # For non-multipart, part 1 is the message itself
            continue
        else:
            return None

    if isinstance(current, email.message.Message):
        return current
    return None


def _fetch_rfc822_variant(
    folder_msg: ImapFolderMessage,
    item: str,
) -> tuple[str, bytes | None]:
    """Handle RFC822, RFC822.HEADER, RFC822.TEXT items."""
    raw = folder_msg.message.raw
    msg = email.message_from_bytes(raw, policy=email.policy.compat32)

    if item == "RFC822.HEADER":
        data = _get_headers(msg)
        return f"RFC822.HEADER {{{len(data)}}}\r\n", data
    elif item == "RFC822.TEXT":
        data = _get_text(msg)
        return f"RFC822.TEXT {{{len(data)}}}\r\n", data
    else:
        # RFC822 — full message
        return f"RFC822 {{{len(raw)}}}\r\n", raw


def _build_envelope(raw: bytes) -> str:
    """Build an ENVELOPE response from raw message bytes.

    ENVELOPE: (date subject from sender reply-to to cc bcc in-reply-to message-id)
    """
    msg = email.message_from_bytes(raw, policy=email.policy.compat32)

    date = format_nstring(msg.get("Date"))
    subject = format_nstring(msg.get("Subject"))
    from_addr = _format_address_list(msg.get_all("From"))
    sender = _format_address_list(msg.get_all("Sender")) or from_addr
    reply_to = _format_address_list(msg.get_all("Reply-To")) or from_addr
    to_addr = _format_address_list(msg.get_all("To"))
    cc_addr = _format_address_list(msg.get_all("Cc"))
    bcc_addr = _format_address_list(msg.get_all("Bcc"))
    in_reply_to = format_nstring(msg.get("In-Reply-To"))
    message_id = format_nstring(msg.get("Message-ID"))

    return (
        f"({date} {subject} {from_addr} {sender} {reply_to} "
        f"{to_addr} {cc_addr} {bcc_addr} {in_reply_to} {message_id})"
    )


def _format_address_list(addrs: list[str] | None) -> str:
    """Format an address list for ENVELOPE response.

    Each address: (personal-name NIL mailbox-name host-name)
    """
    if not addrs:
        return "NIL"

    result_parts: list[str] = []
    for addr_str in addrs:
        parsed = email.utils.getaddresses([addr_str])
        for display_name, email_addr in parsed:
            if "@" in email_addr:
                mailbox, host = email_addr.rsplit("@", 1)
            else:
                mailbox = email_addr
                host = ""

            name = format_nstring(display_name if display_name else None)
            mbox = format_nstring(mailbox if mailbox else None)
            hst = format_nstring(host if host else None)
            result_parts.append(f"({name} NIL {mbox} {hst})")

    if not result_parts:
        return "NIL"
    return "(" + "".join(result_parts) + ")"


def _build_bodystructure(raw: bytes) -> str:
    """Build a BODYSTRUCTURE response from raw message bytes.

    For single-part: (type subtype params NIL NIL encoding size [lines] NIL NIL NIL NIL)
    For multipart:   ((part1)(part2) subtype params NIL NIL)
    """
    msg = email.message_from_bytes(raw, policy=email.policy.compat32)
    return _bodystructure_part(msg)


def _bodystructure_part(msg: email.message.Message) -> str:
    """Build BODYSTRUCTURE for a single message part."""
    _content_type = msg.get_content_type()
    maintype = msg.get_content_maintype() or "text"
    subtype = msg.get_content_subtype() or "plain"

    if msg.is_multipart():
        # Multipart: concatenate sub-parts then subtype
        sub_parts = msg.get_payload()
        if isinstance(sub_parts, list):
            part_strs = "".join(
                _bodystructure_part(p)  # type: ignore[arg-type]  # list of Message
                for p in sub_parts
                if isinstance(p, email.message.Message)
            )
        else:
            part_strs = ""

        sub = format_nstring(subtype.upper())
        # Params
        params = _format_params(msg)
        return f"({part_strs} {sub} {params} NIL NIL)"

    # Single part
    main = format_nstring(maintype.upper())
    sub = format_nstring(subtype.upper())

    # Parameters
    params = _format_params(msg)

    # Content-ID
    content_id = format_nstring(msg.get("Content-ID"))

    # Content-Description
    content_desc = format_nstring(msg.get("Content-Description"))

    # Content-Transfer-Encoding
    encoding = format_nstring((msg.get("Content-Transfer-Encoding") or "7BIT").upper())

    # Size
    payload = msg.get_payload(decode=False)
    if isinstance(payload, bytes):
        size = len(payload)
    elif isinstance(payload, str):
        size = len(payload.encode("utf-8", errors="replace"))
    else:
        size = 0

    # Lines (for text types)
    if maintype == "text":
        if isinstance(payload, str):
            lines = payload.count("\n")
        elif isinstance(payload, bytes):
            lines = payload.count(b"\n")
        else:
            lines = 0
        return (
            f"({main} {sub} {params} {content_id} {content_desc} "
            f"{encoding} {size} {lines} NIL NIL NIL NIL)"
        )

    return f"({main} {sub} {params} {content_id} {content_desc} {encoding} {size} NIL NIL NIL NIL)"


def _format_params(msg: email.message.Message) -> str:
    """Format Content-Type parameters for BODYSTRUCTURE."""
    params = msg.get_params()
    if not params or len(params) <= 1:
        return "NIL"

    # Skip the first param (content-type itself)
    param_parts: list[str] = []
    for key, value in params[1:]:
        param_parts.append(f'"{key}" "{value}"')

    return "(" + " ".join(param_parts) + ")"


def _format_imap_datetime(dt: datetime | None) -> str:
    """Format datetime for IMAP INTERNALDATE: DD-Mon-YYYY HH:MM:SS +ZZZZ."""
    if dt is None:
        dt = datetime.now(UTC)

    months = [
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

    # Ensure timezone-aware
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)

    offset = dt.strftime("%z")
    if not offset:
        offset = "+0000"

    return (
        f"{dt.day:02d}-{months[dt.month - 1]}-{dt.year} "
        f"{dt.hour:02d}:{dt.minute:02d}:{dt.second:02d} {offset}"
    )


def get_message_commands() -> dict[str, Any]:
    """Return the command dispatch table for message commands."""
    return {
        "FETCH": handle_fetch,
        "STORE": handle_store,
        "COPY": handle_copy,
        "MOVE": handle_move,
        "EXPUNGE": handle_expunge,
        # UID variants
        "UID_FETCH": handle_uid_fetch,
        "UID_STORE": handle_uid_store,
        "UID_COPY": handle_uid_copy,
        "UID_MOVE": handle_uid_move,
        "UID_EXPUNGE": handle_uid_expunge,
    }
