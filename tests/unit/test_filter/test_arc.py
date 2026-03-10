"""Unit tests for filter_service.filters.arc — ARC verification filter.

Tests cover:
- Tag-value parsing
- ARC header set parsing (structural validation)
- Chain structure validation (cv rules, continuity, limits)
- AMS signature verification (mocked DNS + crypto)
- Full evaluate() flow with scoring
"""

from __future__ import annotations

import base64
import email
import email.message
import hashlib
import re
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from filter_service.filters.arc import (
    ArcFilter,
    ArcSet,
    _build_seal_data,
    _canonicalize_body,
    _canonicalize_header_relaxed,
    _extract_body,
    _extract_instance,
    _parse_arc_sets,
    _parse_tag_value,
    _validate_chain_structure,
    _verify_rsa_signature,
)
from filter_service.pipeline import FilterAction, FilterContext, IncomingMessage


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_context(**overrides: Any) -> FilterContext:
    """Build a minimal FilterContext for tests."""
    defaults: dict[str, Any] = {
        "config": {},
        "previous_results": [],
        "filter_config": {},
        "sender_ip": "198.51.100.1",
        "sender_domain": "example.com",
        "helo_domain": "mail.example.com",
        "correlation_id": "test-correlation-id",
    }
    defaults.update(overrides)
    return FilterContext(**defaults)


def _make_message(
    raw: bytes,
    sender: str = "sender@example.com",
) -> IncomingMessage:
    """Build an IncomingMessage from raw bytes."""
    parsed = email.message_from_bytes(raw)
    return IncomingMessage(
        message_id="test-msg-001",
        sender=sender,
        recipients=[{"address": "rcpt@example.com", "mailbox_id": "m1", "folder": "INBOX"}],
        raw=raw,
        sender_ip="198.51.100.1",
        helo_domain="mail.example.com",
        headers=parsed,
        subject=parsed.get("Subject", ""),
        size=len(raw),
    )


def _build_raw_message(
    extra_headers: list[str] | None = None,
    body: str = "Hello, world!",
) -> bytes:
    """Build a raw RFC 5322 message with optional extra headers."""
    lines = [
        "From: sender@example.com",
        "To: rcpt@example.com",
        "Subject: Test message",
        "Date: Thu, 01 Jan 2026 00:00:00 +0000",
        "Message-ID: <test@example.com>",
    ]
    if extra_headers:
        lines.extend(extra_headers)
    lines.append("")
    lines.append(body)
    return "\r\n".join(lines).encode()


# ---------------------------------------------------------------------------
# _parse_tag_value()
# ---------------------------------------------------------------------------


class TestParseTagValue:
    @pytest.mark.unit
    def test_basic_tags(self) -> None:
        tags = _parse_tag_value("i=1; a=rsa-sha256; d=example.com; s=sel1")
        assert tags["i"] == "1"
        assert tags["a"] == "rsa-sha256"
        assert tags["d"] == "example.com"
        assert tags["s"] == "sel1"

    @pytest.mark.unit
    def test_whitespace_stripping(self) -> None:
        tags = _parse_tag_value("  i = 1 ;  cv = none  ")
        assert tags["i"] == "1"
        assert tags["cv"] == "none"

    @pytest.mark.unit
    def test_continuation_lines(self) -> None:
        tags = _parse_tag_value("i=1;\r\n a=rsa-sha256;\r\n\td=example.com")
        assert tags["i"] == "1"
        assert tags["a"] == "rsa-sha256"
        assert tags["d"] == "example.com"

    @pytest.mark.unit
    def test_value_with_equals(self) -> None:
        """Base64 values may contain = padding."""
        tags = _parse_tag_value("b=abc123==; i=1")
        assert tags["b"] == "abc123=="
        assert tags["i"] == "1"

    @pytest.mark.unit
    def test_skips_entries_without_equals(self) -> None:
        tags = _parse_tag_value("i=1; garbage; d=example.com")
        assert "garbage" not in tags
        assert tags["i"] == "1"


# ---------------------------------------------------------------------------
# _extract_instance()
# ---------------------------------------------------------------------------


