"""Unit tests for smtp_outbound.arc_signer — ARC sealing for forwarded mail.

Tests cover:
- Seal message with no existing ARC → creates i=1, cv=none
- Seal message with existing valid chain → creates i=N+1, cv=pass
- Seal with cv=fail chain → returns original message unchanged
- Header order: AAR, AMS, AS
- Instance numbering correctness
- Internal helpers: _split_message, _parse_tag_value, _extract_existing_arc_sets
"""

from __future__ import annotations

import re

import pytest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from smtp_outbound.arc_signer import (
    ArcSigner,
    _canonicalize_body_relaxed,
    _canonicalize_header_relaxed,
    _extract_existing_arc_sets,
    _get_cv,
    _parse_headers,
    _parse_tag_value,
    _split_message,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _generate_private_key_pem() -> str:
    """Generate a fresh RSA private key PEM for testing."""
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )
    pem_bytes = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return pem_bytes.decode("utf-8")


def _build_raw_message(
    extra_headers: list[str] | None = None,
    body: str = "Test body content",
) -> bytes:
    """Build a raw RFC 5322 message."""
    lines = [
        "From: sender@example.com",
        "To: rcpt@example.com",
        "Subject: Test message",
        "Date: Thu, 01 Jan 2026 00:00:00 +0000",
        "Message-ID: <test@example.com>",
        "MIME-Version: 1.0",
        "Content-Type: text/plain; charset=utf-8",
    ]
    if extra_headers:
        lines.extend(extra_headers)
    lines.append("")
    lines.append(body)
    return "\r\n".join(lines).encode()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


class TestSplitMessage:
    @pytest.mark.unit
    def test_crlf_separator(self) -> None:
        raw = b"From: a@b.com\r\nSubject: Test\r\n\r\nBody"
        headers, body = _split_message(raw)
        assert headers == b"From: a@b.com\r\nSubject: Test"
        assert body == b"Body"

    @pytest.mark.unit
    def test_lf_separator(self) -> None:
        raw = b"From: a@b.com\nSubject: Test\n\nBody"
        headers, body = _split_message(raw)
        assert headers == b"From: a@b.com\nSubject: Test"
        assert body == b"Body"

    @pytest.mark.unit
    def test_no_separator(self) -> None:
        raw = b"From: a@b.com"
        headers, body = _split_message(raw)
        assert headers == raw
        assert body == b""


class TestParseTagValue:
    @pytest.mark.unit
    def test_basic(self) -> None:
        tags = _parse_tag_value("i=1; cv=none; d=example.com")
        assert tags["i"] == "1"
        assert tags["cv"] == "none"

    @pytest.mark.unit
    def test_continuation_lines(self) -> None:
        tags = _parse_tag_value("i=1;\r\n cv=none")
        assert tags["i"] == "1"
        assert tags["cv"] == "none"


class TestParseHeaders:
    @pytest.mark.unit
    def test_normal_headers(self) -> None:
        raw = b"From: a@b.com\r\nTo: c@d.com"
        result = _parse_headers(raw)
        assert len(result) == 2
        assert result[0][0] == "From"

    @pytest.mark.unit
    def test_continuation(self) -> None:
        raw = b"Subject: This is\r\n a long subject"
        result = _parse_headers(raw)
        assert len(result) == 1
        assert "long subject" in result[0][1]


class TestExtractExistingArcSets:
    @pytest.mark.unit
    def test_no_arc_headers(self) -> None:
        raw = _build_raw_message()
        result = _extract_existing_arc_sets(raw)
        assert result == []

    @pytest.mark.unit
    def test_single_complete_set(self) -> None:
        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=pass",
                "ARC-Message-Signature: i=1; a=rsa-sha256; d=fwd.com; s=s1;"
                " h=from:to; bh=abc; b=sig",
                "ARC-Seal: i=1; a=rsa-sha256; cv=none; d=fwd.com; s=s1; b=sig",
            ]
        )
        result = _extract_existing_arc_sets(raw)
        assert len(result) == 1
        assert result[0].instance == 1


class TestGetCv:
    @pytest.mark.unit
    def test_cv_none(self) -> None:
        assert _get_cv("i=1; cv=none; d=example.com") == "none"

    @pytest.mark.unit
    def test_cv_pass(self) -> None:
        assert _get_cv("i=2; cv=pass; d=example.com") == "pass"

    @pytest.mark.unit
    def test_cv_fail(self) -> None:
        assert _get_cv("i=3; cv=fail; d=example.com") == "fail"


