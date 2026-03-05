"""Unit tests for filter_service.pipeline — core types, helpers, and FilterPipeline."""

from __future__ import annotations

import asyncio
import base64
import email
import email.message
from typing import Any

import pytest

from filter_service.pipeline import (
    FilterAction,
    FilterContext,
    FilterPipeline,
    FilterResult,
    IncomingMessage,
    Verdict,
    _extract_domain,
    _verdict_folder,
    parse_incoming_message,
)

# ---------------------------------------------------------------------------
# Fixtures & helpers
# ---------------------------------------------------------------------------


def _make_message(
    *,
    sender: str = "user@example.com",
    recipients: list[dict[str, str]] | None = None,
    raw: bytes = b"Subject: hi\r\n\r\nHello",
    sender_ip: str = "1.2.3.4",
    helo_domain: str = "example.com",
    message_id: str = "test-msg-1",
    subject: str = "hi",
) -> IncomingMessage:
    return IncomingMessage(
        message_id=message_id,
        sender=sender,
        recipients=recipients
        or [{"address": "dest@example.com", "mailbox_id": "m1", "folder": "INBOX"}],
        raw=raw,
        sender_ip=sender_ip,
        helo_domain=helo_domain,
        headers=email.message_from_bytes(raw),
        subject=subject,
        size=len(raw),
    )


class _StubFilter:
    """Minimal SpamFilter implementation for testing."""

    def __init__(
        self,
        name: str = "stub",
        weight: float = 1.0,
        result: FilterResult | None = None,
        *,
        delay: float = 0.0,
        raise_exc: Exception | None = None,
    ) -> None:
        self.name = name
        self.weight = weight
        self._result = result or FilterResult(score=0.0, action=FilterAction.CONTINUE, reason="ok")
        self._delay = delay
        self._raise_exc = raise_exc

    async def initialize(self) -> None:
        pass

    async def evaluate(self, message: IncomingMessage, context: FilterContext) -> FilterResult:
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._raise_exc:
            raise self._raise_exc
        return self._result

    async def shutdown(self) -> None:
        pass


# ===========================================================================
# _extract_domain()
# ===========================================================================


class TestExtractDomain:
    @pytest.mark.unit
    def test_normal_email(self) -> None:
        assert _extract_domain("user@Example.COM") == "example.com"

    @pytest.mark.unit
    def test_no_at_sign(self) -> None:
        assert _extract_domain("nope") == ""

    @pytest.mark.unit
    def test_empty_string(self) -> None:
        assert _extract_domain("") == ""

    @pytest.mark.unit
    def test_multiple_at_signs(self) -> None:
        """rsplit should take the last @ as the delimiter."""
        assert _extract_domain("a@b@domain.com") == "domain.com"


# ===========================================================================
# _verdict_folder()
# ===========================================================================


class TestVerdictFolder:
    @pytest.mark.unit
    def test_accept_maps_to_inbox(self) -> None:
        assert _verdict_folder(Verdict.ACCEPT) == "INBOX"

    @pytest.mark.unit
    def test_quarantine_maps_to_junk(self) -> None:
        assert _verdict_folder(Verdict.QUARANTINE) == "Junk"

    @pytest.mark.unit
    def test_reject_maps_to_inbox(self) -> None:
        """Rejected mail stored for audit; folder is INBOX per implementation."""
        assert _verdict_folder(Verdict.REJECT) == "INBOX"


# ===========================================================================
# parse_incoming_message()
# ===========================================================================


class TestParseIncomingMessage:
    @pytest.mark.unit
    def test_valid_dict_with_base64_raw(self) -> None:
        raw = b"From: alice@example.com\r\nSubject: Test\r\n\r\nBody"
        data: dict[str, Any] = {
            "message_id": "msg-42",
            "sender": "alice@example.com",
            "recipients": [{"address": "bob@example.com"}],
            "raw": base64.b64encode(raw).decode(),
            "sender_ip": "10.0.0.1",
            "helo_domain": "mx.example.com",
            "size": 999,
        }
        msg = parse_incoming_message(data)

        assert msg.message_id == "msg-42"
        assert msg.sender == "alice@example.com"
        assert msg.raw == raw
        assert msg.sender_ip == "10.0.0.1"
        assert msg.helo_domain == "mx.example.com"
        assert msg.subject == "Test"
        assert msg.size == 999

    @pytest.mark.unit
    def test_missing_fields_use_defaults(self) -> None:
        msg = parse_incoming_message({})

        # message_id should be auto-generated (uuid hex)
        assert len(msg.message_id) == 32  # uuid4 hex
        assert msg.sender == ""
        assert msg.recipients == []
        assert msg.raw == b""
        assert msg.sender_ip == ""
        assert msg.helo_domain == ""
        assert msg.subject == ""
        # size defaults to len(raw) == 0
        assert msg.size == 0

    @pytest.mark.unit
    def test_header_extraction(self) -> None:
        raw = b"From: sender@test.com\r\nTo: dest@test.com\r\nSubject: Hello World\r\n\r\nbody"
        data: dict[str, Any] = {
            "raw": base64.b64encode(raw).decode(),
        }
        msg = parse_incoming_message(data)
        assert msg.headers["From"] == "sender@test.com"
        assert msg.headers["To"] == "dest@test.com"
        assert msg.subject == "Hello World"

    @pytest.mark.unit
    def test_empty_raw_produces_empty_headers(self) -> None:
        data: dict[str, Any] = {"raw": ""}
        msg = parse_incoming_message(data)
        assert msg.raw == b""
        assert msg.subject == ""


