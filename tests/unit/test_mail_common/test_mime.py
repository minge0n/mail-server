"""Unit tests for mail_common.mime module — MIME parsing and generation."""

import pytest

from mail_common.mime import (
    MimePart,
    ParsedMessage,
    decode_header_value,
    encode_header_value,
    generate_bodystructure,
    get_mime_part,
    parse_message,
)

# ===================================================================
# Helper: build raw email bytes
# ===================================================================


def _build_raw(
    *,
    subject: str = "Test",
    from_: str = "sender@example.com",
    to: str = "recipient@example.com",
    content_type: str = "text/plain",
    body: str = "Hello, world!",
    extra_headers: str = "",
) -> bytes:
    """Build a simple single-part raw email."""
    raw = (
        f"From: {from_}\r\n"
        f"To: {to}\r\n"
        f"Subject: {subject}\r\n"
        f"Content-Type: {content_type}; charset=utf-8\r\n"
        f"{extra_headers}"
        f"\r\n"
        f"{body}"
    )
    return raw.encode("utf-8")


def _build_multipart_mixed() -> bytes:
    """Build a multipart/mixed email with a text body and an attachment."""
    boundary = "----=_Part_12345"
    raw = (
        "From: sender@example.com\r\n"
        "To: recipient@example.com\r\n"
        "Subject: With attachment\r\n"
        f'Content-Type: multipart/mixed; boundary="{boundary}"\r\n'
        "\r\n"
        f"--{boundary}\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n"
        "\r\n"
        "This is the body text.\r\n"
        f"--{boundary}\r\n"
        "Content-Type: application/pdf\r\n"
        'Content-Disposition: attachment; filename="report.pdf"\r\n'
        "Content-Transfer-Encoding: base64\r\n"
        "\r\n"
        "JVBER\r\n"
        f"--{boundary}--\r\n"
    )
    return raw.encode("utf-8")


def _build_multipart_alternative() -> bytes:
    """Build a multipart/alternative email with text and HTML."""
    boundary = "----=_Alt_67890"
    raw = (
        "From: sender@example.com\r\n"
        "To: recipient@example.com\r\n"
        "Subject: Alternative\r\n"
        f'Content-Type: multipart/alternative; boundary="{boundary}"\r\n'
        "\r\n"
        f"--{boundary}\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n"
        "\r\n"
        "Plain text version.\r\n"
        f"--{boundary}\r\n"
        "Content-Type: text/html; charset=utf-8\r\n"
        "\r\n"
        "<p>HTML version.</p>\r\n"
        f"--{boundary}--\r\n"
    )
    return raw.encode("utf-8")


# ===================================================================
# decode_header_value
# ===================================================================


@pytest.mark.unit
class TestDecodeHeaderValue:
    def test_plain_ascii(self) -> None:
        assert decode_header_value("Hello World") == "Hello World"

    def test_empty_string(self) -> None:
        assert decode_header_value("") == ""

    def test_rfc2047_base64_utf8(self) -> None:
        # "=?UTF-8?B?44GT44KT44Gr44Gh44Gv?=" decodes to Japanese "こんにちは"
        encoded = "=?UTF-8?B?44GT44KT44Gr44Gh44Gv?="
        result = decode_header_value(encoded)
        assert result == "こんにちは"

    def test_rfc2047_quoted_printable(self) -> None:
        # "=?UTF-8?Q?=C3=A9l=C3=A8ve?=" decodes to "élève"
        encoded = "=?UTF-8?Q?=C3=A9l=C3=A8ve?="
        result = decode_header_value(encoded)
        assert result == "élève"

    def test_mixed_encoded_and_plain(self) -> None:
        """A header with both encoded and plain parts."""
        encoded = "=?UTF-8?B?44GT44KT44Gr44Gh44Gv?= World"
        result = decode_header_value(encoded)
        assert "こんにちは" in result
        assert "World" in result

    def test_iso_8859_1_encoded(self) -> None:
        # "=?ISO-8859-1?Q?caf=E9?=" → "café"
        encoded = "=?ISO-8859-1?Q?caf=E9?="
        result = decode_header_value(encoded)
        assert result == "café"


