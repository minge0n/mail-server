"""IMAP SEARCH command — full implementation with all basic search keys.

Supports flag-based, header-based, date-based, size-based, and composite
(NOT, OR, AND/parentheses) search criteria per RFC 3501 Section 6.4.4.
Returns ESEARCH format when IMAP4rev2 is enabled.
"""

from __future__ import annotations

import email
import email.message
import email.policy
import email.utils
import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from imap_server.parser import expand_sequence_set, parse_date
from mail_common.models.message import ImapFolderMessage

if TYPE_CHECKING:
    from imap_server.session import ImapSession

logger = logging.getLogger(__name__)


async def handle_search(
    session: ImapSession,
    tag: str,
    args: list[str | list],
    *,
    uid_mode: bool = False,
) -> None:
    """Handle SEARCH command.

    Format: tag SEARCH search-criteria
    UID variant: tag UID SEARCH search-criteria
    """
    if session.selected is None:
        await session.send_tagged(tag, "NO", "No mailbox selected")
        return

    if not args:
        await session.send_tagged(tag, "BAD", "SEARCH requires criteria")
        return

    # Flatten args into a simple token list for recursive parsing
    tokens = _flatten_args(args)

    async with session._session_factory() as db:
        # Load all messages with their content
        stmt = (
            select(ImapFolderMessage)
            .options(selectinload(ImapFolderMessage.message))
            .where(ImapFolderMessage.folder_id == session.selected.folder_id)
            .order_by(ImapFolderMessage.uid.asc())
        )
        result = await db.execute(stmt)
        all_msgs = list(result.scalars().all())

    if not all_msgs:
        if session.imap4rev2_enabled:
            await session.send_untagged("ESEARCH")
        else:
            await session.send_untagged("SEARCH")
        await session.send_tagged(tag, "OK", "SEARCH completed")
        return

    # Evaluate search criteria against each message
    matching: list[int] = []  # sequence numbers (1-based)

    for seq_num, folder_msg in enumerate(all_msgs, 1):
        parsed_msg = _parse_message(folder_msg)
        ctx = SearchContext(
            seq_num=seq_num,
            folder_msg=folder_msg,
            parsed_msg=parsed_msg,
            all_msgs=all_msgs,
            imap4rev2=session.imap4rev2_enabled,
        )
        token_iter = iter(tokens)
        if _evaluate_criteria(ctx, token_iter):
            matching.append(seq_num)

    # Format response
    # Convert sequence numbers to UIDs if in UID mode
    result_nums = [all_msgs[seq - 1].uid for seq in matching] if uid_mode else matching

    if session.imap4rev2_enabled:
        # ESEARCH format
        if result_nums:
            nums_str = ",".join(str(n) for n in result_nums)
            tag_indicator = f'(TAG "{tag}")'
            uid_indicator = " UID" if uid_mode else ""
            await session.send_untagged(f"ESEARCH {tag_indicator}{uid_indicator} ALL {nums_str}")
        else:
            await session.send_untagged("ESEARCH")
    else:
        if result_nums:
            nums_str = " ".join(str(n) for n in result_nums)
            await session.send_untagged(f"SEARCH {nums_str}")
        else:
            await session.send_untagged("SEARCH")

    await session.send_tagged(tag, "OK", "SEARCH completed")


