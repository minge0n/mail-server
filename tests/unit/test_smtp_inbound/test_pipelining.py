"""Unit tests for smtp_inbound.pipelining — 100% pure functions.

Tests:
- PipelineBuffer.split_commands(): single, multiple, partial buffering, empty
- PipelineBuffer.reset(): clears the internal buffer
- PipelineBuffer.is_pipelineable(): command classification per RFC 2920
"""

from __future__ import annotations

import pytest

from smtp_inbound.pipelining import PIPELINEABLE_COMMANDS, PipelineBuffer

# =====================================================================
# PipelineBuffer.split_commands
# =====================================================================


class TestSplitCommands:
    """Tests for PipelineBuffer.split_commands()."""

    @pytest.mark.unit
    def test_single_command_no_trailing_crlf(self) -> None:
        """A single command without trailing CRLF is buffered (incomplete)."""
        buf = PipelineBuffer()
        result = buf.split_commands("EHLO example.com")
        # No CRLF terminator → data is buffered as partial
        assert result == []
        # Complete it with CRLF
        result2 = buf.split_commands("\r\n")
        assert result2 == ["EHLO example.com"]

    @pytest.mark.unit
    def test_single_command_with_crlf(self) -> None:
        """A single command with trailing CRLF returns one item."""
        buf = PipelineBuffer()
        result = buf.split_commands("EHLO example.com\r\n")
        assert result == ["EHLO example.com"]

    @pytest.mark.unit
    def test_multiple_pipelined_commands(self) -> None:
        """Multiple commands separated by CRLF inside the data."""
        buf = PipelineBuffer()
        data = "MAIL FROM:<a@b.com>\r\nRCPT TO:<c@d.com>\r\nRCPT TO:<e@f.com>\r\n"
        result = buf.split_commands(data)
        assert result == [
            "MAIL FROM:<a@b.com>",
            "RCPT TO:<c@d.com>",
            "RCPT TO:<e@f.com>",
        ]

    @pytest.mark.unit
    def test_partial_line_buffered(self) -> None:
        """If data does not end with CRLF, the trailing part is buffered."""
        buf = PipelineBuffer()
        # First chunk: incomplete command at the end
        result1 = buf.split_commands("MAIL FROM:<a@b.com>\r\nRCPT TO:")
        assert result1 == ["MAIL FROM:<a@b.com>"]

        # Second chunk completes the buffered partial
        result2 = buf.split_commands("<c@d.com>\r\n")
        assert result2 == ["RCPT TO:<c@d.com>"]

    @pytest.mark.unit
    def test_empty_data(self) -> None:
        """Empty string produces no commands (but may update buffer)."""
        buf = PipelineBuffer()
        result = buf.split_commands("")
        assert result == []

    @pytest.mark.unit
    def test_crlf_only(self) -> None:
        """A bare CRLF means an empty command line — filtered out."""
        buf = PipelineBuffer()
        result = buf.split_commands("\r\n")
        assert result == []

    @pytest.mark.unit
    def test_multiple_crlf(self) -> None:
        """Multiple CRLFs produce empty strings which are filtered out."""
        buf = PipelineBuffer()
        result = buf.split_commands("\r\n\r\n\r\n")
        assert result == []

    @pytest.mark.unit
    def test_consecutive_calls_accumulate(self) -> None:
        """Partial data across multiple calls is assembled correctly."""
        buf = PipelineBuffer()
        # "EHLO exam" is buffered
        r1 = buf.split_commands("EHLO exam")
        assert r1 == []
        # "ple.com\r\n" completes it
        r2 = buf.split_commands("ple.com\r\n")
        assert r2 == ["EHLO example.com"]

    @pytest.mark.unit
    def test_trailing_data_preserved_across_reset(self) -> None:
        """After reset(), buffered partial data is cleared."""
        buf = PipelineBuffer()
        buf.split_commands("EHLO exam")
        buf.reset()
        # Now send new data — the old partial should be gone
        result = buf.split_commands("ple.com\r\n")
        assert result == ["ple.com"]

    @pytest.mark.unit
    def test_two_commands_no_trailing_crlf(self) -> None:
        """Two commands, last one incomplete."""
        buf = PipelineBuffer()
        result = buf.split_commands("NOOP\r\nQUIT")
        assert result == ["NOOP"]
        # "QUIT" is buffered; complete it
        result2 = buf.split_commands("\r\n")
        assert result2 == ["QUIT"]


