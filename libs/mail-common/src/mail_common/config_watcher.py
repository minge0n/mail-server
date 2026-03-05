"""ConfigWatcher — consumes Kafka config.changes topic for hot-reload.

Each service instance uses a unique consumer group so Kafka delivers
every config change event to every consumer (broadcast pattern).
"""

import asyncio
import contextlib
import json
import logging
import uuid
from collections.abc import Callable, Coroutine
from typing import Any

from aiokafka import AIOKafkaConsumer

logger = logging.getLogger(__name__)

type ConfigCallback = Callable[[str, Any, Any], Coroutine[Any, Any, None]]


class ConfigWatcher:
    """Watches Kafka config.changes topic and invokes callbacks per namespace.

    Usage:
        watcher = ConfigWatcher(bootstrap_servers, service_name="filter")
        watcher.on_change("filter", handle_filter_config_change)
        await watcher.start()
        ...
        await watcher.stop()
    """

    def __init__(self, bootstrap_servers: str, service_name: str) -> None:
        self._bootstrap_servers = bootstrap_servers
        self._service_name = service_name
        self._callbacks: dict[str, list[ConfigCallback]] = {}
        self._consumer: AIOKafkaConsumer | None = None
        self._task: asyncio.Task[None] | None = None

    def on_change(self, namespace: str, callback: ConfigCallback) -> None:
        """Register a callback for config changes in a specific namespace.

        Args:
            namespace: Config namespace to listen for (e.g., 'filter', 'server').
            callback: Async function called with (key, new_value, old_value).
        """
        self._callbacks.setdefault(namespace, []).append(callback)

    async def start(self) -> None:
        """Start consuming config changes in a background task."""
        # Unique group per instance for broadcast delivery
        group_id = f"config-{self._service_name}-{uuid.uuid4().hex[:8]}"
        self._consumer = AIOKafkaConsumer(
            "config.changes",
            bootstrap_servers=self._bootstrap_servers,
            group_id=group_id,
            value_deserializer=lambda v: json.loads(v.decode("utf-8")),
            auto_offset_reset="latest",
        )
        await self._consumer.start()
        self._task = asyncio.create_task(self._consume_loop())
        logger.info("ConfigWatcher started for %s (group: %s)", self._service_name, group_id)

    async def stop(self) -> None:
        """Stop the consumer and cancel the background task."""
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        if self._consumer:
            await self._consumer.stop()
        logger.info("ConfigWatcher stopped for %s", self._service_name)

    async def _consume_loop(self) -> None:
        """Main consume loop — dispatches events to registered callbacks."""
        assert self._consumer is not None
        try:
            async for msg in self._consumer:
                try:
                    raw_value = msg.value
                    if raw_value is None:
                        continue
                    event: dict[str, Any] = raw_value
                    namespace = event.get("namespace", "")
                    key = event.get("key", "")
                    new_value = event.get("value")
                    old_value = event.get("old_value")

                    callbacks = self._callbacks.get(namespace, [])
                    for cb in callbacks:
                        await cb(key, new_value, old_value)
                except Exception:
                    logger.exception("Error processing config change event")
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("ConfigWatcher consume loop failed — retaining last config")
