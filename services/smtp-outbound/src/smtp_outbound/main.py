"""SMTP outbound service entry point.

Starts three concurrent asyncio tasks:
1. Port 587 listener (STARTTLS submission)
2. Port 465 listener (Implicit TLS submission, RFC 8314)
3. Queue worker (outbound delivery from ``outbound_messages`` table)

Loads infrastructure config, creates DB engine/session factory, Redis pool,
and Kafka producer. Graceful shutdown on SIGTERM/SIGINT.
"""

import asyncio
import contextlib
import logging
import signal

from mail_common.config import BaseConfig
from mail_common.database import create_engine, create_session_factory
from mail_common.kafka import create_producer
from mail_common.logging import setup_logging
from mail_common.redis import create_redis_pool
from smtp_outbound.queue import QueueWorker
from smtp_outbound.server import SubmissionServer

logger = logging.getLogger(__name__)


class SmtpOutboundConfig(BaseConfig):
    """SMTP outbound-specific configuration.

    Inherits infrastructure settings from :class:`BaseConfig` and adds
    submission / delivery tunables.
    """

    # Submission listener
    submission_host: str = "0.0.0.0"
    submission_port: int = 587
    implicit_tls_port: int = 465
    submission_max_connections: int = 100
    submission_connection_timeout: int = 300
    smtp_max_message_size: int = 26_214_400  # 25 MiB
    smtp_max_recipients: int = 100

    # TLS certificate paths
    tls_cert_path: str = "/certs/fullchain.pem"
    tls_key_path: str = "/certs/privkey.pem"

    # DKIM signing
    dkim_keys_dir: str = "/certs/dkim"

    # Queue worker
    queue_poll_interval: int = 30  # seconds
    queue_max_concurrent: int = 10

    # Relay (optional — if set, use relay instead of direct MX)
    relay_host: str = ""
    relay_port: int = 587
    relay_username: str = ""
    relay_password: str = ""
    relay_tls: str = "starttls"  # starttls | implicit | none

    # Direct delivery timeouts
    delivery_connect_timeout: int = 30
    delivery_response_timeout: int = 60

    model_config = {"env_prefix": "", "case_sensitive": False}


async def main() -> None:
    """Service entrypoint: initialise resources, start listeners + worker."""

    config = SmtpOutboundConfig()

    setup_logging("smtp-outbound", level=config.mail_log_level)
    logger.info(
        "smtp-outbound starting",
        extra={
            "submission_port": config.submission_port,
            "implicit_tls_port": config.implicit_tls_port,
        },
    )

    # --- Infrastructure connections ---
    db_engine = create_engine(config.database_url)
    session_factory = create_session_factory(db_engine)

    kafka_producer = await create_producer(config.kafka_bootstrap_servers)
    logger.info("Kafka producer connected")

    redis = create_redis_pool(config.redis_url)
    logger.info("Redis pool created")

    # --- Submission server (port 587 STARTTLS + port 465 Implicit TLS) ---
    submission_server = SubmissionServer(
        config=config,
        kafka_producer=kafka_producer,
        session_factory=session_factory,
        redis=redis,
    )

    # --- Queue worker (outbound delivery) ---
    queue_worker = QueueWorker(
        config=config,
        session_factory=session_factory,
        kafka_producer=kafka_producer,
        redis=redis,
    )

    # --- Start all tasks ---
    await submission_server.start()
    logger.info(
        "Submission server listening on %s:%d (STARTTLS) and %s:%d (Implicit TLS)",
        config.submission_host,
        config.submission_port,
        config.submission_host,
        config.implicit_tls_port,
    )

    # --- Graceful shutdown ---
    shutdown_event = asyncio.Event()

    def _signal_handler() -> None:
        logger.info("Received shutdown signal")
        shutdown_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, _signal_handler)

    # Run queue worker as a background task until shutdown
    worker_task = asyncio.create_task(
        queue_worker.run(shutdown_event),
        name="queue-worker",
    )

    # Block until shutdown is requested
    await shutdown_event.wait()

    # --- Teardown ---
    logger.info("Shutting down smtp-outbound service")

    # Stop queue worker (it checks the event in its loop)
    try:
        await asyncio.wait_for(worker_task, timeout=30)
    except TimeoutError:
        logger.warning("Queue worker did not stop in time, cancelling")
        worker_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await worker_task

    await submission_server.stop()
    await kafka_producer.stop()
    await redis.aclose()  # type: ignore[union-attr]
    await db_engine.dispose()
    logger.info("smtp-outbound service stopped")


if __name__ == "__main__":
    asyncio.run(main())
