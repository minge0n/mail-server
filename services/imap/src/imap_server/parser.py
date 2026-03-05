"""IMAP protocol parser — tag, command, literal, list, section, sequence set parsing.

Handles both synchronizing literals ({n}\\r\\n) and non-synchronizing literals ({n+}\\r\\n)
per LITERAL+ (RFC 7888). Parses parenthesized lists, BODY[] section specifiers, and
sequence sets (1:*, 1,3,5:10, etc.).
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

# Maximum literal size: 25 MiB (configurable per deployment)
MAX_LITERAL_SIZE = 25 * 1024 * 1024


@dataclass
class ParsedCommand:
    """Result of parsing an IMAP command line."""

    tag: str
    command: str
    args: list[str | list] = field(default_factory=list)
    raw_args: str = ""


@dataclass
class SequenceRange:
    """A single element in a sequence set — either a single number or a range."""

    start: int | str  # int or '*'
    end: int | str | None = None  # None means single number, '*' means wildcard

    def expand(self, max_val: int) -> list[int]:
        """Expand this range into concrete numbers given a maximum value."""
        s = max_val if self.start == "*" else int(self.start)
        if self.end is None:
            return [s] if 1 <= s <= max_val else []
        e = max_val if self.end == "*" else int(self.end)
        if s > e:
            s, e = e, s
        return list(range(max(1, s), min(e, max_val) + 1))


@dataclass
class BodySection:
    """Parsed BODY[section] or BODY.PEEK[section] specifier."""

    peek: bool = False
    section: str = ""
    part_number: str = ""  # e.g., "1.2" for MIME part
    section_type: str = ""  # HEADER, TEXT, MIME, HEADER.FIELDS, HEADER.FIELDS.NOT, ""
    header_fields: list[str] = field(default_factory=list)
    partial: tuple[int, int] | None = None  # <start.length> partial fetch


class ImapParser:
    """Stateful IMAP protocol parser tied to a connection's reader/writer streams."""

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        session_id: str = "",
    ) -> None:
        self._reader = reader
        self._writer = writer
        self._session_id = session_id

    async def read_command(self) -> ParsedCommand | None:
        """Read and parse one IMAP command from the stream.

        Handles continuation for synchronizing literals ({n}\\r\\n).
        Returns None on EOF.
        """
        line = await self._read_line()
        if line is None:
            return None

        # Parse tag + command
        tag, rest = self._split_tag(line)
        if tag is None:
            return None

        # Split command name from arguments
        parts = rest.split(None, 1)
        command = parts[0].upper() if parts else ""
        raw_args = parts[1] if len(parts) > 1 else ""

        # Process arguments (handle literals embedded in args)
        args = await self._parse_args(raw_args)

        return ParsedCommand(tag=tag, command=command, args=args, raw_args=raw_args)

    async def _read_line(self) -> str | None:
        """Read a single CRLF-terminated line. Returns None on EOF."""
        try:
            data = await self._reader.readuntil(b"\r\n")
            return data.decode("utf-8", errors="replace").rstrip("\r\n")
        except (asyncio.IncompleteReadError, ConnectionResetError, OSError):
            return None

    async def _read_literal(self, size: int) -> bytes:
        """Read exactly `size` bytes of literal data."""
        try:
            return await self._reader.readexactly(size)
        except (asyncio.IncompleteReadError, ConnectionResetError, OSError):
            return b""

    def _send_continuation(self, text: str = "Ready") -> None:
        """Send a continuation response (+ text)."""
        self._writer.write(f"+ {text}\r\n".encode())

    def _split_tag(self, line: str) -> tuple[str | None, str]:
        """Split the tag from the rest of the command line.

        Returns (tag, rest) or (None, "") on parse failure.
        """
        parts = line.split(None, 1)
        if not parts:
            return None, ""
        tag = parts[0]
        rest = parts[1] if len(parts) > 1 else ""
        return tag, rest

    async def _parse_args(self, raw: str) -> list[str | list]:
        """Parse IMAP arguments handling literals, quoted strings, and lists.

        This processes the argument portion of a command line, resolving
        any embedded literals (synchronizing and non-synchronizing).
        """
        result: list[str | list] = []
        pos = 0

        while pos < len(raw):
            ch = raw[pos]

            if ch in (" ", "\t"):
                pos += 1
                continue

            if ch == "(":
                # Parenthesized list
                sub_list, pos = self._parse_list(raw, pos)
                result.append(sub_list)

            elif ch == '"':
                # Quoted string
                s, pos = self._parse_quoted(raw, pos)
                result.append(s)

            elif ch == "{":
                # Literal
                literal_str, pos = await self._handle_literal(raw, pos)
                result.append(literal_str)

            else:
                # Atom
                atom, pos = self._parse_atom(raw, pos)
                result.append(atom)

        return result

    def _parse_list(self, raw: str, pos: int) -> tuple[list, int]:
        """Parse a parenthesized list starting at pos (the opening paren)."""
        assert raw[pos] == "("
        pos += 1  # skip '('
        items: list = []

        while pos < len(raw):
            ch = raw[pos]

            if ch == ")":
                pos += 1
                break

            if ch in (" ", "\t"):
                pos += 1
                continue

            if ch == "(":
                sub, pos = self._parse_list(raw, pos)
                items.append(sub)

            elif ch == '"':
                s, pos = self._parse_quoted(raw, pos)
                items.append(s)

            else:
                atom, pos = self._parse_atom(raw, pos)
                items.append(atom)

        return items, pos

    def _parse_quoted(self, raw: str, pos: int) -> tuple[str, int]:
        """Parse a quoted string starting at pos (the opening quote)."""
        assert raw[pos] == '"'
        pos += 1
        chars: list[str] = []

        while pos < len(raw):
            ch = raw[pos]
            if ch == "\\":
                pos += 1
                if pos < len(raw):
                    chars.append(raw[pos])
                    pos += 1
            elif ch == '"':
                pos += 1
                break
            else:
                chars.append(ch)
                pos += 1

        return "".join(chars), pos

    def _parse_atom(self, raw: str, pos: int) -> tuple[str, int]:
        """Parse an atom (unquoted, non-list token) starting at pos.

        Atoms end at space, paren, or end of string.
        Special handling for BODY[...] and BODY.PEEK[...] tokens.
        """
        start = pos

        while pos < len(raw):
            ch = raw[pos]

            if ch in (" ", "\t", ")"):
                break

            # Handle BODY[...] and similar bracket tokens
            if ch == "[":
                bracket_depth = 1
                pos += 1
                while pos < len(raw) and bracket_depth > 0:
                    if raw[pos] == "[":
                        bracket_depth += 1
                    elif raw[pos] == "]":
                        bracket_depth -= 1
                    pos += 1
                # Check for partial specifier <n.m>
                if pos < len(raw) and raw[pos] == "<":
                    pos += 1
                    while pos < len(raw) and raw[pos] != ">":
                        pos += 1
                    if pos < len(raw):
                        pos += 1  # skip '>'
                continue

            if ch == "(":
                # This is a sub-list within an atom context, stop the atom
                break

            pos += 1

        return raw[start:pos], pos

    async def _handle_literal(self, raw: str, pos: int) -> tuple[str, int]:
        """Handle a literal specifier at pos: {n}\\r\\n or {n+}\\r\\n.

        Returns the literal data as a string and the new position.
        """
        # Find the closing brace
        brace_end = raw.index("}", pos)
        spec = raw[pos + 1 : brace_end]

        # Non-synchronizing literal?
        non_sync = spec.endswith("+")
        size = int(spec[:-1]) if non_sync else int(spec)

        # Validate size
        if size > MAX_LITERAL_SIZE:
            # Read and discard data, return empty
            if not non_sync:
                self._send_continuation("Ready")
            await self._read_literal(size)
            # Read trailing CRLF line after literal
            await self._read_line()
            return "", len(raw)

        # Send continuation for synchronizing literals
        if not non_sync:
            self._send_continuation("Ready")

        # Read literal bytes
        data = await self._read_literal(size)

        # After the literal, there may be a trailing line with more args
        trailing = await self._read_line()

        # Combine: the literal replaces the {n} token
        literal_str = data.decode("utf-8", errors="replace")

        # Consume rest of the original line after the literal spec
        pos = len(raw)

        # If there's trailing content, it will be part of a continuation
        # For simplicity in IMAP, the trailing line typically contains the
        # rest of the command arguments
        if trailing:
            literal_str = literal_str + " " + trailing if trailing.strip() else literal_str

        return literal_str, pos


