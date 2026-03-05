"""Redis connection helpers for cache and Pub/Sub operations."""

import json
import logging
from typing import Any

import redis.asyncio as aioredis
from redis.asyncio.client import PubSub

logger = logging.getLogger(__name__)


def create_redis_pool(redis_url: str) -> aioredis.Redis:
    """Create an async Redis connection pool.

    Args:
        redis_url: Redis connection URL (e.g., redis://:password@host:6379).
    """
    return aioredis.from_url(
        redis_url,
        decode_responses=True,
        max_connections=20,
    )


async def cache_get(redis: aioredis.Redis, key: str) -> Any | None:
    """Get a cached value by key, deserializing from JSON."""
    raw = await redis.get(key)
    if raw is None:
        return None
    return json.loads(raw)


async def cache_set(
    redis: aioredis.Redis,
    key: str,
    value: Any,
    ttl: int = 300,
) -> None:
    """Set a cached value with TTL, serializing to JSON.

    Args:
        redis: Redis connection.
        key: Cache key.
        value: JSON-serializable value.
        ttl: Time-to-live in seconds (default: 5 minutes).
    """
    await redis.set(key, json.dumps(value), ex=ttl)


async def pubsub_publish(
    redis: aioredis.Redis,
    channel: str,
    data: dict[str, Any],
) -> None:
    """Publish a message to a Redis Pub/Sub channel."""
    await redis.publish(channel, json.dumps(data))
    logger.debug("Published to channel %s", channel)


async def pubsub_subscribe(
    redis: aioredis.Redis,
    channel: str,
) -> PubSub:
    """Subscribe to a Redis Pub/Sub channel.

    Returns:
        A PubSub instance that can be iterated over for messages.
    """
    pubsub = redis.pubsub()
    await pubsub.subscribe(channel)
    return pubsub