# ===================================================================
# encode_header_value
# ===================================================================


@pytest.mark.unit
class TestEncodeHeaderValue:
    def test_ascii_passthrough(self) -> None:
        assert encode_header_value("Hello World") == "Hello World"

    def test_empty_string(self) -> None:
        assert encode_header_value("") == ""

    def test_cjk_characters(self) -> None:
        result = encode_header_value("한글 테스트")
        assert result.startswith("=?UTF-8?B?")
        assert result.endswith("?=")
        # Verify round-trip
        decoded = decode_header_value(result)
        assert decoded == "한글 테스트"

    def test_japanese_characters(self) -> None:
        result = encode_header_value("こんにちは")
        assert result.startswith("=?UTF-8?B?")
        decoded = decode_header_value(result)
        assert decoded == "こんにちは"

    def test_mixed_ascii_and_unicode(self) -> None:
        result = encode_header_value("Hello 세계")
        assert result.startswith("=?UTF-8?B?")
        decoded = decode_header_value(result)
        assert decoded == "Hello 세계"

    def test_numbers_and_punctuation_ascii(self) -> None:
        """Pure ASCII with numbers/punctuation should not be encoded."""
        value = "Test 123 !@#"
        assert encode_header_value(value) == value


# ===================================================================
# parse_message — single-part
# ===================================================================


@pytest.mark.unit
class TestParseMessageSinglePart:
    def test_plain_text_email(self) -> None:
        raw = _build_raw(body="Hello from the test!")
        result = parse_message(raw)
        assert isinstance(result, ParsedMessage)
        assert result.text_body is not None
        assert "Hello from the test!" in result.text_body
        assert result.html_body is None
        assert result.attachments == []
        assert result.inline_parts == []

    def test_html_email(self) -> None:
        raw = _build_raw(content_type="text/html", body="<h1>Hello</h1>")
        result = parse_message(raw)
        assert result.html_body is not None
        assert "<h1>Hello</h1>" in result.html_body
        assert result.text_body is None

    def test_empty_body(self) -> None:
        raw = _build_raw(body="")
        result = parse_message(raw)
        # An empty body still produces an empty text_body string
        assert result.text_body is not None
        assert result.text_body.strip() == ""


# ===================================================================
# parse_message — multipart
# ===================================================================


@pytest.mark.unit
class TestParseMessageMultipart:
    def test_multipart_mixed_with_attachment(self) -> None:
        raw = _build_multipart_mixed()
        result = parse_message(raw)
        assert result.text_body is not None
        assert "body text" in result.text_body
        assert len(result.attachments) == 1
        assert result.attachments[0].content_type == "application/pdf"
        assert result.attachments[0].filename == "report.pdf"

    def test_multipart_alternative(self) -> None:
        raw = _build_multipart_alternative()
        result = parse_message(raw)
        assert result.text_body is not None
        assert "Plain text version" in result.text_body
        assert result.html_body is not None
        assert "<p>HTML version.</p>" in result.html_body
        assert result.attachments == []

    def test_attachment_size_tracked(self) -> None:
        raw = _build_multipart_mixed()
        result = parse_message(raw)
        assert len(result.attachments) == 1
        assert result.attachments[0].size > 0


# ===================================================================
# generate_bodystructure
# ===================================================================


@pytest.mark.unit
class TestGenerateBodystructure:
    def test_single_part_text(self) -> None:
        raw = _build_raw(body="Simple body")
        bs = generate_bodystructure(raw)
        # Single-part text: ("TEXT" "PLAIN" ("charset" "utf-8") ...)
        assert '"TEXT"' in bs
        assert '"PLAIN"' in bs
        assert '"charset"' in bs

    def test_multipart_message(self) -> None:
        raw = _build_multipart_mixed()
        bs = generate_bodystructure(raw)
        # Multipart: contains "MIXED" subtype
        assert '"MIXED"' in bs
        # Should contain nested parts
        assert '"TEXT"' in bs
        assert '"APPLICATION"' in bs

    def test_multipart_alternative_structure(self) -> None:
        raw = _build_multipart_alternative()
        bs = generate_bodystructure(raw)
        assert '"ALTERNATIVE"' in bs

    def test_returns_string(self) -> None:
        raw = _build_raw()
        bs = generate_bodystructure(raw)
        assert isinstance(bs, str)
        # Must start and end with parentheses
        assert bs.startswith("(")
        assert bs.endswith(")")