class TestCanonicalizeBodyRelaxed:
    @pytest.mark.unit
    def test_wsp_reduction(self) -> None:
        result = _canonicalize_body_relaxed(b"hello   world")
        assert b"hello world" in result

    @pytest.mark.unit
    def test_trailing_empty_lines(self) -> None:
        result = _canonicalize_body_relaxed(b"hello\r\n\r\n\r\n")
        assert result == b"hello\r\n"

    @pytest.mark.unit
    def test_empty_body(self) -> None:
        assert _canonicalize_body_relaxed(b"") == b""


class TestCanonicalizeHeaderRelaxed:
    @pytest.mark.unit
    def test_lowercases_name(self) -> None:
        result = _canonicalize_header_relaxed("ARC-Seal", " i=1; cv=none ")
        assert result.startswith("arc-seal:")

    @pytest.mark.unit
    def test_strips_whitespace(self) -> None:
        result = _canonicalize_header_relaxed("X-Test", "  value  ")
        assert result == "x-test:value"


# ---------------------------------------------------------------------------
# ArcSigner.seal() — integration tests
# ---------------------------------------------------------------------------


class TestArcSignerSeal:
    """Tests for ArcSigner.seal() with real RSA keys."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_seal_no_existing_arc_creates_i1(self) -> None:
        """Sealing a message with no ARC headers creates i=1, cv=none."""
        pem = _generate_private_key_pem()
        signer = ArcSigner(domain="fwd.example.com", selector="arc1", private_key_pem=pem)

        raw = _build_raw_message()
        result = await signer.seal(raw, auth_results="spf=pass; dkim=pass")

        # Result should be larger than original (headers prepended)
        assert len(result) > len(raw)

        decoded = result.decode("utf-8", errors="replace")

        # Check AAR
        assert "ARC-Authentication-Results:" in decoded
        assert "i=1" in decoded
        assert "spf=pass" in decoded

        # Check AMS
        assert "ARC-Message-Signature:" in decoded

        # Check AS with cv=none
        assert "ARC-Seal:" in decoded
        assert "cv=none" in decoded

        # Verify header order: AAR before AMS before AS
        aar_pos = decoded.index("ARC-Authentication-Results:")
        ams_pos = decoded.index("ARC-Message-Signature:")
        as_pos = decoded.index("ARC-Seal:")
        assert aar_pos < ams_pos < as_pos

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_seal_with_existing_valid_chain(self) -> None:
        """Sealing with an existing valid chain creates i=N+1, cv=pass."""
        pem = _generate_private_key_pem()
        signer = ArcSigner(domain="fwd2.example.com", selector="arc1", private_key_pem=pem)

        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=pass",
                "ARC-Message-Signature: i=1; a=rsa-sha256; c=relaxed/relaxed;"
                " d=fwd1.com; s=s1; h=from:to; bh=abc; b=sig1",
                "ARC-Seal: i=1; a=rsa-sha256; cv=none; d=fwd1.com; s=s1; b=sig1",
            ]
        )

        result = await signer.seal(raw, auth_results="spf=pass; dkim=pass")

        decoded = result.decode("utf-8", errors="replace")

        # New headers should contain i=2
        assert "i=2" in decoded

        # The new ARC-Seal should have cv=pass
        # Find all ARC-Seal headers, the new one (first in the message) should
        # have cv=pass
        lines = decoded.split("\r\n")
        new_seal_found = False
        for line in lines:
            if line.startswith("ARC-Seal:") and "i=2" in line:
                assert "cv=pass" in line
                new_seal_found = True
                break
        # The seal might span continuation lines; search more broadly
        if not new_seal_found:
            # Find cv=pass associated with i=2 in ARC-Seal
            seal_match = re.search(
                r"ARC-Seal:.*?i=2.*?cv=pass",
                decoded,
                re.DOTALL,
            )
            assert seal_match is not None, "New ARC-Seal i=2 with cv=pass not found"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_seal_cv_fail_returns_unchanged(self) -> None:
        """If existing chain has cv=fail, seal() returns original message."""
        pem = _generate_private_key_pem()
        signer = ArcSigner(domain="fwd.example.com", selector="arc1", private_key_pem=pem)

        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=fail",
                "ARC-Message-Signature: i=1; a=rsa-sha256; d=ex.com; s=s1;"
                " h=from:to; bh=abc; b=sig",
                "ARC-Seal: i=1; a=rsa-sha256; cv=none; d=ex.com; s=s1; b=sig",
                "ARC-Authentication-Results: i=2; spf=fail",
                "ARC-Message-Signature: i=2; a=rsa-sha256; d=ex.com; s=s1;"
                " h=from:to; bh=abc; b=sig",
                "ARC-Seal: i=2; a=rsa-sha256; cv=fail; d=ex.com; s=s1; b=sig",
            ]
        )

        result = await signer.seal(raw, auth_results="spf=pass")

        # Message should be returned unchanged
        assert result == raw

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_header_order_aar_ams_as(self) -> None:
        """Prepended headers must be in order: AAR, AMS, AS."""
        pem = _generate_private_key_pem()
        signer = ArcSigner(domain="fwd.example.com", selector="arc1", private_key_pem=pem)

        raw = _build_raw_message()
        result = await signer.seal(raw, auth_results="spf=pass")

        decoded = result.decode("utf-8", errors="replace")

        aar_pos = decoded.index("ARC-Authentication-Results:")
        ams_pos = decoded.index("ARC-Message-Signature:")
        as_pos = decoded.index("ARC-Seal:")

        assert aar_pos < ams_pos, "AAR must come before AMS"
        assert ams_pos < as_pos, "AMS must come before AS"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_instance_numbering(self) -> None:
        """New instance is max(existing) + 1."""
        pem = _generate_private_key_pem()
        signer = ArcSigner(domain="fwd3.example.com", selector="arc1", private_key_pem=pem)

        # Build a message with 2 existing ARC sets
        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=pass",
                "ARC-Message-Signature: i=1; a=rsa-sha256; d=a.com; s=s1; h=from; bh=x; b=s1",
                "ARC-Seal: i=1; a=rsa-sha256; cv=none; d=a.com; s=s1; b=s1",
                "ARC-Authentication-Results: i=2; spf=pass",
                "ARC-Message-Signature: i=2; a=rsa-sha256; d=b.com; s=s1; h=from; bh=x; b=s2",
                "ARC-Seal: i=2; a=rsa-sha256; cv=pass; d=b.com; s=s1; b=s2",
            ]
        )

        result = await signer.seal(raw, auth_results="dmarc=pass")

        decoded = result.decode("utf-8", errors="replace")

        # Should contain i=3 in the new headers
        assert "i=3" in decoded

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_ams_contains_domain_and_selector(self) -> None:
        """AMS header contains the signer's domain and selector."""
        pem = _generate_private_key_pem()
        signer = ArcSigner(
            domain="myfwd.example.com",
            selector="arc2026",
            private_key_pem=pem,
        )

        raw = _build_raw_message()
        result = await signer.seal(raw, auth_results="spf=pass")

        decoded = result.decode("utf-8", errors="replace")
        assert "d=myfwd.example.com" in decoded
        assert "s=arc2026" in decoded

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_ams_uses_rsa_sha256(self) -> None:
        """AMS header specifies a=rsa-sha256."""
        pem = _generate_private_key_pem()
        signer = ArcSigner(domain="fwd.example.com", selector="s1", private_key_pem=pem)

        raw = _build_raw_message()
        result = await signer.seal(raw, auth_results="spf=pass")

        decoded = result.decode("utf-8", errors="replace")
        assert "a=rsa-sha256" in decoded

    @pytest.mark.unit
    def test_constructor_rejects_non_rsa_key(self) -> None:
        """ArcSigner raises TypeError for non-RSA keys."""
        from cryptography.hazmat.primitives.asymmetric import ec

        ec_key = ec.generate_private_key(ec.SECP256R1())
        ec_pem = ec_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()

        with pytest.raises(TypeError, match="RSA"):
            ArcSigner(domain="example.com", selector="s1", private_key_pem=ec_pem)

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_original_message_preserved(self) -> None:
        """The original message content is preserved after sealing."""
        pem = _generate_private_key_pem()
        signer = ArcSigner(domain="fwd.example.com", selector="s1", private_key_pem=pem)

        raw = _build_raw_message(body="Important content here")
        result = await signer.seal(raw, auth_results="spf=pass")

        # Original message should be at the end
        assert result.endswith(raw)
