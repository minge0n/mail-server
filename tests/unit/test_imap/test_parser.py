"""Unit tests for imap_server.parser — all pure/static parsing functions."""

from __future__ import annotations

import pytest

from imap_server.parser import (
    BodySection,
    SequenceRange,
    expand_sequence_set,
    format_nstring,
    format_string,
    parse_body_section,
    parse_date,
    parse_fetch_items,
    parse_sequence_set,
    parse_store_flags,
)

# ---------------------------------------------------------------------------
# parse_sequence_set
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestParseSequenceSet:
    """Tests for parse_sequence_set()."""

    def test_wildcard_star(self) -> None:
        result = parse_sequence_set("*")
        assert len(result) == 1
        assert result[0].start == "*"
        assert result[0].end is None

    def test_single_number(self) -> None:
        result = parse_sequence_set("5")
        assert len(result) == 1
        assert result[0].start == 5
        assert result[0].end is None

    def test_range_with_wildcard(self) -> None:
        result = parse_sequence_set("1:*")
        assert len(result) == 1
        assert result[0].start == 1
        assert result[0].end == "*"

    def test_comma_separated(self) -> None:
        result = parse_sequence_set("1,3,5")
        assert len(result) == 3
        assert all(r.end is None for r in result)
        assert [r.start for r in result] == [1, 3, 5]

    def test_mixed_ranges_and_singles(self) -> None:
        result = parse_sequence_set("1:3,7:9")
        assert len(result) == 2
        assert result[0].start == 1 and result[0].end == 3
        assert result[1].start == 7 and result[1].end == 9

    def test_complex_mix(self) -> None:
        result = parse_sequence_set("1:3,5,7:*")
        assert len(result) == 3
        assert result[0].start == 1 and result[0].end == 3
        assert result[1].start == 5 and result[1].end is None
        assert result[2].start == 7 and result[2].end == "*"

    def test_empty_string(self) -> None:
        result = parse_sequence_set("")
        assert result == []

    def test_whitespace_handling(self) -> None:
        result = parse_sequence_set(" 1 , 2 , 3 ")
        assert len(result) == 3
        assert [r.start for r in result] == [1, 2, 3]

    def test_star_range_start(self) -> None:
        result = parse_sequence_set("*:5")
        assert len(result) == 1
        assert result[0].start == "*"
        assert result[0].end == 5


# ---------------------------------------------------------------------------
# SequenceRange.expand
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSequenceRangeExpand:
    """Tests for SequenceRange.expand()."""

    def test_single_number_in_range(self) -> None:
        r = SequenceRange(start=3)
        assert r.expand(max_val=10) == [3]

    def test_single_number_at_boundary(self) -> None:
        r = SequenceRange(start=10)
        assert r.expand(max_val=10) == [10]

    def test_single_number_out_of_range(self) -> None:
        r = SequenceRange(start=15)
        assert r.expand(max_val=10) == []

    def test_single_number_zero(self) -> None:
        r = SequenceRange(start=0)
        assert r.expand(max_val=10) == []

    def test_range_1_to_5(self) -> None:
        r = SequenceRange(start=1, end=5)
        assert r.expand(max_val=10) == [1, 2, 3, 4, 5]

    def test_range_clamped_to_max(self) -> None:
        r = SequenceRange(start=8, end=15)
        assert r.expand(max_val=10) == [8, 9, 10]

    def test_range_wildcard_end(self) -> None:
        r = SequenceRange(start=3, end="*")
        assert r.expand(max_val=5) == [3, 4, 5]

    def test_range_wildcard_start(self) -> None:
        r = SequenceRange(start="*", end=3)
        # '*' resolves to max_val (5), reversed range: 3..5
        assert r.expand(max_val=5) == [3, 4, 5]

    def test_range_wildcard_both(self) -> None:
        r = SequenceRange(start="*", end="*")
        # Both resolve to max_val -> single element [max_val]
        assert r.expand(max_val=5) == [5]

    def test_reversed_range(self) -> None:
        r = SequenceRange(start=5, end=1)
        # Reversed ranges are swapped: 1..5
        assert r.expand(max_val=10) == [1, 2, 3, 4, 5]

    def test_single_wildcard(self) -> None:
        r = SequenceRange(start="*")
        assert r.expand(max_val=7) == [7]

    def test_range_start_at_1(self) -> None:
        r = SequenceRange(start=1, end=1)
        assert r.expand(max_val=10) == [1]


