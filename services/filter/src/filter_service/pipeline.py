"""Filter pipeline engine — core types, protocol, and sequential pipeline execution.

Defines the SpamFilter Protocol, data classes for filter I/O, and the
FilterPipeline that orchestrates sequential filter execution with
score accumulation and threshold-based verdicts.
"""

import asyncio
import email
import email.message
import logging
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol, runtime_checkable

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class FilterAction(str, Enum):
    """Action a filter can return to control pipeline flow."""

    CONTINUE = "continue"
    ACCEPT = "accept"
    REJECT = "reject"
    QUARANTINE = "quarantine"


class Verdict(str, Enum):
    """Final verdict after the full pipeline has run."""

    ACCEPT = "accept"
    QUARANTINE = "quarantine"
    REJECT = "reject"


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FilterResult:
    """Result produced by a single filter's evaluate() call."""

    score: float
    action: FilterAction
    reason: str
    details: dict[str, Any] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class IncomingMessage:
    """Represents an inbound email ready for filter evaluation.

    Attributes:
        message_id: Unique ID assigned by smtp-inbound.
        sender: Envelope sender (MAIL FROM).
        recipients: Per-recipient dicts with address, mailbox_id, folder.
        raw: Raw message bytes.
        sender_ip: IP address of the connecting client.
        helo_domain: HELO/EHLO domain.
        headers: Parsed email.message.Message for header access.
        subject: Extracted subject line (convenience).
        size: Raw message size in bytes.
    """

    message_id: str
    sender: str
    recipients: list[dict[str, str]]
    raw: bytes
    sender_ip: str
    helo_domain: str
    headers: email.message.Message
    subject: str
    size: int


@dataclass
class FilterContext:
    """Context passed to each filter during evaluation.

    Attributes:
        config: Global filter configuration dict.
        previous_results: Results from filters that already ran.
        filter_config: Per-filter configuration section.
        sender_ip: Convenience reference.
        sender_domain: Domain part of the envelope sender.
        helo_domain: HELO/EHLO domain from the SMTP session.
        correlation_id: Unique ID for log correlation.
    """

    config: dict[str, Any]
    previous_results: list[tuple[str, FilterResult]]
    filter_config: dict[str, Any]
    sender_ip: str
    sender_domain: str
    helo_domain: str
    correlation_id: str


@dataclass
class PipelineResult:
    """Aggregate result after all filters have run.

    Attributes:
        total_score: Weighted sum of all filter scores.
        verdict: Final accept / quarantine / reject decision.
        filter_results: Ordered list of (filter_name, FilterResult) pairs.
        added_headers: Merged headers from all filters.
        recipients: Per-recipient delivery targets with folder adjusted by verdict.
    """

    total_score: float
    verdict: Verdict
    filter_results: list[tuple[str, FilterResult]]
    added_headers: dict[str, str]
    recipients: list[dict[str, str]]


# ---------------------------------------------------------------------------
# SpamFilter Protocol
# ---------------------------------------------------------------------------


@runtime_checkable
class SpamFilter(Protocol):
    """Protocol that every built-in and custom filter must satisfy."""

    name: str
    weight: float

    async def initialize(self) -> None: ...

    async def evaluate(self, message: IncomingMessage, context: FilterContext) -> FilterResult: ...

    async def shutdown(self) -> None: ...


# ---------------------------------------------------------------------------
# FilterPipeline
# ---------------------------------------------------------------------------