# =====================================================================
# PipelineBuffer.reset
# =====================================================================


class TestReset:
    """Tests for PipelineBuffer.reset()."""

    @pytest.mark.unit
    def test_reset_clears_buffer(self) -> None:
        buf = PipelineBuffer()
        buf.split_commands("PARTIAL DATA WITHOUT CRLF")
        buf.reset()
        # After reset, the partial data should be gone
        result = buf.split_commands("\r\n")
        assert result == []

    @pytest.mark.unit
    def test_reset_idempotent(self) -> None:
        """Calling reset() on an already-empty buffer is safe."""
        buf = PipelineBuffer()
        buf.reset()
        buf.reset()
        result = buf.split_commands("NOOP\r\n")
        assert result == ["NOOP"]


# =====================================================================
# PipelineBuffer.is_pipelineable
# =====================================================================


class TestIsPipelineable:
    """Tests for PipelineBuffer.is_pipelineable() — RFC 2920 §3.1."""

    @pytest.mark.unit
    def test_rset_is_pipelineable(self) -> None:
        assert PipelineBuffer.is_pipelineable("RSET") is True

    @pytest.mark.unit
    def test_mail_is_pipelineable(self) -> None:
        assert PipelineBuffer.is_pipelineable("MAIL") is True

    @pytest.mark.unit
    def test_rcpt_is_pipelineable(self) -> None:
        assert PipelineBuffer.is_pipelineable("RCPT") is True

    @pytest.mark.unit
    def test_ehlo_is_not_pipelineable(self) -> None:
        assert PipelineBuffer.is_pipelineable("EHLO") is False

    @pytest.mark.unit
    def test_helo_is_not_pipelineable(self) -> None:
        assert PipelineBuffer.is_pipelineable("HELO") is False

    @pytest.mark.unit
    def test_data_is_not_pipelineable(self) -> None:
        assert PipelineBuffer.is_pipelineable("DATA") is False

    @pytest.mark.unit
    def test_quit_is_not_pipelineable(self) -> None:
        assert PipelineBuffer.is_pipelineable("QUIT") is False

    @pytest.mark.unit
    def test_starttls_is_not_pipelineable(self) -> None:
        assert PipelineBuffer.is_pipelineable("STARTTLS") is False

    @pytest.mark.unit
    def test_noop_is_not_pipelineable(self) -> None:
        assert PipelineBuffer.is_pipelineable("NOOP") is False

    @pytest.mark.unit
    def test_case_insensitive(self) -> None:
        """is_pipelineable() uppercases the verb internally."""
        assert PipelineBuffer.is_pipelineable("mail") is True
        assert PipelineBuffer.is_pipelineable("rcpt") is True
        assert PipelineBuffer.is_pipelineable("rset") is True
        assert PipelineBuffer.is_pipelineable("data") is False

    @pytest.mark.unit
    def test_unknown_command_is_not_pipelineable(self) -> None:
        assert PipelineBuffer.is_pipelineable("VRFY") is False
        assert PipelineBuffer.is_pipelineable("EXPN") is False

    @pytest.mark.unit
    def test_pipelineable_commands_frozenset(self) -> None:
        """The module-level PIPELINEABLE_COMMANDS matches expectations."""
        assert frozenset({"RSET", "MAIL", "RCPT"}) == PIPELINEABLE_COMMANDS