# ---------------------------------------------------------------------------
# expand_sequence_set
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestExpandSequenceSet:
    """Tests for expand_sequence_set()."""

    def test_simple_range(self) -> None:
        assert expand_sequence_set("1:5", max_val=10) == [1, 2, 3, 4, 5]

    def test_compound_set(self) -> None:
        assert expand_sequence_set("1:3,7:9", max_val=10) == [1, 2, 3, 7, 8, 9]

    def test_deduplication(self) -> None:
        # "1:5,3:7" has overlap at 3,4,5
        result = expand_sequence_set("1:5,3:7", max_val=10)
        assert result == [1, 2, 3, 4, 5, 6, 7]

    def test_sorted_output(self) -> None:
        result = expand_sequence_set("9,1,5,3", max_val=10)
        assert result == sorted(result)

    def test_wildcard(self) -> None:
        result = expand_sequence_set("*", max_val=5)
        assert result == [5]

    def test_full_range(self) -> None:
        assert expand_sequence_set("1:*", max_val=4) == [1, 2, 3, 4]

    def test_empty_string(self) -> None:
        assert expand_sequence_set("", max_val=10) == []


# ---------------------------------------------------------------------------
# parse_body_section
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestParseBodySection:
    """Tests for parse_body_section()."""

    def test_body_empty(self) -> None:
        sec = parse_body_section("BODY[]")
        assert sec.peek is False
        assert sec.section == ""
        assert sec.section_type == ""
        assert sec.partial is None

    def test_body_peek_empty(self) -> None:
        sec = parse_body_section("BODY.PEEK[]")
        assert sec.peek is True
        assert sec.section == ""

    def test_body_header(self) -> None:
        sec = parse_body_section("BODY[HEADER]")
        assert sec.section_type == "HEADER"
        assert sec.part_number == ""

    def test_body_text(self) -> None:
        sec = parse_body_section("BODY[TEXT]")
        assert sec.section_type == "TEXT"
        assert sec.part_number == ""

    def test_body_mime_part(self) -> None:
        sec = parse_body_section("BODY[1.2.MIME]")
        assert sec.section_type == "MIME"
        assert sec.part_number == "1.2"

    def test_body_peek_header_fields(self) -> None:
        sec = parse_body_section("BODY.PEEK[HEADER.FIELDS (From To)]")
        assert sec.peek is True
        assert sec.section_type == "HEADER.FIELDS"
        assert sec.header_fields == ["From", "To"]

    def test_body_header_fields_not(self) -> None:
        sec = parse_body_section("BODY[HEADER.FIELDS.NOT (Bcc)]")
        assert sec.section_type == "HEADER.FIELDS.NOT"
        assert sec.header_fields == ["Bcc"]

    def test_body_partial(self) -> None:
        sec = parse_body_section("BODY[]<0.512>")
        assert sec.partial == (0, 512)
        assert sec.section == ""

    def test_body_partial_with_section(self) -> None:
        sec = parse_body_section("BODY[TEXT]<100.200>")
        assert sec.partial == (100, 200)
        assert sec.section_type == "TEXT"

    def test_bodystructure_not_a_section(self) -> None:
        sec = parse_body_section("BODYSTRUCTURE")
        # BODYSTRUCTURE has no brackets, should return default BodySection
        assert sec.peek is False
        assert sec.section == ""
        assert sec.section_type == ""

    def test_body_part_number_only(self) -> None:
        sec = parse_body_section("BODY[1.2]")
        assert sec.part_number == "1.2"
        assert sec.section_type == ""

    def test_body_header_fields_multiple(self) -> None:
        sec = parse_body_section("BODY.PEEK[HEADER.FIELDS (From To Subject Date)]")
        assert sec.header_fields == ["From", "To", "Subject", "Date"]