# --- Static parsing utilities (no I/O needed) ---


def parse_sequence_set(seq_str: str) -> list[SequenceRange]:
    """Parse an IMAP sequence set string like '1:*', '1,3,5:10', '1:3,7'.

    Returns a list of SequenceRange objects.
    """
    ranges: list[SequenceRange] = []

    for part in seq_str.split(","):
        part = part.strip()
        if not part:
            continue

        if ":" in part:
            start_s, end_s = part.split(":", 1)
            start: int | str = "*" if start_s == "*" else int(start_s)
            end: int | str = "*" if end_s == "*" else int(end_s)
            ranges.append(SequenceRange(start=start, end=end))
        else:
            val: int | str = "*" if part == "*" else int(part)
            ranges.append(SequenceRange(start=val))

    return ranges


def expand_sequence_set(seq_str: str, max_val: int) -> list[int]:
    """Expand a sequence set string into a sorted list of concrete numbers."""
    ranges = parse_sequence_set(seq_str)
    result: set[int] = set()
    for r in ranges:
        result.update(r.expand(max_val))
    return sorted(result)


def parse_body_section(token: str) -> BodySection:
    """Parse a BODY[...] or BODY.PEEK[...] token into a BodySection.

    Examples:
        BODY[]                -> BodySection(section="")
        BODY.PEEK[]           -> BodySection(peek=True)
        BODY[HEADER]          -> BodySection(section_type="HEADER")
        BODY[TEXT]            -> BodySection(section_type="TEXT")
        BODY[1.2.MIME]        -> BodySection(part_number="1.2", section_type="MIME")
        BODY.PEEK[HEADER.FIELDS (From To Subject)]
                              -> BodySection(peek=True, section_type="HEADER.FIELDS",
                                             header_fields=["From","To","Subject"])
        BODY[]<0.512>         -> BodySection(partial=(0, 512))
    """
    section = BodySection()

    upper = token.upper()

    # Detect PEEK
    if "BODY.PEEK[" in upper:
        section.peek = True
        bracket_start = token.index("[")
    elif "BODY[" in upper:
        section.peek = False
        bracket_start = token.index("[")
    else:
        # Not a body section (e.g., BODYSTRUCTURE)
        return section

    # Find matching bracket
    bracket_end = token.rindex("]")
    inner = token[bracket_start + 1 : bracket_end]

    # Check for partial specifier after ']'
    after_bracket = token[bracket_end + 1 :]
    partial_match = re.match(r"<(\d+)\.(\d+)>", after_bracket)
    if partial_match:
        section.partial = (int(partial_match.group(1)), int(partial_match.group(2)))

    if not inner:
        # BODY[] — full message
        section.section = ""
        return section

    section.section = inner

    # Parse section content
    _parse_section_inner(inner, section)

    return section


