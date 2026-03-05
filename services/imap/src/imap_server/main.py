"""IMAP server entry point — full asyncio service on port 993 (Implicit TLS).

Loads TLS certificates, creates DB engine/session factory, Redis pool,
configures command modules, and starts the ImapServer with graceful shutdown.
"""

from __future__ import annotations

import asyncio
import logging
import signal
import sys

from imap_server.commands import auth as auth_commands
from imap_server.commands import idle as idle_commands
from imap_server.server import ImapServer
from mail_common.config import BaseConfig
from mail_common.database import create_engine, create_session_factory
from mail_common.logging import setup_logging
from mail_common.redis import create_redis_pool
from mail_common.security.tls import create_server_ssl_context

logger = logging.getLogger(__name__)


class ImapConfig(BaseConfig):
    """IMAP service configuration loaded from environment variables."""

    # TLS
    tls_cert_path: str = "/certs/fullchain.pem"
    tls_key_path: str = "/certs/privkey.pem"

    # Server
    imap_host: str = "0.0.0.0"
    imap_port: int = 993
    imap_max_connections: int = 200

    model_config = {"env_prefix": "", "case_sensitive": False}


async def main() -> None:
    """Start the IMAP server with all dependencies."""
    # Load configuration
    config = ImapConfig()

    # Setup structured logging
    setup_logging(
        service_name="imap",
        level=config.mail_log_level.upper(),
    )

    logger.info("IMAP service starting...")

    # Create TLS context
    try:
        ssl_context = create_server_ssl_context(
            cert_path=config.tls_cert_path,
            key_path=config.tls_key_path,
        )
        logger.info("TLS context loaded: cert=%s", config.tls_cert_path)
    except (FileNotFoundError, OSError) as exc:
        logger.critical("Failed to load TLS certificates: %s", exc)
        sys.exit(1)

    # Create database engine and session factory
    engine = create_engine(config.database_url)
    session_factory = create_session_factory(engine)
    logger.info("Database engine created: %s", config.database_url.split("@")[-1])

    # Create Redis pool
    redis_pool = create_redis_pool(config.redis_url)
    logger.info("Redis pool created: %s", config.redis_url.split("@")[-1])

    # Configure command modules
    auth_commands.configure(auth_service_url=config.auth_service_url)
    idle_commands.configure(redis_pool=redis_pool)

    # Create and start the IMAP server
    server = ImapServer(
        ssl_context=ssl_context,
        session_factory=session_factory,
        host=config.imap_host,
        port=config.imap_port,
        max_connections=config.imap_max_connections,
    )

    # Setup graceful shutdown
    shutdown_event = asyncio.Event()

    def _signal_handler() -> None:
        logger.info("Received shutdown signal")
        shutdown_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, _signal_handler)

    try:
        await server.start()

        logger.info(
            "IMAP server ready on %s:%d (max_connections=%d)",
            config.imap_host,
            config.imap_port,
            config.imap_max_connections,
        )

        # Wait for shutdown signal
        await shutdown_event.wait()

    except Exception:
        logger.exception("Fatal error in IMAP server")
    finally:
        # Graceful shutdown
        logger.info("Shutting down IMAP server...")

        await server.stop()

        # Close Redis
        await redis_pool.aclose()
        logger.info("Redis pool closed")

        # Dispose DB engine
        await engine.dispose()
        logger.info("Database engine disposed")

        logger.info("IMAP service stopped")


if __name__ == "__main__":
    asyncio.run(main())
