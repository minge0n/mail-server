"""Metrics and health-probe endpoints for the Admin API.

Endpoints:
    GET /metrics       — Prometheus text exposition format for all services.
    GET /health/ready  — Readiness probe (DB + Redis + Kafka must be up).
    GET /health/live   — Liveness probe (always 200).
"""

import asyncio
import json
import logging
import time
from typing import Any

from fastapi import APIRouter, Request, Response
from sqlalchemy import text

from mail_common.metrics import format_prometheus, gather_all_metrics

logger = logging.getLogger(__name__)

router = APIRouter(tags=["monitoring"])


# ---------------------------------------------------------------------------
# Prometheus metrics
# ---------------------------------------------------------------------------


@router.get("/metrics")
async def prometheus_metrics(request: Request) -> Response:
    """Return all service metrics in Prometheus text exposition format.

    Gathers counter and gauge values from Redis for every known service
    (smtp_inbound, smtp_outbound, imap, filter, auth) and renders them
    as ``text/plain; version=0.0.4``.
    """
    redis = request.app.state.redis
    try:
        all_metrics = await gather_all_metrics(redis)
    except Exception as exc:
        logger.error("Failed to gather metrics from Redis: %s", exc)
        return Response(
            content=f"# error gathering metrics: {exc}\n",
            media_type="text/plain; version=0.0.4; charset=utf-8",
            status_code=500,
        )

    body = format_prometheus(all_metrics)
    return Response(
        content=body,
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


# ---------------------------------------------------------------------------
# Health probes
# ---------------------------------------------------------------------------


@router.get("/health/live")
async def liveness() -> dict[str, str]:
    """Liveness probe — always returns 200 OK.

    Used by container orchestrators to determine if the process is alive.
    """
    return {"status": "ok"}


@router.get("/health/ready")
async def readiness(request: Request) -> Response:
    """Readiness probe — returns 200 only when DB, Redis, and Kafka are connected.

    Returns 503 Service Unavailable if any dependency is unreachable,
    so the load balancer can stop routing traffic to this instance.
    """
    checks: dict[str, Any] = {}
    healthy = True

    # PostgreSQL
    try:
        start = time.monotonic()
        async with request.app.state.session_factory() as session:
            await session.execute(text("SELECT 1"))
        latency = round((time.monotonic() - start) * 1000, 1)
        checks["postgres"] = {"status": "up", "latency_ms": latency}
    except Exception as exc:
        logger.warning("Readiness: PostgreSQL check failed: %s", exc)
        checks["postgres"] = {"status": "down", "error": str(exc)}
        healthy = False

    # Redis
    try:
        start = time.monotonic()
        await request.app.state.redis.ping()
        latency = round((time.monotonic() - start) * 1000, 1)
        checks["redis"] = {"status": "up", "latency_ms": latency}
    except Exception as exc:
        logger.warning("Readiness: Redis check failed: %s", exc)
        checks["redis"] = {"status": "down", "error": str(exc)}
        healthy = False

    # Kafka
    try:
        producer = request.app.state.kafka_producer
        start = time.monotonic()
        await asyncio.wait_for(
            producer.client.force_metadata_update(),
            timeout=3.0,
        )
        latency = round((time.monotonic() - start) * 1000, 1)
        checks["kafka"] = {"status": "up", "latency_ms": latency}
    except Exception as exc:
        logger.warning("Readiness: Kafka check failed: %s", exc)
        checks["kafka"] = {"status": "down", "error": str(exc)}
        healthy = False

    status_code = 200 if healthy else 503
    body = json.dumps({"status": "ready" if healthy else "not_ready", **checks})

    return Response(
        content=body,
        media_type="application/json",
        status_code=status_code,
    )