# ===================================================================
# get_mime_part
# ===================================================================


@pytest.mark.unit
class TestGetMimePart:
    def test_section_1_of_multipart(self) -> None:
        raw = _build_multipart_mixed()
        part = get_mime_part(raw, "1")
        assert isinstance(part, bytes)
        # Section 1 is the text/plain part
        assert b"body text" in part

    def test_section_2_of_multipart(self) -> None:
        raw = _build_multipart_mixed()
        part = get_mime_part(raw, "2")
        assert isinstance(part, bytes)
        # Section 2 is the PDF attachment (base64-decoded)
        assert len(part) > 0

    def test_section_text_single_part(self) -> None:
        raw = _build_raw(body="Hello TEXT")
        part = get_mime_part(raw, "TEXT")
        assert isinstance(part, bytes)
        assert b"Hello TEXT" in part

    def test_section_text_case_insensitive(self) -> None:
        raw = _build_raw(body="Hello text")
        part = get_mime_part(raw, "text")
        assert b"Hello text" in part

    def test_invalid_section_out_of_range(self) -> None:
        raw = _build_multipart_mixed()
        with pytest.raises(ValueError, match="not found"):
            get_mime_part(raw, "99")

    def test_invalid_section_format(self) -> None:
        raw = _build_multipart_mixed()
        with pytest.raises(ValueError, match="Invalid section number"):
            get_mime_part(raw, "abc")

    def test_nested_section(self) -> None:
        """Build a nested multipart and access a nested section."""
        boundary_outer = "----=_Outer"
        boundary_inner = "----=_Inner"
        raw = (
            "From: a@b.com\r\n"
            "To: c@d.com\r\n"
            "Subject: Nested\r\n"
            f'Content-Type: multipart/mixed; boundary="{boundary_outer}"\r\n'
            "\r\n"
            f"--{boundary_outer}\r\n"
            f'Content-Type: multipart/alternative; boundary="{boundary_inner}"\r\n'
            "\r\n"
            f"--{boundary_inner}\r\n"
            "Content-Type: text/plain; charset=utf-8\r\n"
            "\r\n"
            "Nested plain text\r\n"
            f"--{boundary_inner}\r\n"
            "Content-Type: text/html; charset=utf-8\r\n"
            "\r\n"
            "<p>Nested HTML</p>\r\n"
            f"--{boundary_inner}--\r\n"
            f"--{boundary_outer}\r\n"
            "Content-Type: application/octet-stream\r\n"
            'Content-Disposition: attachment; filename="data.bin"\r\n'
            "\r\n"
            "binarydata\r\n"
            f"--{boundary_outer}--\r\n"
        ).encode()

        # Section 1.1 = first sub-part of first part (text/plain)
        part_1_1 = get_mime_part(raw, "1.1")
        assert b"Nested plain text" in part_1_1

        # Section 1.2 = second sub-part of first part (text/html)
        part_1_2 = get_mime_part(raw, "1.2")
        assert b"Nested HTML" in part_1_2

        # Section 2 = the binary attachment
        part_2 = get_mime_part(raw, "2")
        assert b"binarydata" in part_2


# ===================================================================
# Data class defaults
# ===================================================================


@pytest.mark.unit
class TestDataClasses:
    def test_mime_part_defaults(self) -> None:
        mp = MimePart(content_type="text/plain")
        assert mp.filename is None
        assert mp.content == b""
        assert mp.size == 0
        assert mp.is_inline is False
        assert mp.content_id is None

    def test_parsed_message_defaults(self) -> None:
        pm = ParsedMessage()
        assert pm.text_body is None
        assert pm.html_body is None
        assert pm.attachments == []
        assert pm.inline_parts == []
