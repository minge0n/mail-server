"""SMTP inbound service entry point.

Starts an asyncio TCP server on port 25 for receiving external mail.
Publishes accepted messages to Kafka topic ``mail.inbound``.
"""

import asyncio
import logging
import signal

from mail_common.config import BaseConfig
from mail_common.database import create_engine, create_session_factory
from mail_common.kafka import create_producer
from mail_common.logging import setup_logging
from mail_common.redis import create_redis_pool
from smtp_inbound.server import SmtpServer

logger = logging.getLogger(__name__)


class SmtpInboundConfig(BaseConfig):
    """SMTP inbound-specific configuration.

    Inherits infrastructure settings from :class:`BaseConfig` and adds
    service-level tunables.
    """

    smtp_port: int = 25
    smtp_host: str = "0.0.0.0"
    smtp_max_connections: int = 100
    smtp_connection_timeout: int = 120
    smtp_max_message_size: int = 26_214_400  # 25 MiB
    smtp_max_recipients: int = 100

    # TLS certificate paths (STARTTLS on port 25)
    tls_cert_path: str = "/certs/fullchain.pem"
    tls_key_path: str = "/certs/privkey.pem"
    tls_enabled: bool = True

    model_config = {"env_prefix": "", "case_sensitive": False}


async def main() -> None:
    """Service entrypoint: initialise resources, start server, await shutdown."""

    config = SmtpInboundConfig()

    setup_logging("smtp-inbound", level=config.mail_log_level)
    logger.info(
        "smtp-inbound starting",
        extra={"host": config.smtp_host, "port": config.smtp_port},
    )

    # --- Infrastructure connections ---
    db_engine = create_engine(config.database_url)
    session_factory = create_session_factory(db_engine)

    kafka_producer = await create_producer(config.kafka_bootstrap_servers)
    logger.info("Kafka producer connected")

    redis = create_redis_pool(config.redis_url)
    logger.info("Redis pool created")

    # --- SMTP server ---
    smtp_server = SmtpServer(
        config=config,
        kafka_producer=kafka_producer,
        session_factory=session_factory,
        redis=redis,
    )

    await smtp_server.start()
    logger.info(
        "SMTP server listening on %s:%d",
        config.smtp_host,
        config.smtp_port,
    )

    # --- Graceful shutdown ---
    shutdown_event = asyncio.Event()

    def _signal_handler() -> None:
        logger.info("Received shutdown signal")
        shutdown_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, _signal_handler)

    # Block until shutdown is requested
    await shutdown_event.wait()

    # --- Teardown ---
    logger.info("Shutting down smtp-inbound service")
    await smtp_server.stop()
    await kafka_producer.stop()
    await redis.aclose()  # type: ignore[union-attr]
    await db_engine.dispose()
    logger.info("smtp-inbound service stopped")


if __name__ == "__main__":
    asyncio.run(main())
