"""IMAP session state machine — manages per-connection state, dispatch, and RBAC context.

States: NOT_AUTHENTICATED -> AUTHENTICATED -> SELECTED -> LOGOUT
Transition rules follow RFC 3501 / RFC 9051.
"""

from __future__ import annotations

import asyncio
import enum
import logging
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from imap_server.parser import ImapParser

logger = logging.getLogger(__name__)


class ImapState(enum.Enum):
    """IMAP session states per RFC 3501 §3."""

    NOT_AUTHENTICATED = "not_authenticated"
    AUTHENTICATED = "authenticated"
    SELECTED = "selected"
    LOGOUT = "logout"


@dataclass
class SelectedMailbox:
    """Information about the currently selected mailbox."""

    mailbox_id: uuid.UUID
    address: str
    folder_id: uuid.UUID
    folder_name: str
    uid_validity: int
    uid_next: int
    message_count: int
    recent_count: int
    read_only: bool = False


@dataclass
class RbacContext:
    """Cached RBAC context for the session.

    Stores the user's effective permissions for quick access checks.
    Loaded once at authentication time.
    """

    user_id: uuid.UUID
    username: str
    policies: list[dict[str, Any]] = field(default_factory=list)
    accessible_mailboxes: list[dict[str, Any]] = field(default_factory=list)

    def check_permission(self, action: str, resource: str) -> bool:
        """Evaluate RBAC policies: Explicit Deny > Explicit Allow > Implicit Deny.

        Args:
            action: The RBAC action (e.g., 'mail:read', 'mail:manage').
            resource: The RBAC resource (e.g., 'mailbox:info@example.com').
        """
        explicit_allow = False

        for policy in self.policies:
            for statement in policy.get("statements", []):
                effect = statement.get("effect", "").lower()
                actions = statement.get("actions", [])
                resources = statement.get("resources", [])

                # Check if action matches
                action_match = any(self._matches(a, action) for a in actions)
                if not action_match:
                    continue

                # Check if resource matches
                resource_match = any(self._matches(r, resource) for r in resources)
                if not resource_match:
                    continue

                if effect == "deny":
                    return False  # Explicit deny wins immediately
                if effect == "allow":
                    explicit_allow = True

        return explicit_allow  # Implicit deny if no explicit allow

    @staticmethod
    def _matches(pattern: str, value: str) -> bool:
        """Check if a pattern matches a value, supporting wildcards.

        Supports:
            - Exact match: 'mail:read' matches 'mail:read'
            - Wildcard: 'mail:*' matches 'mail:read', 'mail:send'
            - Full wildcard: '*' matches everything
        """
        if pattern == "*":
            return True
        if pattern == value:
            return True
        if pattern.endswith(":*"):
            prefix = pattern[:-1]  # 'mail:' from 'mail:*'
            return value.startswith(prefix)
        if pattern.endswith("*"):
            prefix = pattern[:-1]
            return value.startswith(prefix)
        # Domain wildcard: 'mailbox:*@example.com' matches 'mailbox:user@example.com'
        if "*@" in pattern:
            _, domain_pat = pattern.split("*@", 1)
            if "@" in value:
                _, domain_val = value.rsplit("@", 1)
                return domain_pat == domain_val
        return False


# Commands allowed in each state
COMMANDS_BY_STATE: dict[ImapState, set[str]] = {
    ImapState.NOT_AUTHENTICATED: {
        "CAPABILITY",
        "LOGIN",
        "AUTHENTICATE",
        "LOGOUT",
        "NOOP",
        "ID",
    },
    ImapState.AUTHENTICATED: {
        "CAPABILITY",
        "SELECT",
        "EXAMINE",
        "LIST",
        "LSUB",
        "CREATE",
        "DELETE",
        "RENAME",
        "SUBSCRIBE",
        "UNSUBSCRIBE",
        "STATUS",
        "APPEND",
        "NAMESPACE",
        "ENABLE",
        "LOGOUT",
        "NOOP",
        "ID",
    },
    ImapState.SELECTED: {
        "CAPABILITY",
        "SELECT",
        "EXAMINE",
        "LIST",
        "LSUB",
        "CREATE",
        "DELETE",
        "RENAME",
        "SUBSCRIBE",
        "UNSUBSCRIBE",
        "STATUS",
        "APPEND",
        "NAMESPACE",
        "LOGOUT",
        "NOOP",
        "ID",
        # Selected-state only
        "FETCH",
        "STORE",
        "COPY",
        "MOVE",
        "EXPUNGE",
        "SEARCH",
        "UID",
        "CLOSE",
        "IDLE",
    },
    ImapState.LOGOUT: set(),
}


