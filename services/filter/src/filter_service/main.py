"""Spam filter pipeline service entry point.

Consumes messages from Kafka ``mail.inbound``, runs the spam filter
pipeline, delivers messages to recipient mailboxes, and publishes
results to ``mail.filtered`` for audit/replay.

Lifecycle:
1. Load infrastructure connections (DB, Redis, Kafka).
2. Load filter pipeline configuration from DB ``server_config``.
3. Initialise filter instances.
4. Start ConfigWatcher for hot-reload of filter settings.
5. Consume from ``mail.inbound`` in a loop.
6. Graceful shutdown on SIGTERM / SIGINT.
"""

import asyncio
import base64
import contextlib
import logging
import pathlib
import signal
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filter_service.delivery import deliver_message
from filter_service.filters.arc import ArcFilter
from filter_service.filters.body import BodyFilter
from filter_service.filters.dkim import DkimFilter
from filter_service.filters.dmarc import DmarcFilter, strip_own_auth_results
from filter_service.filters.fcrdns import FcrdnsFilter
from filter_service.filters.header import HeaderFilter
from filter_service.filters.rate_limit import RateLimitFilter
from filter_service.filters.rbl import RblFilter
from filter_service.filters.spf import SpfFilter
from filter_service.filters.url import UrlFilter
from filter_service.loader import load_filters_from_config
from filter_service.pipeline import (
    FilterPipeline,
    PipelineResult,
    SpamFilter,
    parse_incoming_message,
)
from mail_common.config import BaseConfig
from mail_common.config_watcher import ConfigWatcher
from mail_common.database import create_engine, create_session_factory
from mail_common.kafka import create_consumer, create_producer, publish
from mail_common.logging import setup_logging
from mail_common.models.config import ServerConfig
from mail_common.redis import create_redis_pool

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Service-specific config
# ---------------------------------------------------------------------------


class FilterServiceConfig(BaseConfig):
    """Filter service configuration (environment variables).

    Business-level filter settings (thresholds, weights, pipeline order)
    are stored in the DB ``server_config`` table and loaded at startup.
    """

    filter_consumer_group: str = "filter-group"
    filter_inbound_topic: str = "mail.inbound"
    filter_filtered_topic: str = "mail.filtered"
    filter_healthcheck_path: str = "/tmp/filter-healthy"

    model_config = {"env_prefix": "", "case_sensitive": False}


# ---------------------------------------------------------------------------
# Built-in filter registry
# ---------------------------------------------------------------------------

BUILTIN_FILTERS: dict[str, type] = {
    "fcrdns": FcrdnsFilter,
    "spf": SpfFilter,
    "dkim": DkimFilter,
    "dmarc": DmarcFilter,
    "arc": ArcFilter,
    "rbl": RblFilter,
    "header": HeaderFilter,
    "body": BodyFilter,
    "url": UrlFilter,
    "rate_limit": RateLimitFilter,
}


# ---------------------------------------------------------------------------
# Config loading from DB
# ---------------------------------------------------------------------------


async def load_filter_config(
    session_factory: async_sessionmaker[AsyncSession],
) -> dict[str, Any]:
    """Load the ``filter`` namespace config from the ``server_config`` table.

    Returns a merged dict of all keys in the ``filter`` namespace.
    If no config exists in DB, returns sensible defaults.
    """
    config: dict[str, Any] = {}

    async with session_factory() as session:
        result = await session.execute(
            select(ServerConfig).where(ServerConfig.namespace == "filter")
        )
        rows = result.scalars().all()

        for row in rows:
            config[row.key] = row.value

    # Apply defaults if not set
    config.setdefault("enabled", True)
    config.setdefault("spam_threshold", 5.0)
    config.setdefault("quarantine_threshold", 3.0)
    config.setdefault("per_filter_timeout_seconds", 10.0)
    config.setdefault(
        "pipeline",
        [
            {"name": "fcrdns", "enabled": True, "weight": 1.0},
            {"name": "spf", "enabled": True, "weight": 1.0},
            {"name": "dkim", "enabled": True, "weight": 1.0},
            {"name": "dmarc", "enabled": True, "weight": 1.5},
            {"name": "arc", "enabled": True, "weight": 0.5},
            {
                "name": "rbl",
                "enabled": True,
                "weight": 2.0,
                "config": {
                    "lists": ["zen.spamhaus.org", "bl.spamcop.net"],
                    "timeout": 5,
                    "max_hits_score": 5.0,
                },
            },
            {"name": "header", "enabled": True, "weight": 0.5},
            {"name": "body", "enabled": True, "weight": 1.0},
            {"name": "url", "enabled": True, "weight": 1.0},
            {"name": "rate_limit", "enabled": True, "weight": 1.0},
        ],
    )

    return config