class TestExtractInstance:
    @pytest.mark.unit
    def test_valid_instance(self) -> None:
        assert _extract_instance("i=3; cv=pass") == 3

    @pytest.mark.unit
    def test_missing_instance(self) -> None:
        assert _extract_instance("cv=pass; d=example.com") is None

    @pytest.mark.unit
    def test_invalid_instance_zero(self) -> None:
        assert _extract_instance("i=0; cv=pass") is None

    @pytest.mark.unit
    def test_invalid_instance_negative(self) -> None:
        assert _extract_instance("i=-1; cv=pass") is None

    @pytest.mark.unit
    def test_non_numeric_instance(self) -> None:
        assert _extract_instance("i=abc; cv=pass") is None


# ---------------------------------------------------------------------------
# _validate_chain_structure()
# ---------------------------------------------------------------------------


class TestValidateChainStructure:
    @pytest.mark.unit
    def test_valid_single_set_cv_none(self) -> None:
        """i=1 with cv=none is valid."""
        arc_set = ArcSet(
            instance=1,
            aar_value="i=1; results",
            ams_value="i=1; a=rsa-sha256",
            as_value="i=1; cv=none",
            ams_tags={"i": "1", "a": "rsa-sha256"},
            as_tags={"i": "1", "cv": "none"},
        )
        assert _validate_chain_structure([arc_set]) is None

    @pytest.mark.unit
    def test_valid_multi_instance(self) -> None:
        """i=1 cv=none, i=2 cv=pass is valid."""
        sets = [
            ArcSet(
                instance=1,
                aar_value="i=1; r",
                ams_value="i=1; a=rsa-sha256",
                as_value="i=1; cv=none",
                ams_tags={},
                as_tags={"cv": "none"},
            ),
            ArcSet(
                instance=2,
                aar_value="i=2; r",
                ams_value="i=2; a=rsa-sha256",
                as_value="i=2; cv=pass",
                ams_tags={},
                as_tags={"cv": "pass"},
            ),
        ]
        assert _validate_chain_structure(sets) is None

    @pytest.mark.unit
    def test_i1_with_cv_pass_is_invalid(self) -> None:
        arc_set = ArcSet(
            instance=1,
            aar_value="i=1; r",
            ams_value="i=1; a=rsa-sha256",
            as_value="i=1; cv=pass",
            ams_tags={},
            as_tags={"cv": "pass"},
        )
        error = _validate_chain_structure([arc_set])
        assert error is not None
        assert "cv=pass" in error

    @pytest.mark.unit
    def test_cv_fail_in_chain(self) -> None:
        sets = [
            ArcSet(
                instance=1,
                aar_value="i=1; r",
                ams_value="i=1; a=rsa-sha256",
                as_value="i=1; cv=none",
                ams_tags={},
                as_tags={"cv": "none"},
            ),
            ArcSet(
                instance=2,
                aar_value="i=2; r",
                ams_value="i=2; a=rsa-sha256",
                as_value="i=2; cv=fail",
                ams_tags={},
                as_tags={"cv": "fail"},
            ),
        ]
        error = _validate_chain_structure(sets)
        assert error is not None
        assert "cv=fail" in error

    @pytest.mark.unit
    def test_i_gt_1_with_cv_none_is_invalid(self) -> None:
        sets = [
            ArcSet(
                instance=1,
                aar_value="i=1; r",
                ams_value="i=1",
                as_value="i=1; cv=none",
                ams_tags={},
                as_tags={"cv": "none"},
            ),
            ArcSet(
                instance=2,
                aar_value="i=2; r",
                ams_value="i=2",
                as_value="i=2; cv=none",
                ams_tags={},
                as_tags={"cv": "none"},
            ),
        ]
        error = _validate_chain_structure(sets)
        assert error is not None
        assert "cv=none" in error


# ---------------------------------------------------------------------------
# _parse_arc_sets() — structural parsing via IncomingMessage
# ---------------------------------------------------------------------------


