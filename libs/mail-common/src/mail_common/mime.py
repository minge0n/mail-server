"""MIME parsing and generation utilities (RFC 2045-2049, RFC 2047).

Provides:
- parse_message(): Parse raw email bytes into structured parts.
- decode_header_value() / encode_header_value(): RFC 2047 encoded-word handling.
- generate_bodystructure(): IMAP BODYSTRUCTURE response string.
- get_mime_part(): Extract a specific MIME part by section number.
"""

import base64
import logging
import quopri
from dataclasses import dataclass, field
from email import policy as email_policy
from email.header import decode_header as stdlib_decode_header
from email.header import make_header
from email.parser import BytesParser

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class MimePart:
    """A single MIME part extracted from an email message."""

    content_type: str
    filename: str | None = None
    content: bytes = b""
    size: int = 0
    is_inline: bool = False
    content_id: str | None = None


@dataclass
class ParsedMessage:
    """Result of parsing a raw email message."""

    text_body: str | None = None
    html_body: str | None = None
    attachments: list[MimePart] = field(default_factory=list)
    inline_parts: list[MimePart] = field(default_factory=list)


# ---------------------------------------------------------------------------
# RFC 2047 encoded-word handling
# ---------------------------------------------------------------------------


def decode_header_value(value: str) -> str:
    """Decode an RFC 2047 encoded header value.

    Handles =?charset?encoding?text?= format (both B and Q encodings).
    Returns the decoded unicode string.

    Args:
        value: Raw header value that may contain encoded-word sequences.

    Returns:
        Decoded unicode string.
    """
    if not value:
        return ""
    try:
        decoded_parts = stdlib_decode_header(value)
        return str(make_header(decoded_parts))
    except Exception:
        # Fallback: return as-is if decoding fails
        logger.debug("Failed to decode header value: %r", value)
        return value


def encode_header_value(value: str) -> str:
    """Encode a string with non-ASCII characters to RFC 2047 =?UTF-8?B?...?= format.

    If the value contains only ASCII characters, it is returned unchanged.

    Args:
        value: Unicode string to encode.

    Returns:
        RFC 2047 encoded string or original if all ASCII.
    """
    if not value:
        return ""
    try:
        value.encode("ascii")
        return value  # All ASCII, no encoding needed
    except UnicodeEncodeError:
        encoded = base64.b64encode(value.encode("utf-8")).decode("ascii")
        return f"=?UTF-8?B?{encoded}?="


# ---------------------------------------------------------------------------
# Message parsing
# ---------------------------------------------------------------------------


def _decode_payload(part) -> bytes:  # type: ignore[no-untyped-def]
    """Decode a MIME part payload handling various Content-Transfer-Encodings.

    Handles: base64, quoted-printable, 7bit, 8bit, binary.
    """
    payload = part.get_payload(decode=True)
    if payload is not None:
        return payload

    # Fallback: manual decoding for edge cases
    raw_payload = part.get_payload()
    if isinstance(raw_payload, bytes):
        return raw_payload
    if isinstance(raw_payload, str):
        encoding = (part.get("Content-Transfer-Encoding") or "7bit").lower().strip()
        if encoding == "base64":
            try:
                return base64.b64decode(raw_payload)
            except Exception:
                return raw_payload.encode("utf-8", errors="replace")
        elif encoding == "quoted-printable":
            return quopri.decodestring(raw_payload.encode("ascii", errors="replace"))
        else:
            return raw_payload.encode("utf-8", errors="replace")
    return b""


def _decode_text(payload: bytes, charset: str | None) -> str:
    """Decode bytes to string with charset fallback chain."""
    charsets = []
    if charset:
        charsets.append(charset)
    charsets.extend(["utf-8", "latin-1", "ascii"])

    for cs in charsets:
        try:
            return payload.decode(cs)
        except (UnicodeDecodeError, LookupError):
            continue

    return payload.decode("utf-8", errors="replace")


def _walk_parts(msg, result: ParsedMessage) -> None:  # type: ignore[no-untyped-def]
    """Recursively walk MIME parts and populate the ParsedMessage."""
    content_type = msg.get_content_type().lower()
    disposition = (msg.get("Content-Disposition") or "").lower()
    content_id = msg.get("Content-ID")

    if msg.is_multipart():
        for sub_part in msg.get_payload():
            _walk_parts(sub_part, result)
        return

    # Decode the payload
    payload = _decode_payload(msg)
    charset = msg.get_content_charset()
    filename = msg.get_filename()

    # Determine if this is an attachment or inline
    is_attachment = "attachment" in disposition
    is_inline = "inline" in disposition or bool(content_id)

    if not is_attachment and content_type == "text/plain" and result.text_body is None:
        result.text_body = _decode_text(payload, charset)
        return

    if not is_attachment and content_type == "text/html" and result.html_body is None:
        result.html_body = _decode_text(payload, charset)
        return

    # Build a MimePart
    part = MimePart(
        content_type=content_type,
        filename=decode_header_value(filename) if filename else None,
        content=payload,
        size=len(payload),
        is_inline=is_inline and not is_attachment,
        content_id=content_id.strip("<>") if content_id else None,
    )

    if is_inline and not is_attachment:
        result.inline_parts.append(part)
    else:
        result.attachments.append(part)