class ImapSession:
    """Per-connection IMAP session managing state transitions and command dispatch."""

    def __init__(
        self,
        parser: ImapParser,
        writer: asyncio.StreamWriter,
        session_factory: async_sessionmaker[AsyncSession],
        session_id: str | None = None,
    ) -> None:
        self.parser = parser
        self._writer = writer
        self._session_factory = session_factory
        self.session_id = session_id or str(uuid.uuid4())[:8]
        self.state = ImapState.NOT_AUTHENTICATED
        self.rbac: RbacContext | None = None
        self.selected: SelectedMailbox | None = None
        self.imap4rev2_enabled = False
        self._login_failures = 0
        self._max_login_failures = 3
        self._closed = False
        self._idle_event: asyncio.Event | None = None
        self._pending_notifications: list[str] = []
        self._log = logging.LoggerAdapter(logger, {"session_id": self.session_id})

        # Command dispatch table — populated by register_commands()
        self._commands: dict[str, Any] = {}

    def register_commands(self, dispatch: dict[str, Any]) -> None:
        """Register command handlers.

        Args:
            dispatch: Mapping of command name (uppercase) to async handler function.
                      Each handler signature: handler(session, tag, args) -> None
        """
        self._commands.update(dispatch)

    async def run(self) -> None:
        """Main session loop — read commands and dispatch."""
        self._log.info("Session started")

        try:
            while self.state != ImapState.LOGOUT and not self._closed:
                try:
                    timeout = 120 if self.state == ImapState.NOT_AUTHENTICATED else 1800
                    cmd = await asyncio.wait_for(self.parser.read_command(), timeout=timeout)
                except TimeoutError:
                    await self.send_untagged("BYE Connection timed out")
                    break

                if cmd is None:
                    # EOF
                    break

                self._log.debug("Command: %s %s", cmd.tag, cmd.command)

                # Validate command is allowed in current state
                if not self._is_command_allowed(cmd.command):
                    await self.send_tagged(
                        cmd.tag,
                        "BAD",
                        f"Command {cmd.command} not allowed in {self.state.value} state",
                    )
                    continue

                # Look up and execute handler
                handler = self._commands.get(cmd.command)
                if handler is None:
                    # UID prefix: dispatch UID subcommand
                    if cmd.command == "UID" and cmd.args:
                        subcmd = str(cmd.args[0]).upper()
                        uid_handler = self._commands.get(f"UID_{subcmd}")
                        if uid_handler:
                            await uid_handler(self, cmd.tag, cmd.args[1:])
                        else:
                            await self.send_tagged(
                                cmd.tag, "BAD", f"Unknown UID subcommand: {subcmd}"
                            )
                    else:
                        await self.send_tagged(cmd.tag, "BAD", f"Unknown command: {cmd.command}")
                    continue

                try:
                    await handler(self, cmd.tag, cmd.args)
                except Exception:
                    self._log.exception("Error handling %s", cmd.command)
                    await self.send_tagged(cmd.tag, "NO", "Internal server error")

        except Exception:
            self._log.exception("Session error")
        finally:
            self._log.info("Session ended")
            await self.close()

    def _is_command_allowed(self, command: str) -> bool:
        """Check if a command is allowed in the current state."""
        allowed = COMMANDS_BY_STATE.get(self.state, set())
        return command in allowed

    # --- Response helpers ---

    async def send_tagged(self, tag: str, status: str, text: str = "") -> None:
        """Send a tagged response: tag STATUS text."""
        line = f"{tag} {status}"
        if text:
            line += f" {text}"
        await self._send(line)

    async def send_untagged(self, text: str) -> None:
        """Send an untagged response: * text."""
        await self._send(f"* {text}")

    async def send_continuation(self, text: str = "") -> None:
        """Send a continuation response: + text."""
        await self._send(f"+ {text}")

    async def send_raw(self, data: bytes) -> None:
        """Send raw bytes (for literal data in FETCH responses)."""
        if self._closed:
            return
        try:
            self._writer.write(data)
            await self._writer.drain()
        except (ConnectionResetError, OSError):
            self._closed = True

    async def _send(self, line: str) -> None:
        """Send a line terminated with CRLF."""
        if self._closed:
            return
        try:
            self._writer.write(f"{line}\r\n".encode())
            await self._writer.drain()
        except (ConnectionResetError, OSError):
            self._closed = True

    # --- State transitions ---

    def set_authenticated(self, rbac: RbacContext) -> None:
        """Transition to AUTHENTICATED state after successful login."""
        self.rbac = rbac
        self.state = ImapState.AUTHENTICATED
        self._log.info("Authenticated as %s", rbac.username)

    def set_selected(self, mailbox: SelectedMailbox) -> None:
        """Transition to SELECTED state after SELECT/EXAMINE."""
        self.selected = mailbox
        self.state = ImapState.SELECTED

    def set_closed(self) -> None:
        """Transition from SELECTED back to AUTHENTICATED (CLOSE command)."""
        self.selected = None
        self.state = ImapState.AUTHENTICATED

    def set_logout(self) -> None:
        """Transition to LOGOUT state."""
        self.state = ImapState.LOGOUT

    def record_login_failure(self) -> bool:
        """Record a login failure. Returns True if connection should be closed."""
        self._login_failures += 1
        return self._login_failures >= self._max_login_failures

    # --- Notification queue ---

    def queue_notification(self, notification: str) -> None:
        """Queue a notification for delivery on next NOOP/command."""
        self._pending_notifications.append(notification)

    async def flush_notifications(self) -> None:
        """Send all pending notifications."""
        while self._pending_notifications:
            notif = self._pending_notifications.pop(0)
            await self.send_untagged(notif)

    # --- RBAC helpers ---

    def check_permission(self, action: str, resource: str) -> bool:
        """Check if the current user has permission for the given action/resource."""
        if self.rbac is None:
            return False
        return self.rbac.check_permission(action, resource)

    def get_mailbox_resource(self, address: str) -> str:
        """Convert a mailbox address to an RBAC resource string."""
        return f"mailbox:{address}"

    # --- Cleanup ---

    async def close(self) -> None:
        """Close the connection."""
        if self._closed:
            return
        self._closed = True
        try:
            self._writer.close()
            await self._writer.wait_closed()
        except (OSError, ConnectionResetError):
            pass

    @property
    def is_closed(self) -> bool:
        """Check if the connection has been closed."""
        return self._closed
