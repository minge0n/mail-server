"""Internal metrics collection stored in Redis.

Provides per-service counter/gauge metrics that can be queried via the
Admin API ``/metrics`` endpoint in Prometheus text exposition format.

Each metric is stored as a Redis key under the pattern:
    metrics:{service_name}:{metric_name}

Predefined metrics per service:
    smtp_inbound  — connections, messages_received, rejections, bytes_received
    smtp_outbound — messages_sent, send_success, send_failure, send_retry, queue_length
    imap          — active_sessions, fetch_count, idle_sessions
    filter        — messages_processed, spam_detected, quarantined, rejected
    auth          — login_attempts, login_success, login_failure
"""

import logging
from typing import Any

import redis.asyncio as aioredis

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Predefined metric names per service (for documentation / validation)
# ---------------------------------------------------------------------------

PREDEFINED_METRICS: dict[str, list[str]] = {
    "smtp_inbound": [
        "connections",
        "messages_received",
        "rejections",
        "bytes_received",
    ],
    "smtp_outbound": [
        "messages_sent",
        "send_success",
        "send_failure",
        "send_retry",
        "queue_length",
    ],
    "imap": [
        "active_sessions",
        "fetch_count",
        "idle_sessions",
    ],
    "filter": [
        "messages_processed",
        "spam_detected",
        "quarantined",
        "rejected",
    ],
    "auth": [
        "login_attempts",
        "login_success",
        "login_failure",
    ],
}

# All known service names — used by the /metrics endpoint to iterate.
ALL_SERVICES = list(PREDEFINED_METRICS.keys())


class MetricsCollector:
    """Collects and exposes metrics for a single service via Redis.

    Counters use INCRBY; gauges use SET (overwrite current value).
    """

    def __init__(self, redis: aioredis.Redis, service_name: str) -> None:
        self._redis = redis
        self._service = service_name

    def _key(self, metric: str) -> str:
        """Build the Redis key for a metric."""
        return f"metrics:{self._service}:{metric}"

    async def increment(self, metric: str, value: int = 1) -> None:
        """Increment a counter metric.

        Args:
            metric: Metric name (e.g., ``connections``).
            value: Amount to add (default 1).
        """
        key = self._key(metric)
        await self._redis.incrby(key, value)
        logger.debug("Metric incremented: %s += %d", key, value)

    async def gauge(self, metric: str, value: float) -> None:
        """Set a gauge metric to an absolute value.

        Args:
            metric: Metric name (e.g., ``active_sessions``).
            value: Current gauge value.
        """
        key = self._key(metric)
        await self._redis.set(key, str(value))
        logger.debug("Metric gauge set: %s = %s", key, value)

    async def get_metrics(self) -> dict[str, Any]:
        """Retrieve all metrics for this service.

        Returns:
            Dict mapping metric names to their current values.
            Counters are returned as int; gauges as float.
        """
        pattern = f"metrics:{self._service}:*"
        prefix_len = len(f"metrics:{self._service}:")
        result: dict[str, Any] = {}

        async for key in self._redis.scan_iter(match=pattern):
            metric_name = key[prefix_len:] if isinstance(key, str) else key.decode()[prefix_len:]
            raw = await self._redis.get(key)
            if raw is not None:
                raw_str = raw if isinstance(raw, str) else raw.decode()
                # Attempt int first; fall back to float for gauge values.
                try:
                    result[metric_name] = int(raw_str)
                except ValueError:
                    result[metric_name] = float(raw_str)

        return result


# ---------------------------------------------------------------------------
# Helpers for gathering all service metrics (used by /metrics endpoint)
# ---------------------------------------------------------------------------


async def gather_all_metrics(redis: aioredis.Redis) -> dict[str, dict[str, Any]]:
    """Gather metrics from all known services.

    Returns:
        Nested dict: ``{service_name: {metric_name: value, ...}, ...}``
    """
    all_metrics: dict[str, dict[str, Any]] = {}
    for service in ALL_SERVICES:
        collector = MetricsCollector(redis, service)
        all_metrics[service] = await collector.get_metrics()
    return all_metrics


def format_prometheus(all_metrics: dict[str, dict[str, Any]]) -> str:
    """Format metrics as Prometheus text exposition.

    Output format::

        # HELP mail_server_{service}_{metric} Auto-collected metric
        # TYPE mail_server_{service}_{metric} gauge
        mail_server_{service}_{metric} {value}

    Args:
        all_metrics: Nested dict from ``gather_all_metrics``.

    Returns:
        Prometheus text format string.
    """
    lines: list[str] = []
    for service, metrics in sorted(all_metrics.items()):
        for metric, value in sorted(metrics.items()):
            fq_name = f"mail_server_{service}_{metric}"
            # Counters (names containing _total or matching known counters)
            # are typed as counter; others as gauge.
            metric_type = _infer_type(service, metric)
            lines.append(f"# HELP {fq_name} Auto-collected metric")
            lines.append(f"# TYPE {fq_name} {metric_type}")
            lines.append(f"{fq_name} {value}")
    return "\n".join(lines) + "\n" if lines else ""


def _infer_type(service: str, metric: str) -> str:
    """Infer Prometheus metric type from metric name conventions.

    Gauge metrics contain keywords like ``active``, ``length``, ``idle``.
    Everything else is assumed to be a counter.
    """
    gauge_keywords = {"active", "length", "idle", "queue"}
    if any(kw in metric for kw in gauge_keywords):
        return "gauge"
    return "counter"
