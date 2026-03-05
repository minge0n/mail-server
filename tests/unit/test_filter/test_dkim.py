"""Unit tests for pure functions in filter_service.filters.dkim."""

from __future__ import annotations

import pytest

from filter_service.filters.dkim import (
    _canonicalize_body,
    _canonicalize_header,
    _extract_body,
    _parse_dkim_tags,
)

# ===========================================================================
# _parse_dkim_tags()
# ===========================================================================


class TestParseDkimTags:
    @pytest.mark.unit
    def test_simple_tag_value_pairs(self) -> None:
        sig = "v=1; a=rsa-sha256; d=example.com; s=default"
        tags = _parse_dkim_tags(sig)
        assert tags["v"] == "1"
        assert tags["a"] == "rsa-sha256"
        assert tags["d"] == "example.com"
        assert tags["s"] == "default"

    @pytest.mark.unit
    def test_whitespace_handling(self) -> None:
        sig = "  v = 1 ;  a = rsa-sha256 ;  d = example.com  "
        tags = _parse_dkim_tags(sig)
        assert tags["v"] == "1"
        assert tags["a"] == "rsa-sha256"
        assert tags["d"] == "example.com"

    @pytest.mark.unit
    def test_continuation_lines(self) -> None:
        sig = "v=1; a=rsa-sha256;\r\n d=example.com;\r\n\ts=selector"
        tags = _parse_dkim_tags(sig)
        assert tags["v"] == "1"
        assert tags["a"] == "rsa-sha256"
        assert tags["d"] == "example.com"
        assert tags["s"] == "selector"

    @pytest.mark.unit
    def test_empty_value(self) -> None:
        sig = "v=1; bh=; d=example.com"
        tags = _parse_dkim_tags(sig)
        assert tags["bh"] == ""
        assert tags["v"] == "1"

    @pytest.mark.unit
    def test_skips_entries_without_equals(self) -> None:
        sig = "v=1; garbage; d=example.com"
        tags = _parse_dkim_tags(sig)
        assert "garbage" not in tags
        assert tags["v"] == "1"
        assert tags["d"] == "example.com"

    @pytest.mark.unit
    def test_value_containing_equals(self) -> None:
        """The b= tag value (base64) may contain '=' padding."""
        sig = "v=1; b=abc123=="
        tags = _parse_dkim_tags(sig)
        assert tags["b"] == "abc123=="


# ===========================================================================
# _extract_body()
# ===========================================================================


class TestExtractBody:
    @pytest.mark.unit
    def test_crlf_crlf_separator(self) -> None:
        raw = b"Subject: hi\r\n\r\nBody content here"
        assert _extract_body(raw) == b"Body content here"

    @pytest.mark.unit
    def test_lf_lf_separator(self) -> None:
        raw = b"Subject: hi\n\nBody content here"
        assert _extract_body(raw) == b"Body content here"

    @pytest.mark.unit
    def test_no_separator_returns_empty(self) -> None:
        raw = b"Subject: hi\r\nNo blank line"
        assert _extract_body(raw) == b""

    @pytest.mark.unit
    def test_empty_body(self) -> None:
        raw = b"Subject: hi\r\n\r\n"
        assert _extract_body(raw) == b""

    @pytest.mark.unit
    def test_crlf_preferred_over_lf(self) -> None:
        """CRLFCRLF appears first and should be used."""
        raw = b"H1: v1\r\n\r\nCRLF body\n\nLF section"
        assert _extract_body(raw) == b"CRLF body\n\nLF section"


# ===========================================================================
# _canonicalize_body("simple")
# ===========================================================================


