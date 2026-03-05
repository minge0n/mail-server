"""IMAP TCP server — asyncio.start_server() with Implicit TLS (port 993).

Manages connection lifecycle: banner, session creation, timeout, and cleanup.
Max concurrent connections enforced via asyncio.Semaphore.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import ssl
import uuid
from typing import TYPE_CHECKING

from imap_server.commands.auth import get_auth_commands
from imap_server.commands.idle import get_idle_commands
from imap_server.commands.mailbox import BASE_CAPABILITIES, get_mailbox_commands
from imap_server.commands.message import get_message_commands
from imap_server.commands.search import get_search_commands
from imap_server.parser import ImapParser
from imap_server.session import ImapSession

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)

# Connection banner per RFC 3501/9051
BANNER = f"* OK [CAPABILITY {BASE_CAPABILITIES}] mail-server ready\r\n"


class ImapServer:
    """IMAP4rev1/rev2 server with Implicit TLS.

    Creates one ImapSession per connected client. Enforces maximum concurrent
    connections and per-state timeouts.
    """

    def __init__(
        self,
        ssl_context: ssl.SSLContext,
        session_factory: async_sessionmaker[AsyncSession],
        host: str = "0.0.0.0",
        port: int = 993,
        max_connections: int = 200,
    ) -> None:
        self._ssl_context = ssl_context
        self._session_factory = session_factory
        self._host = host
        self._port = port
        self._max_connections = max_connections
        self._semaphore = asyncio.Semaphore(max_connections)
        self._server: asyncio.Server | None = None
        self._active_sessions: dict[str, ImapSession] = {}
        self._command_dispatch = self._build_dispatch()

    def _build_dispatch(self) -> dict:
        """Build the unified command dispatch table from all command modules."""
        dispatch: dict = {}
        dispatch.update(get_auth_commands())
        dispatch.update(get_mailbox_commands())
        dispatch.update(get_message_commands())
        dispatch.update(get_search_commands())
        dispatch.update(get_idle_commands())
        return dispatch

    async def start(self) -> None:
        """Start the IMAP server."""
        self._server = await asyncio.start_server(
            self._handle_client,
            host=self._host,
            port=self._port,
            ssl=self._ssl_context,
        )

        addrs = ", ".join(str(sock.getsockname()) for sock in self._server.sockets)
        logger.info("IMAP server listening on %s (Implicit TLS)", addrs)

    async def stop(self) -> None:
        """Stop the IMAP server and close all active sessions."""
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            logger.info("IMAP server stopped")

        # Close all active sessions
        for _session_id, session in list(self._active_sessions.items()):
            with contextlib.suppress(OSError, ConnectionResetError):
                await session.send_untagged("BYE Server shutting down")
            await session.close()

        self._active_sessions.clear()

    async def _handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        """Handle a new client connection."""
        session_id = str(uuid.uuid4())[:8]
        peer = writer.get_extra_info("peername")
        log = logging.LoggerAdapter(logger, {"session_id": session_id})

        # Enforce max connections
        acquired = self._semaphore._value > 0  # Check without blocking
        if not acquired:
            try:
                writer.write(b"* BYE Too many connections, try again later\r\n")
                await writer.drain()
                writer.close()
                await writer.wait_closed()
            except (OSError, ConnectionResetError):
                pass
            return

        async with self._semaphore:
            log.info("New connection from %s", peer)

            try:
                # Send banner
                writer.write(BANNER.encode())
                await writer.drain()

                # Create parser and session
                parser = ImapParser(reader, writer, session_id=session_id)
                session = ImapSession(
                    parser=parser,
                    writer=writer,
                    session_factory=self._session_factory,
                    session_id=session_id,
                )
                session.register_commands(self._command_dispatch)

                self._active_sessions[session_id] = session

                # Run session loop
                await session.run()

            except Exception:
                log.exception("Unhandled error in client handler")
            finally:
                self._active_sessions.pop(session_id, None)
                try:
                    writer.close()
                    await writer.wait_closed()
                except (OSError, ConnectionResetError):
                    pass
                log.info("Connection closed for %s", peer)

    @property
    def active_connection_count(self) -> int:
        """Return the number of active connections."""
        return len(self._active_sessions)