# ===========================================================================
# FilterPipeline._determine_verdict()
# ===========================================================================


class TestDetermineVerdict:
    """Tests for FilterPipeline._determine_verdict via a pipeline instance."""

    def _make_pipeline(
        self,
        spam_threshold: float = 5.0,
        quarantine_threshold: float = 3.0,
    ) -> FilterPipeline:
        return FilterPipeline(
            filters=[],
            config={
                "spam_threshold": spam_threshold,
                "quarantine_threshold": quarantine_threshold,
            },
        )

    @pytest.mark.unit
    def test_score_below_quarantine_returns_accept(self) -> None:
        pipeline = self._make_pipeline()
        assert pipeline._determine_verdict(2.9) == Verdict.ACCEPT

    @pytest.mark.unit
    def test_score_at_quarantine_returns_quarantine(self) -> None:
        pipeline = self._make_pipeline()
        assert pipeline._determine_verdict(3.0) == Verdict.QUARANTINE

    @pytest.mark.unit
    def test_score_between_quarantine_and_spam_returns_quarantine(self) -> None:
        pipeline = self._make_pipeline()
        assert pipeline._determine_verdict(4.5) == Verdict.QUARANTINE

    @pytest.mark.unit
    def test_score_at_spam_returns_reject(self) -> None:
        pipeline = self._make_pipeline()
        assert pipeline._determine_verdict(5.0) == Verdict.REJECT

    @pytest.mark.unit
    def test_score_above_spam_returns_reject(self) -> None:
        pipeline = self._make_pipeline()
        assert pipeline._determine_verdict(10.0) == Verdict.REJECT

    @pytest.mark.unit
    def test_zero_score_returns_accept(self) -> None:
        pipeline = self._make_pipeline()
        assert pipeline._determine_verdict(0.0) == Verdict.ACCEPT

    @pytest.mark.unit
    def test_negative_score_returns_accept(self) -> None:
        pipeline = self._make_pipeline()
        assert pipeline._determine_verdict(-2.0) == Verdict.ACCEPT

    @pytest.mark.unit
    def test_default_thresholds_when_config_empty(self) -> None:
        pipeline = FilterPipeline(filters=[], config={})
        # defaults: spam=5.0, quarantine=3.0
        assert pipeline._determine_verdict(2.9) == Verdict.ACCEPT
        assert pipeline._determine_verdict(3.0) == Verdict.QUARANTINE
        assert pipeline._determine_verdict(5.0) == Verdict.REJECT


# ===========================================================================
# FilterPipeline.process()
# ===========================================================================