# ---------------------------------------------------------------------------
# parse_fetch_items
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestParseFetchItems:
    """Tests for parse_fetch_items()."""

    def test_macro_all(self) -> None:
        result = parse_fetch_items(["ALL"])
        assert result == ["FLAGS", "INTERNALDATE", "RFC822.SIZE", "ENVELOPE"]

    def test_macro_fast(self) -> None:
        result = parse_fetch_items(["FAST"])
        assert result == ["FLAGS", "INTERNALDATE", "RFC822.SIZE"]

    def test_macro_full(self) -> None:
        result = parse_fetch_items(["FULL"])
        assert result == ["FLAGS", "INTERNALDATE", "RFC822.SIZE", "ENVELOPE", "BODY"]

    def test_body_section_token(self) -> None:
        result = parse_fetch_items(["BODY[HEADER]"])
        assert len(result) == 1
        assert isinstance(result[0], BodySection)
        assert result[0].section_type == "HEADER"

    def test_parenthesized_list(self) -> None:
        result = parse_fetch_items([["FLAGS", "UID"]])
        assert result == ["FLAGS", "UID"]

    def test_plain_item(self) -> None:
        result = parse_fetch_items(["FLAGS"])
        assert result == ["FLAGS"]

    def test_multiple_plain_items(self) -> None:
        result = parse_fetch_items(["FLAGS", "UID", "INTERNALDATE"])
        assert result == ["FLAGS", "UID", "INTERNALDATE"]

    def test_body_peek_item(self) -> None:
        result = parse_fetch_items(["BODY.PEEK[TEXT]"])
        assert len(result) == 1
        assert isinstance(result[0], BodySection)
        assert result[0].peek is True
        assert result[0].section_type == "TEXT"

    def test_mixed_items_and_body(self) -> None:
        result = parse_fetch_items(["FLAGS", "BODY[HEADER]", "UID"])
        assert len(result) == 3
        assert result[0] == "FLAGS"
        assert isinstance(result[1], BodySection)
        assert result[2] == "UID"

    def test_bodystructure_item(self) -> None:
        result = parse_fetch_items(["BODYSTRUCTURE"])
        assert result == ["BODYSTRUCTURE"]

    def test_case_insensitive(self) -> None:
        result = parse_fetch_items(["flags"])
        assert result == ["FLAGS"]

    def test_nested_list_ignored(self) -> None:
        # If a nested list appears inside a list item (shouldn't normally happen),
        # it gets skipped gracefully
        result = parse_fetch_items([["FLAGS", ["nested"]]])
        assert "FLAGS" in result