def _parse_section_inner(inner: str, section: BodySection) -> None:
    """Parse the inner content of a BODY[...] section specifier."""
    upper_inner = inner.upper()

    # Check for HEADER.FIELDS / HEADER.FIELDS.NOT first
    hf_match = re.match(
        r"(?:(\d+(?:\.\d+)*)\.)?HEADER\.FIELDS(?:\.NOT)?\s*\(([^)]*)\)",
        inner,
        re.IGNORECASE,
    )
    if hf_match:
        section.part_number = hf_match.group(1) or ""
        section.section_type = "HEADER.FIELDS.NOT" if ".NOT" in upper_inner else "HEADER.FIELDS"
        fields_str = hf_match.group(2)
        section.header_fields = fields_str.split()
        return

    # Check for simple section types: HEADER, TEXT, MIME
    parts_match = re.match(r"(?:(\d+(?:\.\d+)*)\.)?(\w+)", inner)
    if parts_match:
        part_num = parts_match.group(1) or ""
        sect_type = parts_match.group(2).upper()

        if sect_type in ("HEADER", "TEXT", "MIME"):
            section.part_number = part_num
            section.section_type = sect_type
            return

        # Just a part number like "1.2"
        if re.match(r"^\d+(?:\.\d+)*$", inner):
            section.part_number = inner
            section.section_type = ""
            return

    # Fallback: treat entire inner as section spec
    section.section_type = inner.upper()