class TestFilterPipelineProcess:
    @pytest.mark.unit
    async def test_clean_message_all_continue(self) -> None:
        """All filters return CONTINUE with 0 score → ACCEPT."""
        filters = [
            _StubFilter(name="f1", weight=1.0),
            _StubFilter(name="f2", weight=1.0),
        ]
        pipeline = FilterPipeline(filters=filters, config={})
        msg = _make_message()

        result = await pipeline.process(msg)

        assert result.verdict == Verdict.ACCEPT
        assert result.total_score == 0.0
        assert len(result.filter_results) == 2
        assert result.recipients[0]["folder"] == "INBOX"

    @pytest.mark.unit
    async def test_one_filter_returns_reject_stops_pipeline(self) -> None:
        """A REJECT action should stop the pipeline and force REJECT verdict."""
        reject_result = FilterResult(score=1.0, action=FilterAction.REJECT, reason="bad")
        filters = [
            _StubFilter(name="f1", result=reject_result, weight=1.0),
            _StubFilter(
                name="f2",
                result=FilterResult(score=0.0, action=FilterAction.CONTINUE, reason="ok"),
                weight=1.0,
            ),
        ]
        pipeline = FilterPipeline(filters=filters, config={})
        msg = _make_message()

        result = await pipeline.process(msg)

        assert result.verdict == Verdict.REJECT
        # Only the first filter should have run
        assert len(result.filter_results) == 1
        assert result.filter_results[0][0] == "f1"

    @pytest.mark.unit
    async def test_filter_timeout_skips_filter(self) -> None:
        """A filter that exceeds per_filter_timeout should be skipped with 0 score."""
        slow_filter = _StubFilter(name="slow", delay=5.0, weight=1.0)
        fast_filter = _StubFilter(
            name="fast",
            result=FilterResult(score=0.0, action=FilterAction.CONTINUE, reason="ok"),
            weight=1.0,
        )
        pipeline = FilterPipeline(
            filters=[slow_filter, fast_filter],
            config={},
            per_filter_timeout=0.01,  # Very short timeout
        )
        msg = _make_message()

        result = await pipeline.process(msg)

        assert result.verdict == Verdict.ACCEPT
        assert len(result.filter_results) == 2
        # The timed-out filter should have score 0 and reason mentioning timeout
        slow_name, slow_result = result.filter_results[0]
        assert slow_name == "slow"
        assert slow_result.score == 0.0
        assert "Timeout" in slow_result.reason

    @pytest.mark.unit
    async def test_filter_exception_skips_filter(self) -> None:
        """A filter that raises an exception should be skipped with 0 score."""
        error_filter = _StubFilter(name="broken", raise_exc=RuntimeError("boom"), weight=1.0)
        ok_filter = _StubFilter(name="ok", weight=1.0)
        pipeline = FilterPipeline(filters=[error_filter, ok_filter], config={})
        msg = _make_message()

        result = await pipeline.process(msg)

        assert result.verdict == Verdict.ACCEPT
        assert len(result.filter_results) == 2
        broken_name, broken_result = result.filter_results[0]
        assert broken_name == "broken"
        assert broken_result.score == 0.0
        assert "error" in broken_result.reason.lower() or "skipped" in broken_result.reason.lower()

    @pytest.mark.unit
    async def test_weighted_scoring(self) -> None:
        """Verify scores are multiplied by filter weight."""
        f1 = _StubFilter(
            name="f1",
            weight=2.0,
            result=FilterResult(score=1.5, action=FilterAction.CONTINUE, reason="ok"),
        )
        f2 = _StubFilter(
            name="f2",
            weight=0.5,
            result=FilterResult(score=2.0, action=FilterAction.CONTINUE, reason="ok"),
        )
        pipeline = FilterPipeline(filters=[f1, f2], config={})
        msg = _make_message()

        result = await pipeline.process(msg)

        # 1.5 * 2.0 + 2.0 * 0.5 = 3.0 + 1.0 = 4.0
        assert result.total_score == pytest.approx(4.0)

    @pytest.mark.unit
    async def test_headers_merged_from_all_filters(self) -> None:
        """Headers from each filter are merged into the PipelineResult."""
        f1 = _StubFilter(
            name="f1",
            result=FilterResult(
                score=0.0,
                action=FilterAction.CONTINUE,
                reason="ok",
                headers={"X-Spam-F1": "clean"},
            ),
        )
        f2 = _StubFilter(
            name="f2",
            result=FilterResult(
                score=0.0,
                action=FilterAction.CONTINUE,
                reason="ok",
                headers={"X-Spam-F2": "clean"},
            ),
        )
        pipeline = FilterPipeline(filters=[f1, f2], config={})
        msg = _make_message()

        result = await pipeline.process(msg)

        assert "X-Spam-F1" in result.added_headers
        assert "X-Spam-F2" in result.added_headers

    @pytest.mark.unit
    async def test_quarantine_verdict_sets_junk_folder(self) -> None:
        """Recipients should have folder set to Junk for quarantine verdict."""
        f = _StubFilter(
            name="f1",
            weight=1.0,
            result=FilterResult(score=4.0, action=FilterAction.CONTINUE, reason="spammy"),
        )
        pipeline = FilterPipeline(
            filters=[f],
            config={"spam_threshold": 5.0, "quarantine_threshold": 3.0},
        )
        msg = _make_message()

        result = await pipeline.process(msg)

        assert result.verdict == Verdict.QUARANTINE
        assert all(r["folder"] == "Junk" for r in result.recipients)

    @pytest.mark.unit
    async def test_process_with_no_filters(self) -> None:
        """An empty filter list should still produce ACCEPT with score 0."""
        pipeline = FilterPipeline(filters=[], config={})
        msg = _make_message()

        result = await pipeline.process(msg)

        assert result.verdict == Verdict.ACCEPT
        assert result.total_score == 0.0
        assert len(result.filter_results) == 0
