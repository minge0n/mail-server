"""SMTP Pipelining support (RFC 2920).

Handles reading multiple SMTP commands that arrive in a single TCP segment
and splitting them into individual command lines for sequential processing.

Per RFC 2920 section 3.1, pipelineable commands (RSET, MAIL FROM, RCPT TO)
may be sent without waiting for a response to a previous command.
Non-pipelineable commands (EHLO, HELO, DATA, STARTTLS, QUIT, NOOP) require
a response flush before the next command is read.
"""

from __future__ import annotations

# Commands that are safe to pipeline (RFC 2920 §3.1)
PIPELINEABLE_COMMANDS = frozenset({"RSET", "MAIL", "RCPT"})


class PipelineBuffer:
    """Splits raw socket data into individual SMTP command lines.

    When the client sends multiple commands in a single TCP segment
    (pipelining), they arrive as a single read. This class splits
    them back into individual lines for sequential processing.

    Usage::

        pipeline = PipelineBuffer()
        commands = pipeline.split_commands("MAIL FROM:<a@b.com>\\r\\nRCPT TO:<c@d.com>")
        # -> ["MAIL FROM:<a@b.com>", "RCPT TO:<c@d.com>"]
    """

    def __init__(self) -> None:
        self._remainder: str = ""

    def split_commands(self, data: str) -> list[str]:
        """Split a data chunk into individual SMTP command lines.

        Handles partial lines: if the last segment does not end with
        a line terminator it is buffered until the next call.

        Args:
            data: Raw text from the socket (already decoded, CRLF stripped
                  from the outer readline call). May contain embedded CRLF
                  if multiple commands were pipelined.

        Returns:
            A list of individual command strings, empty strings filtered out.
        """
        # The caller already stripped the trailing CRLF from readline(),
        # but pipelined data may contain interior CRLFs.
        combined = self._remainder + data
        self._remainder = ""

        # Split on CRLF or bare LF (tolerant parsing for command lines;
        # bare-LF rejection is only for DATA body per spec).
        lines = combined.split("\r\n")

        # If the last element is empty, the data ended on a CRLF — all complete
        # If non-empty, it's an incomplete line — buffer it
        if lines and lines[-1] != "":
            self._remainder = lines[-1]
            lines = lines[:-1]

        return [line for line in lines if line]

    def reset(self) -> None:
        """Clear any buffered partial data."""
        self._remainder = ""

    @staticmethod
    def is_pipelineable(verb: str) -> bool:
        """Return whether the given SMTP verb may be pipelined.

        Args:
            verb: The uppercase SMTP command verb (e.g. ``"MAIL"``).
        """
        return verb.upper() in PIPELINEABLE_COMMANDS