async def handle_uid_search(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle UID SEARCH variant."""
    await handle_search(session, tag, args, uid_mode=True)


class SearchContext:
    """Context for evaluating search criteria against a single message."""

    def __init__(
        self,
        seq_num: int,
        folder_msg: ImapFolderMessage,
        parsed_msg: email.message.Message,
        all_msgs: list[ImapFolderMessage],
        imap4rev2: bool = False,
    ) -> None:
        self.seq_num = seq_num
        self.folder_msg = folder_msg
        self.parsed_msg = parsed_msg
        self.all_msgs = all_msgs
        self.imap4rev2 = imap4rev2
        self.flags = set(folder_msg.flags or [])
        self.uid = folder_msg.uid
        self.size = folder_msg.message.size
        self.internal_date = folder_msg.internal_date


def _flatten_args(args: list[str | list]) -> list[str]:
    """Flatten nested args into a flat list of string tokens."""
    result: list[str] = []
    for a in args:
        if isinstance(a, list):
            result.extend(_flatten_args(a))
        else:
            result.append(str(a))
    return result


def _evaluate_criteria(ctx: SearchContext, tokens: Any) -> bool:
    """Evaluate IMAP search criteria recursively.

    Multiple criteria are ANDed together (implicit AND per RFC 3501).
    """
    # Collect multiple criteria results for AND
    results: list[bool] = []

    while True:
        try:
            token = next(tokens)
        except StopIteration:
            break

        token_upper = token.upper()

        # End of a group
        if token == ")":
            break

        # Parenthesized group
        if token == "(":
            results.append(_evaluate_criteria(ctx, tokens))
            continue

        # --- Flag-based keys ---
        if token_upper == "ALL":
            results.append(True)
        elif token_upper == "ANSWERED":
            results.append("\\Answered" in ctx.flags)
        elif token_upper == "DELETED":
            results.append("\\Deleted" in ctx.flags)
        elif token_upper == "DRAFT":
            results.append("\\Draft" in ctx.flags)
        elif token_upper == "FLAGGED":
            results.append("\\Flagged" in ctx.flags)
        elif token_upper == "SEEN":
            results.append("\\Seen" in ctx.flags)
        elif token_upper == "UNANSWERED":
            results.append("\\Answered" not in ctx.flags)
        elif token_upper == "UNDELETED":
            results.append("\\Deleted" not in ctx.flags)
        elif token_upper == "UNDRAFT":
            results.append("\\Draft" not in ctx.flags)
        elif token_upper == "UNFLAGGED":
            results.append("\\Flagged" not in ctx.flags)
        elif token_upper == "UNSEEN":
            results.append("\\Seen" not in ctx.flags)

        # --- Recent-based (IMAP4rev1 only) ---
        elif token_upper == "RECENT":
            if ctx.imap4rev2:
                results.append(False)  # No \Recent in rev2
            else:
                results.append("\\Recent" in ctx.flags)
        elif token_upper == "NEW":
            if ctx.imap4rev2:
                results.append(False)
            else:
                results.append("\\Recent" in ctx.flags and "\\Seen" not in ctx.flags)
        elif token_upper == "OLD":
            if ctx.imap4rev2:
                results.append(True)  # All messages are "old" in rev2
            else:
                results.append("\\Recent" not in ctx.flags)

        # --- NOT ---
        elif token_upper == "NOT":
            sub_result = _evaluate_single(ctx, tokens)
            results.append(not sub_result)

        # --- OR ---
        elif token_upper == "OR":
            left = _evaluate_single(ctx, tokens)
            right = _evaluate_single(ctx, tokens)
            results.append(left or right)

        # --- Header-based ---
        elif token_upper == "FROM":
            value = next(tokens, "").strip('"')
            from_header = ctx.parsed_msg.get("From", "")
            results.append(value.lower() in from_header.lower())
        elif token_upper == "TO":
            value = next(tokens, "").strip('"')
            to_header = ctx.parsed_msg.get("To", "")
            results.append(value.lower() in to_header.lower())
        elif token_upper == "SUBJECT":
            value = next(tokens, "").strip('"')
            subject = ctx.parsed_msg.get("Subject", "")
            results.append(value.lower() in subject.lower())
        elif token_upper == "CC":
            value = next(tokens, "").strip('"')
            cc_header = ctx.parsed_msg.get("Cc", "")
            results.append(value.lower() in cc_header.lower())
        elif token_upper == "BCC":
            value = next(tokens, "").strip('"')
            bcc_header = ctx.parsed_msg.get("Bcc", "")
            results.append(value.lower() in bcc_header.lower())
        elif token_upper == "HEADER":
            field = next(tokens, "").strip('"')
            value = next(tokens, "").strip('"')
            header_val = ctx.parsed_msg.get(field, "")
            results.append(value.lower() in header_val.lower())
        elif token_upper == "BODY":
            value = next(tokens, "").strip('"')
            body = _get_body_text(ctx.parsed_msg)
            results.append(value.lower() in body.lower())
        elif token_upper == "TEXT":
            value = next(tokens, "").strip('"')
            # TEXT searches both headers and body
            full_text = _get_full_text(ctx.parsed_msg, ctx.folder_msg.message.raw)
            results.append(value.lower() in full_text.lower())

        # --- Date-based ---
        elif token_upper == "BEFORE":
            date_str = next(tokens, "").strip('"')
            results.append(_compare_date(ctx.internal_date, date_str, "before"))
        elif token_upper == "SINCE":
            date_str = next(tokens, "").strip('"')
            results.append(_compare_date(ctx.internal_date, date_str, "since"))
        elif token_upper == "ON":
            date_str = next(tokens, "").strip('"')
            results.append(_compare_date(ctx.internal_date, date_str, "on"))
        elif token_upper == "SENTBEFORE":
            date_str = next(tokens, "").strip('"')
            sent_date = _get_sent_date(ctx.parsed_msg)
            results.append(_compare_date(sent_date, date_str, "before"))
        elif token_upper == "SENTSINCE":
            date_str = next(tokens, "").strip('"')
            sent_date = _get_sent_date(ctx.parsed_msg)
            results.append(_compare_date(sent_date, date_str, "since"))
        elif token_upper == "SENTON":
            date_str = next(tokens, "").strip('"')
            sent_date = _get_sent_date(ctx.parsed_msg)
            results.append(_compare_date(sent_date, date_str, "on"))

        # --- Size-based ---
        elif token_upper == "LARGER":
            size_str = next(tokens, "0")
            results.append(ctx.size > int(size_str))
        elif token_upper == "SMALLER":
            size_str = next(tokens, "0")
            results.append(ctx.size < int(size_str))

        # --- UID ---
        elif token_upper == "UID":
            uid_set = next(tokens, "")
            max_uid = max(m.uid for m in ctx.all_msgs) if ctx.all_msgs else 0
            target_uids = set(expand_sequence_set(uid_set, max_uid))
            results.append(ctx.uid in target_uids)

        # --- Keyword / Unkeyword ---
        elif token_upper == "KEYWORD":
            keyword = next(tokens, "")
            results.append(keyword in ctx.flags)
        elif token_upper == "UNKEYWORD":
            keyword = next(tokens, "")
            results.append(keyword not in ctx.flags)

        # --- Sequence number (bare number or range treated as UID set with seq) ---
        else:
            # Try to interpret as a sequence set
            try:
                max_seq = len(ctx.all_msgs)
                target_seqs = set(expand_sequence_set(token, max_seq))
                results.append(ctx.seq_num in target_seqs)
            except (ValueError, IndexError):
                # Unknown key — ignore
                logger.warning("Unknown search key: %s", token)
                results.append(True)

    # All criteria must match (implicit AND)
    return all(results) if results else True


def _evaluate_single(ctx: SearchContext, tokens: Any) -> bool:
    """Evaluate a single search criterion (used after NOT or OR)."""
    try:
        token = next(tokens)
    except StopIteration:
        return True

    # Re-use the criteria evaluator but for just one criterion
    if token == "(":
        return _evaluate_criteria(ctx, tokens)

    # Create a single-token iterator
    class SingleTokenIter:
        def __init__(self, first: str, rest: Any) -> None:
            self._first = first
            self._rest = rest
            self._returned_first = False

        def __next__(self) -> str:
            if not self._returned_first:
                self._returned_first = True
                return self._first
            return next(self._rest)

    single = SingleTokenIter(token, tokens)
    return _evaluate_criteria(ctx, single)


def _parse_message(folder_msg: ImapFolderMessage) -> email.message.Message:
    """Parse raw message bytes into an email.message.Message."""
    return email.message_from_bytes(folder_msg.message.raw, policy=email.policy.compat32)


def _get_body_text(msg: email.message.Message) -> str:
    """Extract body text from a parsed message."""
    if msg.is_multipart():
        text_parts: list[str] = []
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                raw: bytes | None = part.get_payload(decode=True)  # type: ignore[assignment]
                if raw:
                    charset = part.get_content_charset() or "utf-8"
                    try:
                        text_parts.append(raw.decode(charset, errors="replace"))
                    except (LookupError, UnicodeDecodeError):
                        text_parts.append(raw.decode("utf-8", errors="replace"))
        return "\n".join(text_parts)

    raw_payload: bytes | None = msg.get_payload(decode=True)  # type: ignore[assignment]
    if raw_payload:
        charset = msg.get_content_charset() or "utf-8"
        try:
            return raw_payload.decode(charset, errors="replace")
        except (LookupError, UnicodeDecodeError):
            return raw_payload.decode("utf-8", errors="replace")
    return ""


def _get_full_text(msg: email.message.Message, raw: bytes) -> str:
    """Get full text (headers + body) for TEXT search."""
    return raw.decode("utf-8", errors="replace")


def _compare_date(
    msg_date: datetime | None,
    date_str: str,
    op: str,
) -> bool:
    """Compare a message date against a search date.

    Args:
        msg_date: The message's internal date.
        date_str: The search date string (DD-Mon-YYYY).
        op: 'before', 'since', or 'on'.
    """
    if msg_date is None:
        return False

    parsed = parse_date(date_str)
    if parsed is None:
        return False

    # Parse the ISO date
    try:
        year, month, day = parsed.split("-")
        from datetime import date as date_cls

        search_date = date_cls(int(year), int(month), int(day))
    except (ValueError, TypeError):
        return False

    msg_d = msg_date.date() if hasattr(msg_date, "date") else msg_date

    comparisons: dict[str, bool] = {
        "before": msg_d < search_date,
        "since": msg_d >= search_date,
        "on": msg_d == search_date,
    }
    return comparisons.get(op, False)


def _get_sent_date(msg: email.message.Message) -> datetime | None:
    """Get the Date header as a datetime."""
    date_str = msg.get("Date")
    if not date_str:
        return None
    try:
        return email.utils.parsedate_to_datetime(date_str)
    except (ValueError, TypeError):
        return None


def get_search_commands() -> dict[str, Any]:
    """Return the command dispatch table for search commands."""
    return {
        "SEARCH": handle_search,
        "UID_SEARCH": handle_uid_search,
    }