async def build_pipeline(
    filter_config: dict[str, Any],
) -> FilterPipeline:
    """Build a :class:`FilterPipeline` from the loaded config."""
    pipeline_entries: list[dict[str, Any]] = filter_config.get("pipeline", [])
    per_filter_timeout: float = float(filter_config.get("per_filter_timeout_seconds", 10.0))

    filters: list[SpamFilter] = await load_filters_from_config(pipeline_entries, BUILTIN_FILTERS)

    logger.info(
        "Filter pipeline built with %d active filters: %s",
        len(filters),
        [f.name for f in filters],
    )

    return FilterPipeline(
        filters=filters,
        config=filter_config,
        per_filter_timeout=per_filter_timeout,
    )


# ---------------------------------------------------------------------------
# Message processing
# ---------------------------------------------------------------------------


async def process_message(
    data: dict[str, Any],
    pipeline: FilterPipeline,
    session_factory: async_sessionmaker[AsyncSession],
    redis: Any,
    producer: Any,
    service_config: FilterServiceConfig,
    filter_config: dict[str, Any],
) -> None:
    """Process a single inbound message through the filter pipeline.

    Steps:
    1. Parse the Kafka message into an IncomingMessage.
    2. Strip pre-existing Authentication-Results from our domain.
    3. Run the filter pipeline.
    4. Deliver the message to recipient mailboxes.
    5. Publish the result to ``mail.filtered`` for audit.
    """
    correlation_id = data.get("message_id", "unknown")
    logger.info(
        "Processing message %s from %s",
        correlation_id,
        data.get("sender", "?"),
        extra={"correlation_id": correlation_id},
    )

    try:
        # Strip pre-existing Authentication-Results from our domain
        hostname = service_config.mail_hostname
        raw_b64 = data.get("raw", "")
        if raw_b64:
            raw_bytes = base64.b64decode(raw_b64)
            cleaned_raw = strip_own_auth_results(raw_bytes, hostname)
            data["raw"] = base64.b64encode(cleaned_raw).decode()

        # Parse incoming message
        message = parse_incoming_message(data)

        # Run pipeline
        result: PipelineResult = await pipeline.process(message)

        logger.info(
            "Message %s: verdict=%s score=%.2f",
            correlation_id,
            result.verdict.value,
            result.total_score,
            extra={"correlation_id": correlation_id},
        )

        # Deliver to mailboxes
        delivery_results = await deliver_message(
            pipeline_result=result,
            sender=message.sender,
            recipients=result.recipients,
            raw=message.raw,
            size=message.size,
            session_factory=session_factory,
            redis=redis,
            correlation_id=correlation_id,
        )

        # Publish to mail.filtered for audit/replay
        await publish(
            producer,
            service_config.filter_filtered_topic,
            key=correlation_id,
            data={
                "message_id": correlation_id,
                "sender": message.sender,
                "recipients": result.recipients,
                "verdict": result.verdict.value,
                "total_score": result.total_score,
                "filter_results": [
                    {
                        "filter": name,
                        "score": fr.score,
                        "action": fr.action.value,
                        "reason": fr.reason,
                    }
                    for name, fr in result.filter_results
                ],
                "delivery_results": delivery_results,
                "added_headers": result.added_headers,
                "processed_at": datetime.now(UTC).isoformat(),
            },
        )

    except Exception:
        logger.exception(
            "Error processing message %s — fail-open (accepting)",
            correlation_id,
            extra={"correlation_id": correlation_id},
        )


# ---------------------------------------------------------------------------
# Config hot-reload callback
# ---------------------------------------------------------------------------


class PipelineHolder:
    """Mutable container for the active pipeline, supporting hot-reload."""

    def __init__(self, pipeline: FilterPipeline, config: dict[str, Any]) -> None:
        self.pipeline = pipeline
        self.config = config


