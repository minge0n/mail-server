"""Submission server: port 587 (STARTTLS) and port 465 (Implicit TLS, RFC 8314).

Manages the lifecycle of authenticated SMTP sessions for outbound mail
submission. Each accepted connection creates an :class:`SmtpOutboundSession`.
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

from mail_common.rate_limiter import RateLimiter
from mail_common.security.tls import create_server_ssl_context
from smtp_outbound.session import SmtpOutboundSession

if TYPE_CHECKING:
    from smtp_outbound.main import SmtpOutboundConfig

logger = logging.getLogger(__name__)


class SubmissionServer:
    """Asyncio-based SMTP submission server.

    Listens on two ports:
    - **587** (STARTTLS): plaintext → STARTTLS upgrade → AUTH
    - **465** (Implicit TLS, RFC 8314): TLS from connection start → AUTH

    Both ports require authentication before sending mail.
    """

    def __init__(
        self,
        config: SmtpOutboundConfig,
        kafka_producer: AIOKafkaProducer,
        session_factory: async_sessionmaker[AsyncSession],
        redis: aioredis.Redis,
    ) -> None:
        self._config = config
        self._kafka_producer = kafka_producer
        self._session_factory = session_factory
        self._redis = redis
        self._rate_limiter = RateLimiter(redis)

        self._server_587: asyncio.Server | None = None
        self._server_465: asyncio.Server | None = None
        self._semaphore = asyncio.Semaphore(config.submission_max_connections)
        self._active_sessions: dict[str, SmtpOutboundSession] = {}

        # Build TLS context for both ports
        self._ssl_context: ssl.SSLContext | None = None
        try:
            self._ssl_context = create_server_ssl_context(
                config.tls_cert_path,
                config.tls_key_path,
            )
            logger.info("TLS context loaded for submission")
        except (FileNotFoundError, ssl.SSLError) as exc:
            logger.warning("TLS context unavailable: %s", exc)
            self._ssl_context = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def start(self) -> None:
        """Start listening on both submission ports."""

        # Port 587: STARTTLS (no SSL on accept — upgrade later)
        self._server_587 = await asyncio.start_server(
            self._handle_587_connection,
            host=self._config.submission_host,
            port=self._config.submission_port,
        )
        logger.info(
            "Port 587 (STARTTLS) listening on %s:%d",
            self._config.submission_host,
            self._config.submission_port,
        )

        # Port 465: Implicit TLS (SSL on accept)
        if self._ssl_context is not None:
            self._server_465 = await asyncio.start_server(
                self._handle_465_connection,
                host=self._config.submission_host,
                port=self._config.implicit_tls_port,
                ssl=self._ssl_context,
            )
            logger.info(
                "Port 465 (Implicit TLS) listening on %s:%d",
                self._config.submission_host,
                self._config.implicit_tls_port,
            )
        else:
            logger.warning("Port 465 (Implicit TLS) NOT started — TLS context unavailable")

    async def stop(self) -> None:
        """Gracefully shut down both servers and all active sessions."""
        for server in (self._server_587, self._server_465):
            if server is not None:
                server.close()
                await server.wait_closed()

        for session in list(self._active_sessions.values()):
            await session.close()

        self._active_sessions.clear()
        logger.info("Submission server stopped, all sessions closed")

    # ------------------------------------------------------------------
    # Connection handlers
    # ------------------------------------------------------------------

    async def _handle_587_connection(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        """Handle a port 587 (STARTTLS) connection."""
        await self._handle_connection(reader, writer, implicit_tls=False)

    async def _handle_465_connection(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        """Handle a port 465 (Implicit TLS) connection."""
        await self._handle_connection(reader, writer, implicit_tls=True)

    async def _handle_connection(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        *,
        implicit_tls: bool,
    ) -> None:
        """Common connection handler for both ports."""
        peername = writer.get_extra_info("peername")
        session_id = uuid.uuid4().hex[:16]
        port = 465 if implicit_tls else 587

        # Enforce max concurrent connections
        if self._semaphore.locked():
            logger.warning(
                "Max connections reached, rejecting %s on port %d",
                peername,
                port,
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
            session = SmtpOutboundSession(
                reader=reader,
                writer=writer,
                session_id=session_id,
                config=self._config,
                kafka_producer=self._kafka_producer,
                session_factory=self._session_factory,
                redis=self._redis,
                ssl_context=self._ssl_context,
                implicit_tls=implicit_tls,
                rate_limiter=self._rate_limiter,
            )
            self._active_sessions[session_id] = session

            logger.info(
                "New submission connection from %s on port %d",
                peername,
                port,
                extra={"session_id": session_id},
            )

            try:
                await asyncio.wait_for(
                    session.run(),
                    timeout=self._config.submission_connection_timeout,
                )
            except TimeoutError:
                logger.warning(
                    "Session timed out on port %d",
                    port,
                    extra={"session_id": session_id},
                )
                try:
                    writer.write(b"421 4.4.2 Connection timed out\r\n")
                    await writer.drain()
                except (ConnectionError, OSError):
                    pass
            except (ConnectionError, OSError) as exc:
                logger.debug(
                    "Connection error on port %d: %s",
                    port,
                    exc,
                    extra={"session_id": session_id},
                )
            except Exception:
                logger.exception(
                    "Unhandled error in submission session on port %d",
                    port,
                    extra={"session_id": session_id},
                )
            finally:
                await session.close()
                self._active_sessions.pop(session_id, None)
                logger.info(
                    "Submission session ended on port %d",
                    port,
                    extra={"session_id": session_id},
                )