def parse_message(raw: bytes) -> ParsedMessage:
    """Parse a raw email message into a structured ParsedMessage.

    Handles:
    - text/plain and text/html bodies
    - multipart/mixed, multipart/alternative, multipart/related, nested multipart
    - Content-Transfer-Encoding: base64, quoted-printable, 7bit, 8bit
    - Charset handling with fallback chain (declared -> utf-8 -> latin-1 -> ascii)

    Args:
        raw: Complete raw email message bytes (headers + body).

    Returns:
        ParsedMessage with text/html bodies, attachments, and inline parts.
    """
    parser = BytesParser(policy=email_policy.compat32)
    msg = parser.parsebytes(raw)

    result = ParsedMessage()
    _walk_parts(msg, result)

    return result


# ---------------------------------------------------------------------------
# IMAP BODYSTRUCTURE generation (RFC 3501 §7.4.2)
# ---------------------------------------------------------------------------


def _bodystructure_part(msg) -> str:  # type: ignore[no-untyped-def]
    """Generate BODYSTRUCTURE for a single MIME part or multipart."""
    _content_type = msg.get_content_type().lower()  # noqa: F841 — validates content-type header
    maintype = msg.get_content_maintype().lower()
    subtype = msg.get_content_subtype().lower()

    if msg.is_multipart():
        # Multipart: ( body1 body2 ... "subtype" )
        parts = []
        for sub in msg.get_payload():
            parts.append(_bodystructure_part(sub))
        return "(" + "".join(parts) + f' "{subtype.upper()}")'

    # Non-multipart: basic fields
    charset = msg.get_content_charset() or "us-ascii"
    encoding = (msg.get("Content-Transfer-Encoding") or "7BIT").upper().strip()
    content_id = msg.get("Content-ID")
    description = msg.get("Content-Description")
    _disposition = msg.get("Content-Disposition")  # noqa: F841 — reserved for future extension
    filename = msg.get_filename()

    # Compute size
    payload = _decode_payload(msg)
    size = len(payload)

    # Count lines for text types
    lines = ""
    if maintype == "text":
        line_count = payload.count(b"\n")
        lines = f" {line_count}"

    cid = f'"{content_id}"' if content_id else "NIL"
    desc = f'"{description}"' if description else "NIL"

    # Build params
    params = f'("charset" "{charset}"'
    if filename:
        safe_name = filename.replace('"', '\\"')
        params += f' "name" "{safe_name}"'
    params += ")"

    return (
        f'("{maintype.upper()}" "{subtype.upper()}" {params} '
        f'{cid} {desc} "{encoding}" {size}{lines})'
    )


def generate_bodystructure(raw: bytes) -> str:
    """Generate an IMAP BODYSTRUCTURE response string from raw message bytes.

    Returns the parenthesized structure per RFC 3501 §7.4.2.

    Args:
        raw: Complete raw email message bytes.

    Returns:
        BODYSTRUCTURE string suitable for IMAP FETCH response.
    """
    parser = BytesParser(policy=email_policy.compat32)
    msg = parser.parsebytes(raw)
    return _bodystructure_part(msg)


# ---------------------------------------------------------------------------
# MIME part extraction by section number
# ---------------------------------------------------------------------------


def get_mime_part(raw: bytes, section: str) -> bytes:
    """Extract a specific MIME part by its section number.

    Section numbering follows RFC 3501 §6.4.5:
    - "1" = first part
    - "1.2" = second sub-part of the first part
    - "TEXT" = text body of a non-multipart message

    Args:
        raw: Complete raw email message bytes.
        section: IMAP section specification (e.g., "1", "1.2", "2.1").

    Returns:
        Raw bytes of the requested MIME part.

    Raises:
        ValueError: If the section does not exist.
    """
    parser = BytesParser(policy=email_policy.compat32)
    msg = parser.parsebytes(raw)

    if section.upper() == "TEXT":
        payload = _decode_payload(msg)
        return payload

    # Parse section numbers
    parts = section.split(".")
    current = msg

    for part_num_str in parts:
        try:
            part_num = int(part_num_str)
        except ValueError:
            raise ValueError(f"Invalid section number: {section}") from None

        if not isinstance(current, str) and current.is_multipart():
            sub_parts = current.get_payload()
            if not isinstance(sub_parts, list):
                raise ValueError(f"Section {section} not found: unexpected payload type")
            if part_num < 1 or part_num > len(sub_parts):
                raise ValueError(
                    f"Section {section} not found: part {part_num} out of range "
                    f"(1-{len(sub_parts)})"
                )
            current = sub_parts[part_num - 1]
        elif isinstance(current, str):
            raise ValueError(f"Section {section} not found: unexpected string payload")
        else:
            # Non-multipart with sub-section requested
            if part_num != 1:
                raise ValueError(f"Section {section} not found: non-multipart message")
            # part_num == 1 refers to the message itself (RFC 3501 implicit)

    return _decode_payload(current)