class TestParseArcSets:
    @pytest.mark.unit
    def test_no_arc_headers(self) -> None:
        raw = _build_raw_message()
        msg = _make_message(raw)
        arc_sets, error = _parse_arc_sets(msg)
        assert arc_sets == []
        assert error is None

    @pytest.mark.unit
    def test_valid_single_set(self) -> None:
        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=pass",
                "ARC-Message-Signature: i=1; a=rsa-sha256; d=ex.com; s=s1;"
                " h=from:to; bh=abc; b=sig",
                "ARC-Seal: i=1; a=rsa-sha256; cv=none; d=ex.com; s=s1; b=sig",
            ]
        )
        msg = _make_message(raw)
        arc_sets, error = _parse_arc_sets(msg)
        assert error is None
        assert len(arc_sets) == 1
        assert arc_sets[0].instance == 1

    @pytest.mark.unit
    def test_missing_header_in_set(self) -> None:
        """A set with AAR and AMS but no AS should fail."""
        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=pass",
                "ARC-Message-Signature: i=1; a=rsa-sha256; d=ex.com; s=s1;"
                " h=from:to; bh=abc; b=sig",
            ]
        )
        msg = _make_message(raw)
        arc_sets, error = _parse_arc_sets(msg)
        assert error is not None
        assert "Missing" in error

    @pytest.mark.unit
    def test_gap_in_instances(self) -> None:
        """Instance numbers 1, 3 (gap at 2) should fail."""
        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=pass",
                "ARC-Message-Signature: i=1; a=rsa-sha256; d=ex.com; s=s1;"
                " h=from:to; bh=abc; b=sig",
                "ARC-Seal: i=1; a=rsa-sha256; cv=none; d=ex.com; s=s1; b=sig",
                "ARC-Authentication-Results: i=3; spf=pass",
                "ARC-Message-Signature: i=3; a=rsa-sha256; d=ex.com; s=s1;"
                " h=from:to; bh=abc; b=sig",
                "ARC-Seal: i=3; a=rsa-sha256; cv=pass; d=ex.com; s=s1; b=sig",
            ]
        )
        msg = _make_message(raw)
        arc_sets, error = _parse_arc_sets(msg)
        assert error is not None
        assert "Non-continuous" in error

    @pytest.mark.unit
    def test_duplicate_instance(self) -> None:
        """Duplicate i=1 ARC-Seal headers should fail."""
        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=pass",
                "ARC-Message-Signature: i=1; a=rsa-sha256; d=ex.com; s=s1;"
                " h=from:to; bh=abc; b=sig",
                "ARC-Seal: i=1; a=rsa-sha256; cv=none; d=ex.com; s=s1; b=sig1",
                "ARC-Seal: i=1; a=rsa-sha256; cv=none; d=ex.com; s=s1; b=sig2",
            ]
        )
        msg = _make_message(raw)
        arc_sets, error = _parse_arc_sets(msg)
        assert error is not None
        assert "Duplicate" in error


# ---------------------------------------------------------------------------
# Canonicalization helpers
# ---------------------------------------------------------------------------


class TestCanonicalization:
    @pytest.mark.unit
    def test_extract_body_crlf(self) -> None:
        raw = b"Subject: hi\r\n\r\nBody content"
        assert _extract_body(raw) == b"Body content"

    @pytest.mark.unit
    def test_extract_body_no_separator(self) -> None:
        raw = b"Subject: hi"
        assert _extract_body(raw) == b""

    @pytest.mark.unit
    def test_canonicalize_body_relaxed(self) -> None:
        body = b"Hello   World\t\tTest\r\n"
        result = _canonicalize_body(body, "relaxed")
        assert b"Hello World Test" in result
        assert result.endswith(b"\r\n")

    @pytest.mark.unit
    def test_canonicalize_body_simple(self) -> None:
        body = b"Hello\r\n\r\n\r\n"
        result = _canonicalize_body(body, "simple")
        assert result == b"Hello\r\n"

    @pytest.mark.unit
    def test_canonicalize_header_relaxed(self) -> None:
        result = _canonicalize_header_relaxed("ARC-Seal", "  i=1;  cv=none  ")
        assert result == "arc-seal:i=1; cv=none"


# ---------------------------------------------------------------------------
# _verify_rsa_signature() — with real crypto
# ---------------------------------------------------------------------------


