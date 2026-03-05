"""SMTP TCP server: asyncio.start_server wrapper with connection management.

Manages the lifecycle of individual SMTP sessions, enforcing concurrency
limits, connection timeouts, and TLS upgrade via STARTTLS.
"""

from __future__ import annotations

import asyncio
import logging
import ssl
import uuid
from typing import TYPE_CHECKING

import redis.asyncio as aioredis
from aiokafka import AIOKafkaProducer
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mail_common.security.tls import create_server_ssl_context
from smtp_inbound.session import SmtpInboundSession

if TYPE_CHECKING:
    from smtp_inbound.main import SmtpInboundConfig

logger = logging.getLogger(__name__)


class SmtpServer:
    """Asyncio-based SMTP TCP server.

    Accepts connections on the configured host/port, creates an
    :class:`SmtpInboundSession` per connection, and enforces a
    maximum concurrent connection limit.
    """

    def __init__(
        self,
        config: SmtpInboundConfig,
        kafka_producer: AIOKafkaProducer,
        session_factory: async_sessionmaker[AsyncSession],
        redis: aioredis.Redis,
    ) -> None:
        self._config = config
        self._kafka_producer = kafka_producer
        self._session_factory = session_factory
        self._redis = redis

        self._server: asyncio.Server | None = None
        self._semaphore = asyncio.Semaphore(config.smtp_max_connections)
        self._active_sessions: dict[str, SmtpInboundSession] = {}

        # Build TLS context lazily — may not be available in dev
        self._ssl_context: ssl.SSLContext | None = None
        if config.tls_enabled:
            try:
                self._ssl_context = create_server_ssl_context(
                    config.tls_cert_path,
                    config.tls_key_path,
                )
                logger.info("TLS context loaded for STARTTLS")
            except (FileNotFoundError, ssl.SSLError) as exc:
                logger.warning("TLS context unavailable, STARTTLS disabled: %s", exc)
                self._ssl_context = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def start(self) -> None:
        """Start listening for SMTP connections."""
        self._server = await asyncio.start_server(
            self._handle_connection,
            host=self._config.smtp_host,
            port=self._config.smtp_port,
        )

    async def stop(self) -> None:
        """Gracefully shut down the server and all active sessions."""
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()

        # Cancel active sessions
        for session in list(self._active_sessions.values()):
            await session.close()

        self._active_sessions.clear()
        logger.info(
            "SMTP server stopped, all sessions closed",
        )

    # ------------------------------------------------------------------
    # Connection handler
    # ------------------------------------------------------------------

    async def _handle_connection(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        """Handle a single inbound TCP connection.

        Enforces concurrency limit and delegates to :class:`SmtpInboundSession`.
        """
        peername = writer.get_extra_info("peername")
        session_id = uuid.uuid4().hex[:16]

        # Enforce max concurrent connections
        if self._semaphore.locked():
            logger.warning(
                "Max connections reached, rejecting %s",
                peername,
                extra={"session_id": session_id},
            )
            try:
                writer.write(b"421 4.7.0 Too many connections, try again later\r\n")
                await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()
            return

        async with self._semaphore:
            session = SmtpInboundSession(
                reader=reader,
                writer=writer,
                session_id=session_id,
                config=self._config,
                kafka_producer=self._kafka_producer,
                session_factory=self._session_factory,
                redis=self._redis,
                ssl_context=self._ssl_context,
            )
            self._active_sessions[session_id] = session

            logger.info(
                "New connection from %s",
                peername,
                extra={"session_id": session_id},
            )

            try:
                await asyncio.wait_for(
                    session.run(),
                    timeout=self._config.smtp_connection_timeout,
                )
            except TimeoutError:
                logger.warning(
                    "Session timed out",
                    extra={"session_id": session_id},
                )
                try:
                    writer.write(b"421 4.4.2 Connection timed out\r\n")
                    await writer.drain()
                except (ConnectionError, OSError):
                    pass
            except (ConnectionError, OSError) as exc:
                logger.debug(
                    "Connection error: %s",
                    exc,
                    extra={"session_id": session_id},
                )
            except Exception:
                logger.exception(
                    "Unhandled error in session",
                    extra={"session_id": session_id},
                )
            finally:
                await session.close()
                self._active_sessions.pop(session_id, None)
                logger.info(
                    "Session ended",
                    extra={"session_id": session_id},
                )