# ---------------------------------------------------------------------------
# parse_date
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestParseDate:
    """Tests for parse_date()."""

    def test_valid_date(self) -> None:
        assert parse_date("01-Jan-2026") == "2026-01-01"

    def test_valid_date_mid_month(self) -> None:
        assert parse_date("15-Feb-2024") == "2024-02-15"

    def test_single_digit_day(self) -> None:
        assert parse_date("5-Mar-2025") == "2025-03-05"

    def test_all_months(self) -> None:
        months = {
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
        for mon, num in months.items():
            result = parse_date(f"01-{mon}-2026")
            assert result == f"2026-{num}-01", f"Failed for {mon}"

    def test_invalid_month(self) -> None:
        assert parse_date("01-Xyz-2026") is None

    def test_malformed_string(self) -> None:
        assert parse_date("not-a-date") is None

    def test_empty_string(self) -> None:
        assert parse_date("") is None

    def test_quoted_date(self) -> None:
        # parse_date strips surrounding quotes
        assert parse_date('"10-Jul-2025"') == "2025-07-10"

    def test_wrong_separator(self) -> None:
        assert parse_date("01/Jan/2026") is None

    def test_missing_year(self) -> None:
        assert parse_date("01-Jan") is None


# ---------------------------------------------------------------------------
# parse_store_flags
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestParseStoreFlags:
    """Tests for parse_store_flags()."""

    def test_add_flags(self) -> None:
        op, flags, silent = parse_store_flags(["+FLAGS", ["\\Seen"]])
        assert op == "+FLAGS"
        assert flags == ["\\Seen"]
        assert silent is False

    def test_remove_flags_silent(self) -> None:
        op, flags, silent = parse_store_flags(["-FLAGS.SILENT", ["\\Deleted"]])
        assert op == "-FLAGS"
        assert flags == ["\\Deleted"]
        assert silent is True

    def test_replace_flags(self) -> None:
        op, flags, silent = parse_store_flags(["FLAGS", ["\\Flagged"]])
        assert op == "FLAGS"
        assert flags == ["\\Flagged"]
        assert silent is False

    def test_multiple_flags(self) -> None:
        op, flags, silent = parse_store_flags(["+FLAGS", ["\\Seen", "\\Answered"]])
        assert op == "+FLAGS"
        assert flags == ["\\Seen", "\\Answered"]
        assert silent is False

    def test_empty_args(self) -> None:
        op, flags, silent = parse_store_flags([])
        assert op == "FLAGS"
        assert flags == []
        assert silent is False

    def test_flags_as_parenthesized_string(self) -> None:
        # When the flag list arrives as a single parenthesized string
        op, flags, silent = parse_store_flags(["+FLAGS", "(\\Seen \\Flagged)"])
        assert op == "+FLAGS"
        assert flags == ["\\Seen", "\\Flagged"]

    def test_flags_silent_variant(self) -> None:
        op, flags, silent = parse_store_flags(["FLAGS.SILENT", ["\\Draft"]])
        assert op == "FLAGS"
        assert flags == ["\\Draft"]
        assert silent is True

    def test_case_insensitive_operation(self) -> None:
        op, flags, silent = parse_store_flags(["+flags.silent", ["\\Seen"]])
        assert op == "+FLAGS"
        assert silent is True


# ---------------------------------------------------------------------------
# format_string
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestFormatString:
    """Tests for format_string()."""

    def test_none_returns_nil(self) -> None:
        assert format_string(None) == "NIL"

    def test_normal_string_quoted(self) -> None:
        assert format_string("hello") == '"hello"'

    def test_empty_string_quoted(self) -> None:
        assert format_string("") == '""'

    def test_string_with_quote(self) -> None:
        # Strings with special chars use literal format
        result = format_string('hello"world')
        assert result.startswith("{")
        assert 'hello"world' in result

    def test_string_with_backslash(self) -> None:
        result = format_string("hello\\world")
        assert result.startswith("{")
        assert "hello\\world" in result

    def test_string_with_newline(self) -> None:
        result = format_string("hello\nworld")
        assert result.startswith("{")

    def test_string_with_cr(self) -> None:
        result = format_string("hello\rworld")
        assert result.startswith("{")

    def test_long_string_uses_literal(self) -> None:
        long_str = "a" * 201
        result = format_string(long_str)
        assert result.startswith("{")
        assert long_str in result


# ---------------------------------------------------------------------------
# format_nstring
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestFormatNstring:
    """Tests for format_nstring()."""

    def test_none_returns_nil(self) -> None:
        assert format_nstring(None) == "NIL"

    def test_normal_string_quoted(self) -> None:
        assert format_nstring("hello") == '"hello"'

    def test_empty_string_quoted(self) -> None:
        assert format_nstring("") == '""'

    def test_delegates_to_format_string(self) -> None:
        # format_nstring should produce the same result as format_string for non-None
        for val in ["test", "", "a" * 201, 'quote"inside']:
            assert format_nstring(val) == format_string(val)