async def _on_filter_config_change(
    holder: PipelineHolder,
    session_factory: async_sessionmaker[AsyncSession],
    key: str,
    new_value: Any,
    old_value: Any,
) -> None:
    """Handle a config change event in the ``filter`` namespace.

    Reloads the full filter pipeline to pick up new settings.
    """
    logger.info(
        "Filter config changed: key=%s — rebuilding pipeline",
        key,
    )
    try:
        new_config = await load_filter_config(session_factory)
        new_pipeline = await build_pipeline(new_config)

        # Shutdown old filters
        for filt in holder.pipeline.filters:
            try:
                await filt.shutdown()
            except Exception:
                logger.warning("Error shutting down filter %s", filt.name, exc_info=True)

        holder.pipeline = new_pipeline
        holder.config = new_config
        logger.info("Filter pipeline rebuilt successfully")
    except Exception:
        logger.exception("Failed to rebuild filter pipeline — keeping current config")


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------


def _write_healthcheck(path: str) -> None:
    """Write a timestamp to the healthcheck file (Docker liveness probe)."""
    with contextlib.suppress(OSError):
        pathlib.Path(path).write_text(datetime.now(UTC).isoformat())


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


async def main() -> None:
    """Service entrypoint: initialise resources, consume messages, shutdown."""

    config = FilterServiceConfig()
    setup_logging("filter", level=config.mail_log_level)
    logger.info("Filter service starting")

    # --- Infrastructure connections ---
    db_engine = create_engine(config.database_url)
    session_factory = create_session_factory(db_engine)
    logger.info("Database engine created")

    redis = create_redis_pool(config.redis_url)
    logger.info("Redis pool created")

    kafka_producer = await create_producer(config.kafka_bootstrap_servers)
    logger.info("Kafka producer connected")

    kafka_consumer = await create_consumer(
        topic=config.filter_inbound_topic,
        group_id=config.filter_consumer_group,
        bootstrap_servers=config.kafka_bootstrap_servers,
    )
    logger.info("Kafka consumer connected (topic=%s)", config.filter_inbound_topic)

    # --- Load filter config from DB ---
    filter_config = await load_filter_config(session_factory)

    if not filter_config.get("enabled", True):
        logger.warning("Filter service is disabled in config — messages will pass through")

    # --- Build pipeline ---
    pipeline = await build_pipeline(filter_config)
    holder = PipelineHolder(pipeline, filter_config)

    # --- ConfigWatcher for hot-reload ---
    watcher = ConfigWatcher(
        bootstrap_servers=config.kafka_bootstrap_servers,
        service_name="filter",
    )
    watcher.on_change(
        "filter",
        lambda key, new, old: _on_filter_config_change(holder, session_factory, key, new, old),
    )
    await watcher.start()
    logger.info("ConfigWatcher started")

    # --- Graceful shutdown ---
    shutdown_event = asyncio.Event()

    def _signal_handler() -> None:
        logger.info("Received shutdown signal")
        shutdown_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, _signal_handler)

    # --- Main consume loop ---
    logger.info("Filter service ready — entering consume loop")
    _write_healthcheck(config.filter_healthcheck_path)

    async def _consume_loop() -> None:
        async for msg in kafka_consumer:
            if shutdown_event.is_set():
                break

            raw_value = msg.value
            if raw_value is None:
                logger.warning("Received Kafka message with None value — skipping")
                continue
            data: dict[str, Any] = raw_value
            _write_healthcheck(config.filter_healthcheck_path)

            # If filtering is disabled, pass through
            if not holder.config.get("enabled", True):
                await publish(
                    kafka_producer,
                    config.filter_filtered_topic,
                    key=data.get("message_id"),
                    data={
                        **data,
                        "verdict": "accept",
                        "total_score": 0.0,
                        "filter_results": [],
                        "processed_at": datetime.now(UTC).isoformat(),
                    },
                )
                continue

            await process_message(
                data=data,
                pipeline=holder.pipeline,
                session_factory=session_factory,
                redis=redis,
                producer=kafka_producer,
                service_config=config,
                filter_config=holder.config,
            )

    consume_task = asyncio.create_task(_consume_loop())

    # Wait for shutdown signal
    await shutdown_event.wait()

    # --- Teardown ---
    logger.info("Shutting down filter service")
    consume_task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await consume_task

    # Shutdown filters
    for filt in holder.pipeline.filters:
        try:
            await filt.shutdown()
        except Exception:
            logger.warning("Error shutting down filter %s", filt.name, exc_info=True)

    await watcher.stop()
    await kafka_consumer.stop()
    await kafka_producer.stop()
    await redis.aclose()  # type: ignore[union-attr]
    await db_engine.dispose()
    logger.info("Filter service stopped")


if __name__ == "__main__":
    asyncio.run(main())