class TestVerifyRsaSignature:
    @pytest.mark.unit
    def test_valid_signature(self) -> None:
        """Sign data with a real key and verify succeeds."""
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding, rsa

        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public_key = private_key.public_key()

        data = b"test data to sign"
        signature = private_key.sign(data, padding.PKCS1v15(), hashes.SHA256())
        sig_b64 = base64.b64encode(signature).decode()

        pub_der = public_key.public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        pub_b64 = base64.b64encode(pub_der).decode()

        assert _verify_rsa_signature(data, sig_b64, pub_b64) is True

    @pytest.mark.unit
    def test_invalid_signature(self) -> None:
        """Verification fails with a tampered signature."""
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa

        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public_key = private_key.public_key()
        pub_der = public_key.public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        pub_b64 = base64.b64encode(pub_der).decode()

        assert _verify_rsa_signature(b"data", "badsig==", pub_b64) is False

    @pytest.mark.unit
    def test_invalid_public_key(self) -> None:
        assert _verify_rsa_signature(b"data", "c2ln", "badkey") is False


# ---------------------------------------------------------------------------
# Full evaluate() tests — ArcFilter
# ---------------------------------------------------------------------------


class TestArcFilterEvaluate:
    """Integration-level tests for ArcFilter.evaluate() with mocked crypto."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_no_arc_headers_score_zero(self) -> None:
        """No ARC headers → score 0.0."""
        raw = _build_raw_message()
        msg = _make_message(raw)
        ctx = _make_context()

        filt = ArcFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.0
        assert result.action == FilterAction.CONTINUE
        assert result.details["arc_result"] == "none"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_valid_single_set_score_negative(self) -> None:
        """Valid single ARC set (i=1, cv=none) → score -1.0."""
        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=pass",
                "ARC-Message-Signature: i=1; a=rsa-sha256; c=relaxed/relaxed;"
                " d=fwd.example.com; s=sel1; h=from:to:subject;"
                " bh=PLACEHOLDER; b=PLACEHOLDER",
                "ARC-Seal: i=1; a=rsa-sha256; cv=none; d=fwd.example.com; s=sel1; b=PLACEHOLDER",
            ]
        )
        msg = _make_message(raw)
        ctx = _make_context()

        filt = ArcFilter()

        # Mock both AMS and Seal verification to pass
        with (
            patch(
                "filter_service.filters.arc._verify_ams",
                new_callable=AsyncMock,
                return_value=True,
            ),
            patch(
                "filter_service.filters.arc._verify_arc_seals",
                new_callable=AsyncMock,
                return_value=True,
            ),
        ):
            result = await filt.evaluate(msg, ctx)

        assert result.score == -1.0
        assert result.action == FilterAction.CONTINUE
        assert result.details["arc_result"] == "pass"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_valid_multi_instance_score_negative(self) -> None:
        """Valid multi-instance chain → score -1.0."""
        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=pass",
                "ARC-Message-Signature: i=1; a=rsa-sha256; c=relaxed/relaxed;"
                " d=fwd1.com; s=s1; h=from:to; bh=abc; b=sig1",
                "ARC-Seal: i=1; a=rsa-sha256; cv=none; d=fwd1.com; s=s1; b=sig1",
                "ARC-Authentication-Results: i=2; spf=pass",
                "ARC-Message-Signature: i=2; a=rsa-sha256; c=relaxed/relaxed;"
                " d=fwd2.com; s=s1; h=from:to; bh=abc; b=sig2",
                "ARC-Seal: i=2; a=rsa-sha256; cv=pass; d=fwd2.com; s=s1; b=sig2",
            ]
        )
        msg = _make_message(raw)
        ctx = _make_context()

        filt = ArcFilter()

        with (
            patch(
                "filter_service.filters.arc._verify_ams",
                new_callable=AsyncMock,
                return_value=True,
            ),
            patch(
                "filter_service.filters.arc._verify_arc_seals",
                new_callable=AsyncMock,
                return_value=True,
            ),
        ):
            result = await filt.evaluate(msg, ctx)

        assert result.score == -1.0
        assert result.details["arc_result"] == "pass"
        assert result.details["arc_instances"] == 2

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_cv_fail_in_chain_score_positive(self) -> None:
        """cv=fail in chain → score +0.5."""
        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=pass",
                "ARC-Message-Signature: i=1; a=rsa-sha256; d=ex.com; s=s1;"
                " h=from:to; bh=abc; b=sig",
                "ARC-Seal: i=1; a=rsa-sha256; cv=none; d=ex.com; s=s1; b=sig",
                "ARC-Authentication-Results: i=2; spf=fail",
                "ARC-Message-Signature: i=2; a=rsa-sha256; d=ex.com; s=s1;"
                " h=from:to; bh=abc; b=sig",
                "ARC-Seal: i=2; a=rsa-sha256; cv=fail; d=ex.com; s=s1; b=sig",
            ]
        )
        msg = _make_message(raw)
        ctx = _make_context()

        filt = ArcFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.5
        assert result.details["arc_result"] == "fail"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_gap_in_instances_score_positive(self) -> None:
        """Gap in instance numbers → score +0.5."""
        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=pass",
                "ARC-Message-Signature: i=1; a=rsa-sha256; d=ex.com; s=s1;"
                " h=from:to; bh=abc; b=sig",
                "ARC-Seal: i=1; a=rsa-sha256; cv=none; d=ex.com; s=s1; b=sig",
                "ARC-Authentication-Results: i=3; spf=pass",
                "ARC-Message-Signature: i=3; a=rsa-sha256; d=ex.com; s=s1;"
                " h=from:to; bh=abc; b=sig",
                "ARC-Seal: i=3; a=rsa-sha256; cv=pass; d=ex.com; s=s1; b=sig",
            ]
        )
        msg = _make_message(raw)
        ctx = _make_context()

        filt = ArcFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.5
        assert result.details["arc_result"] == "fail"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_duplicate_instance_score_positive(self) -> None:
        """Duplicate instance i=1 in ARC-Seal → score +0.5."""
        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=pass",
                "ARC-Message-Signature: i=1; a=rsa-sha256; d=ex.com; s=s1;"
                " h=from:to; bh=abc; b=sig",
                "ARC-Seal: i=1; a=rsa-sha256; cv=none; d=ex.com; s=s1; b=sig1",
                "ARC-Seal: i=1; a=rsa-sha256; cv=none; d=ex.com; s=s1; b=sig2",
            ]
        )
        msg = _make_message(raw)
        ctx = _make_context()

        filt = ArcFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.5
        assert result.details["arc_result"] == "fail"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_missing_header_in_set_score_positive(self) -> None:
        """Missing AS in set → score +0.5."""
        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=pass",
                "ARC-Message-Signature: i=1; a=rsa-sha256; d=ex.com; s=s1;"
                " h=from:to; bh=abc; b=sig",
            ]
        )
        msg = _make_message(raw)
        ctx = _make_context()

        filt = ArcFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.5
        assert result.details["arc_result"] == "fail"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_i1_with_cv_pass_score_positive(self) -> None:
        """i=1 with cv=pass → score +0.5."""
        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=pass",
                "ARC-Message-Signature: i=1; a=rsa-sha256; d=ex.com; s=s1;"
                " h=from:to; bh=abc; b=sig",
                "ARC-Seal: i=1; a=rsa-sha256; cv=pass; d=ex.com; s=s1; b=sig",
            ]
        )
        msg = _make_message(raw)
        ctx = _make_context()

        filt = ArcFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.5
        assert result.details["arc_result"] == "fail"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_over_50_arc_sets_score_positive(self) -> None:
        """More than 50 ARC sets → score +0.5."""
        headers: list[str] = []
        for i in range(1, 52):  # 51 sets
            cv = "none" if i == 1 else "pass"
            headers.extend(
                [
                    f"ARC-Authentication-Results: i={i}; spf=pass",
                    f"ARC-Message-Signature: i={i}; a=rsa-sha256; d=ex.com; s=s1;"
                    f" h=from:to; bh=abc; b=sig{i}",
                    f"ARC-Seal: i={i}; a=rsa-sha256; cv={cv}; d=ex.com; s=s1; b=sig{i}",
                ]
            )
        raw = _build_raw_message(extra_headers=headers)
        msg = _make_message(raw)
        ctx = _make_context()

        filt = ArcFilter()
        result = await filt.evaluate(msg, ctx)

        assert result.score == 0.5
        assert result.details["arc_result"] == "fail"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_ams_verification_failure_score_positive(self) -> None:
        """AMS signature verification fails → score +0.5."""
        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=pass",
                "ARC-Message-Signature: i=1; a=rsa-sha256; c=relaxed/relaxed;"
                " d=fwd.example.com; s=sel1; h=from:to:subject;"
                " bh=badhash; b=badsig",
                "ARC-Seal: i=1; a=rsa-sha256; cv=none; d=fwd.example.com; s=sel1; b=sealsig",
            ]
        )
        msg = _make_message(raw)
        ctx = _make_context()

        filt = ArcFilter()

        with patch(
            "filter_service.filters.arc._verify_ams",
            new_callable=AsyncMock,
            return_value=False,
        ):
            result = await filt.evaluate(msg, ctx)

        assert result.score == 0.5
        assert result.details["arc_result"] == "fail"
        assert "ams" in result.details.get("reason", "").lower()

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_seal_verification_failure_score_positive(self) -> None:
        """ARC-Seal verification fails → score +0.5."""
        raw = _build_raw_message(
            extra_headers=[
                "ARC-Authentication-Results: i=1; spf=pass",
                "ARC-Message-Signature: i=1; a=rsa-sha256; c=relaxed/relaxed;"
                " d=fwd.example.com; s=sel1; h=from:to:subject;"
                " bh=abc; b=sig",
                "ARC-Seal: i=1; a=rsa-sha256; cv=none; d=fwd.example.com; s=sel1; b=sealsig",
            ]
        )
        msg = _make_message(raw)
        ctx = _make_context()

        filt = ArcFilter()

        with (
            patch(
                "filter_service.filters.arc._verify_ams",
                new_callable=AsyncMock,
                return_value=True,
            ),
            patch(
                "filter_service.filters.arc._verify_arc_seals",
                new_callable=AsyncMock,
                return_value=False,
            ),
        ):
            result = await filt.evaluate(msg, ctx)

        assert result.score == 0.5
        assert result.details["arc_result"] == "fail"
        assert "seal" in result.details.get("reason", "").lower()

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_always_returns_continue(self) -> None:
        """ARC filter should always return CONTINUE regardless of result."""
        raw = _build_raw_message()
        msg = _make_message(raw)
        ctx = _make_context()

        filt = ArcFilter()
        result = await filt.evaluate(msg, ctx)
        assert result.action == FilterAction.CONTINUE

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_initialize_and_shutdown(self) -> None:
        """initialize() and shutdown() are no-ops."""
        filt = ArcFilter()
        await filt.initialize()
        await filt.shutdown()


# ---------------------------------------------------------------------------
# _build_seal_data() — canonical data for ARC-Seal signing
# ---------------------------------------------------------------------------


class TestBuildSealData:
    @pytest.mark.unit
    def test_single_set_seal_data(self) -> None:
        """Seal data for a single set includes AAR, AMS, AS with b= emptied."""
        arc_set = ArcSet(
            instance=1,
            aar_value="i=1; spf=pass",
            ams_value="i=1; a=rsa-sha256; b=signature_data",
            as_value="i=1; a=rsa-sha256; cv=none; b=seal_sig",
            ams_tags={},
            as_tags={"cv": "none"},
        )
        data = _build_seal_data([arc_set])
        decoded = data.decode()

        # Should contain all three header types
        assert "arc-authentication-results:" in decoded
        assert "arc-message-signature:" in decoded
        assert "arc-seal:" in decoded
        # The b= in the last AS should be emptied
        assert "b=seal_sig" not in decoded

    @pytest.mark.unit
    def test_multi_set_preserves_order(self) -> None:
        """Multiple sets are included in instance order."""
        sets = [
            ArcSet(
                instance=1,
                aar_value="i=1; r1",
                ams_value="i=1; ams1; b=s1",
                as_value="i=1; cv=none; b=seal1",
                ams_tags={},
                as_tags={"cv": "none"},
            ),
            ArcSet(
                instance=2,
                aar_value="i=2; r2",
                ams_value="i=2; ams2; b=s2",
                as_value="i=2; cv=pass; b=seal2",
                ams_tags={},
                as_tags={"cv": "pass"},
            ),
        ]
        data = _build_seal_data(sets)
        decoded = data.decode()

        # Only the LAST AS should have b= emptied
        assert "b=seal1" in decoded  # First AS is preserved
        assert "b=seal2" not in decoded  # Last AS has b= emptied