class TestCanonicalizeBodySimple:
    @pytest.mark.unit
    def test_trailing_empty_lines_stripped(self) -> None:
        body = b"Hello\r\n\r\n\r\n"
        result = _canonicalize_body(body, "simple")
        assert result == b"Hello\r\n"

    @pytest.mark.unit
    def test_crlf_appended(self) -> None:
        body = b"Hello"
        result = _canonicalize_body(body, "simple")
        assert result == b"Hello\r\n"

    @pytest.mark.unit
    def test_empty_body_returns_empty(self) -> None:
        body = b""
        result = _canonicalize_body(body, "simple")
        assert result == b""

    @pytest.mark.unit
    def test_only_empty_lines_returns_empty(self) -> None:
        body = b"\r\n\r\n\r\n"
        result = _canonicalize_body(body, "simple")
        assert result == b""

    @pytest.mark.unit
    def test_preserves_internal_content(self) -> None:
        body = b"Line1\r\nLine2\r\n"
        result = _canonicalize_body(body, "simple")
        assert result == b"Line1\r\nLine2\r\n"


# ===========================================================================
# _canonicalize_body("relaxed")
# ===========================================================================


class TestCanonicalizeBodyRelaxed:
    @pytest.mark.unit
    def test_wsp_collapsed(self) -> None:
        """Internal whitespace runs should be collapsed to single space."""
        body = b"Hello   World\t\tTest\n"
        result = _canonicalize_body(body, "relaxed")
        assert b"Hello World Test" in result

    @pytest.mark.unit
    def test_trailing_wsp_removed(self) -> None:
        body = b"Hello   \t\r\n"
        result = _canonicalize_body(body, "relaxed")
        # Trailing whitespace on each line removed
        assert not result.startswith(b"Hello   ")

    @pytest.mark.unit
    def test_trailing_empty_lines_removed(self) -> None:
        body = b"Content\n\n\n"
        result = _canonicalize_body(body, "relaxed")
        assert result == b"Content\r\n"

    @pytest.mark.unit
    def test_empty_body_returns_empty(self) -> None:
        body = b""
        result = _canonicalize_body(body, "relaxed")
        assert result == b""

    @pytest.mark.unit
    def test_crlf_appended_to_result(self) -> None:
        body = b"text"
        result = _canonicalize_body(body, "relaxed")
        assert result.endswith(b"\r\n")


# ===========================================================================
# _canonicalize_header("simple")
# ===========================================================================


class TestCanonicalizeHeaderSimple:
    @pytest.mark.unit
    def test_passthrough(self) -> None:
        result = _canonicalize_header("Subject", " Hello World", "simple")
        assert result == "Subject: Hello World"

    @pytest.mark.unit
    def test_preserves_case(self) -> None:
        result = _canonicalize_header("Content-Type", " text/plain", "simple")
        assert result == "Content-Type: text/plain"

    @pytest.mark.unit
    def test_preserves_whitespace(self) -> None:
        result = _canonicalize_header("X-Custom", "  multi  space  ", "simple")
        assert result == "X-Custom:  multi  space  "


# ===========================================================================
# _canonicalize_header("relaxed")
# ===========================================================================


class TestCanonicalizeHeaderRelaxed:
    @pytest.mark.unit
    def test_lowercase_name(self) -> None:
        result = _canonicalize_header("Subject", " Hello", "relaxed")
        assert result.startswith("subject:")

    @pytest.mark.unit
    def test_wsp_reduction(self) -> None:
        result = _canonicalize_header("Subject", "  Hello   World  ", "relaxed")
        assert result == "subject:Hello World"

    @pytest.mark.unit
    def test_unfolding_continuation_lines(self) -> None:
        value = "first\r\n second line"
        result = _canonicalize_header("Subject", value, "relaxed")
        # Continuation lines should be unfolded and WSP collapsed
        assert "\n" not in result
        assert "\r" not in result
        assert result == "subject:first second line"

    @pytest.mark.unit
    def test_strips_trailing_whitespace(self) -> None:
        result = _canonicalize_header("X-Test", " value   ", "relaxed")
        assert result == "x-test:value"

    @pytest.mark.unit
    def test_case_insensitive_name(self) -> None:
        result = _canonicalize_header("CONTENT-TYPE", " text/html", "relaxed")
        assert result.startswith("content-type:")