class FilterPipeline:
    """Orchestrates sequential filter execution and score-based verdicts.

    Filters are executed in order. If any filter returns ``REJECT``, the
    pipeline stops immediately. After all filters have run the cumulative
    weighted score is compared against ``spam_threshold`` and
    ``quarantine_threshold`` to determine the final verdict.

    Parameters:
        filters: Ordered list of filter instances.
        config: Global filter configuration dict (thresholds, etc.).
        per_filter_timeout: Seconds allowed per-filter evaluate() call.
    """

    def __init__(
        self,
        filters: list[SpamFilter],
        config: dict[str, Any],
        per_filter_timeout: float = 10.0,
    ) -> None:
        self._filters = filters
        self._config = config
        self._per_filter_timeout = per_filter_timeout

    @property
    def filters(self) -> list[SpamFilter]:
        return self._filters

    # ------------------------------------------------------------------
    # Process
    # ------------------------------------------------------------------

    async def process(self, message: IncomingMessage) -> PipelineResult:
        """Run the full filter pipeline on *message*.

        Returns:
            A :class:`PipelineResult` containing the verdict and all
            intermediate results.
        """
        correlation_id = message.message_id or uuid.uuid4().hex
        sender_domain = _extract_domain(message.sender)
        results: list[tuple[str, FilterResult]] = []
        added_headers: dict[str, str] = {}
        forced_reject = False

        for filt in self._filters:
            filter_config = self._get_filter_config(filt.name)
            ctx = FilterContext(
                config=self._config,
                previous_results=list(results),
                filter_config=filter_config,
                sender_ip=message.sender_ip,
                sender_domain=sender_domain,
                helo_domain=message.helo_domain,
                correlation_id=correlation_id,
            )

            try:
                result = await asyncio.wait_for(
                    filt.evaluate(message, ctx),
                    timeout=self._per_filter_timeout,
                )
            except TimeoutError:
                logger.warning(
                    "Filter %s timed out after %.1fs — skipping",
                    filt.name,
                    self._per_filter_timeout,
                    extra={"correlation_id": correlation_id},
                )
                result = FilterResult(
                    score=0.0,
                    action=FilterAction.CONTINUE,
                    reason=f"Timeout after {self._per_filter_timeout}s",
                )
            except Exception:
                logger.exception(
                    "Filter %s raised — skipping",
                    filt.name,
                    extra={"correlation_id": correlation_id},
                )
                result = FilterResult(
                    score=0.0,
                    action=FilterAction.CONTINUE,
                    reason="Filter error — skipped",
                )

            results.append((filt.name, result))
            added_headers.update(result.headers)

            if result.action == FilterAction.REJECT:
                logger.info(
                    "Filter %s returned REJECT: %s",
                    filt.name,
                    result.reason,
                    extra={"correlation_id": correlation_id},
                )
                forced_reject = True
                break

        # --- Compute weighted score ---
        total_score = self._compute_score(results)

        # --- Determine verdict ---
        verdict = Verdict.REJECT if forced_reject else self._determine_verdict(total_score)

        # --- Adjust recipient folders based on verdict ---
        folder = _verdict_folder(verdict)
        adjusted_recipients = [{**r, "folder": folder} for r in message.recipients]

        logger.info(
            "Pipeline complete: score=%.2f verdict=%s filters=%d",
            total_score,
            verdict.value,
            len(results),
            extra={"correlation_id": correlation_id},
        )

        return PipelineResult(
            total_score=total_score,
            verdict=verdict,
            filter_results=results,
            added_headers=added_headers,
            recipients=adjusted_recipients,
        )

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _compute_score(self, results: list[tuple[str, FilterResult]]) -> float:
        """Sum ``score * weight`` for every filter that produced a result."""
        total = 0.0
        weight_map = {f.name: f.weight for f in self._filters}
        for name, result in results:
            weight = weight_map.get(name, 1.0)
            total += result.score * weight
        return total

    def _determine_verdict(self, total_score: float) -> Verdict:
        spam_threshold: float = self._config.get("spam_threshold", 5.0)
        quarantine_threshold: float = self._config.get("quarantine_threshold", 3.0)

        if total_score >= spam_threshold:
            return Verdict.REJECT
        if total_score >= quarantine_threshold:
            return Verdict.QUARANTINE
        return Verdict.ACCEPT

    def _get_filter_config(self, filter_name: str) -> dict[str, Any]:
        """Extract per-filter config from the pipeline config list."""
        pipeline: list[dict[str, Any]] = self._config.get("pipeline", [])
        for entry in pipeline:
            if entry.get("name") == filter_name:
                return entry.get("config", {})
        return {}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _extract_domain(address: str) -> str:
    """Return the domain part of an email address, or empty string."""
    if "@" in address:
        return address.rsplit("@", 1)[1].lower()
    return ""


def _verdict_folder(verdict: Verdict) -> str:
    """Map a verdict to the IMAP folder name for delivery."""
    match verdict:
        case Verdict.ACCEPT:
            return "INBOX"
        case Verdict.QUARANTINE:
            return "Junk"
        case Verdict.REJECT:
            return "INBOX"  # Rejected mail stored for audit; folder is informational


def parse_incoming_message(data: dict[str, Any]) -> IncomingMessage:
    """Construct an :class:`IncomingMessage` from the Kafka message dict.

    The *raw* field in the Kafka message is base64-encoded.
    """
    import base64

    raw_b64: str = data.get("raw", "")
    raw_bytes = base64.b64decode(raw_b64) if raw_b64 else b""
    parsed = email.message_from_bytes(raw_bytes)
    subject = parsed.get("Subject", "") or ""

    return IncomingMessage(
        message_id=data.get("message_id", uuid.uuid4().hex),
        sender=data.get("sender", ""),
        recipients=data.get("recipients", []),
        raw=raw_bytes,
        sender_ip=data.get("sender_ip", ""),
        helo_domain=data.get("helo_domain", ""),
        headers=parsed,
        subject=subject,
        size=data.get("size", len(raw_bytes)),
    )