def parse_fetch_items(args: list[str | list]) -> list[str | BodySection]:
    """Parse FETCH data item arguments into a list of items.

    Handles macros: ALL, FAST, FULL.
    Handles BODY[...] and BODY.PEEK[...] tokens.
    """
    result: list[str | BodySection] = []

    # If single parenthesized list, flatten it
    items: list[str | list] = []
    for a in args:
        if isinstance(a, list):
            items.extend(a)
        else:
            items.append(a)

    for item in items:
        if isinstance(item, list):
            # Shouldn't happen after flattening, but handle gracefully
            continue

        upper = item.upper()

        # Macros
        if upper == "ALL":
            result.extend(["FLAGS", "INTERNALDATE", "RFC822.SIZE", "ENVELOPE"])
            continue
        if upper == "FAST":
            result.extend(["FLAGS", "INTERNALDATE", "RFC822.SIZE"])
            continue
        if upper == "FULL":
            result.extend(["FLAGS", "INTERNALDATE", "RFC822.SIZE", "ENVELOPE", "BODY"])
            continue

        # BODY[...] or BODY.PEEK[...]
        if "BODY[" in upper or "BODY.PEEK[" in upper:
            result.append(parse_body_section(item))
            continue

        result.append(upper)

    return result


def parse_date(date_str: str) -> str | None:
    """Parse an IMAP date string like '01-Jan-2026' into ISO format.

    Returns the date string normalized or None if parsing fails.
    """
    # Remove surrounding quotes if present
    date_str = date_str.strip('"')

    # IMAP date format: DD-Mon-YYYY
    month_map = {
        "Jan": "01",
        "Feb": "02",
        "Mar": "03",
        "Apr": "04",
        "May": "05",
        "Jun": "06",
        "Jul": "07",
        "Aug": "08",
        "Sep": "09",
        "Oct": "10",
        "Nov": "11",
        "Dec": "12",
    }

    match = re.match(r"(\d{1,2})-(\w{3})-(\d{4})", date_str)
    if not match:
        return None

    day, mon, year = match.groups()
    month_num = month_map.get(mon)
    if month_num is None:
        return None

    return f"{year}-{month_num}-{int(day):02d}"


def parse_store_flags(args: list[str | list]) -> tuple[str, list[str], bool]:
    """Parse STORE command arguments.

    Returns (operation, flags, silent) where:
        operation: "+FLAGS", "-FLAGS", or "FLAGS"
        flags: list of flag strings
        silent: True if .SILENT variant
    """
    if not args:
        return "FLAGS", [], False

    op_str = str(args[0]).upper()
    silent = ".SILENT" in op_str
    op = op_str.replace(".SILENT", "")

    flags: list[str] = []
    for a in args[1:]:
        if isinstance(a, list):
            flags.extend(str(f) for f in a)
        else:
            s = str(a)
            if s.startswith("(") and s.endswith(")"):
                flags.extend(s[1:-1].split())
            elif s not in ("(", ")"):
                flags.append(s)

    return op, flags, silent


def format_string(s: str | None) -> str:
    """Format a string for IMAP response — quoted or NIL."""
    if s is None:
        return "NIL"
    # If the string contains special chars, use quoted format
    if any(c in s for c in ('"', "\\", "\r", "\n")) or len(s) > 200:
        # Use literal format for strings with special chars
        encoded = s.encode("utf-8")
        return f"{{{len(encoded)}}}\r\n{s}"
    return f'"{s}"'


def format_nstring(s: str | None) -> str:
    """Format an nstring (nullable string) for IMAP response."""
    if s is None:
        return "NIL"
    return format_string(s)
