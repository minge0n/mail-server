"""Kafka producer/consumer helpers using aiokafka."""

import json
import logging
from collections.abc import AsyncGenerator
from typing import Any

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer

logger = logging.getLogger(__name__)


async def create_producer(bootstrap_servers: str) -> AIOKafkaProducer:
    """Create and start an aiokafka producer with JSON serialization."""
    producer = AIOKafkaProducer(
        bootstrap_servers=bootstrap_servers,
        value_serializer=lambda v: json.dumps(v).encode("utf-8"),
        key_serializer=lambda k: k.encode("utf-8") if k else None,
    )
    await producer.start()
    return producer


async def create_consumer(
    topic: str,
    group_id: str,
    bootstrap_servers: str,
) -> AIOKafkaConsumer:
    """Create and start an aiokafka consumer with JSON deserialization."""
    consumer = AIOKafkaConsumer(
        topic,
        bootstrap_servers=bootstrap_servers,
        group_id=group_id,
        value_deserializer=lambda v: json.loads(v.decode("utf-8")),
        auto_offset_reset="earliest",
        enable_auto_commit=True,
    )
    await consumer.start()
    return consumer


async def publish(
    producer: AIOKafkaProducer,
    topic: str,
    key: str | None,
    data: dict[str, Any],
) -> None:
    """Publish a JSON message to a Kafka topic.

    Args:
        producer: Active Kafka producer.
        topic: Kafka topic name.
        key: Partition key (e.g., recipient domain for mail.inbound).
        data: JSON-serializable message data.
    """
    await producer.send_and_wait(topic, value=data, key=key)
    logger.debug("Published to %s: key=%s", topic, key)


async def consume(
    topic: str,
    group_id: str,
    bootstrap_servers: str,
) -> AsyncGenerator[dict[str, Any]]:
    """Consume messages from a Kafka topic as an async generator.

    Args:
        topic: Kafka topic to consume from.
        group_id: Consumer group ID.
        bootstrap_servers: Kafka bootstrap servers address.

    Yields:
        Deserialized JSON message dictionaries.
    """
    consumer = await create_consumer(topic, group_id, bootstrap_servers)
    try:
        async for msg in consumer:
            value: dict[str, Any] | None = msg.value  # type: ignore[assignment]  # aiokafka untyped
            if value is not None:
                yield value
    finally:
        await consumer.stop()
