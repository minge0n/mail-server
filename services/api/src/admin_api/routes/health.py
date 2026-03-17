"""Health check endpoints — simple liveness and detailed infrastructure status."""

import asyncio
import logging
import time
from typing import Any

from fastapi import APIRouter, Request
from sqlalchemy import text

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
async def health() -> dict[str, str]:
    """Simple liveness probe — always returns 200 OK."""
    return {"status": "ok"}


@router.get("/detail")
async def health_detail(request: Request) -> dict[str, Any]:
    """Detailed infrastructure health: PostgreSQL, Redis, Kafka connectivity."""
    result: dict[str, Any] = {"status": "healthy"}

    # PostgreSQL
    try:
        start = time.monotonic()
        async with request.app.state.session_factory() as session:
            await session.execute(text("SELECT 1"))
        latency = round((time.monotonic() - start) * 1000, 1)
        result["postgres"] = {"status": "up", "latency_ms": latency}
    except Exception as exc:
        logger.warning("PostgreSQL health check failed: %s", exc)
        result["postgres"] = {"status": "down", "error": str(exc)}
        result["status"] = "degraded"

    # Redis
    try:
        start = time.monotonic()
        await request.app.state.redis.ping()
        latency = round((time.monotonic() - start) * 1000, 1)
        result["redis"] = {"status": "up", "latency_ms": latency}
    except Exception as exc:
        logger.warning("Redis health check failed: %s", exc)
        result["redis"] = {"status": "down", "error": str(exc)}
        result["status"] = "degraded"

    # Kafka (validate broker connectivity via producer metadata)
    try:
        producer = request.app.state.kafka_producer
        if producer is None:
            raise RuntimeError("Kafka producer not initialized")
        start = time.monotonic()
        await asyncio.wait_for(
            producer.client.force_metadata_update(),
            timeout=3.0,
        )
        latency = round((time.monotonic() - start) * 1000, 1)
        result["kafka"] = {"status": "up", "latency_ms": latency}
    except Exception as exc:
        logger.warning("Kafka health check failed: %s", exc)
        result["kafka"] = {"status": "down", "error": str(exc)}
        result["status"] = "degraded"

    return result
