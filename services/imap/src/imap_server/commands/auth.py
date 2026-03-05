"""IMAP authentication commands — LOGIN, AUTHENTICATE PLAIN, LOGOUT.

LOGIN supports both password and API key authentication (ms_ prefix detection).
AUTHENTICATE implements SASL PLAIN per RFC 4616 (3 NUL-separated fields).
LOGOUT sends BYE and closes the connection.
"""

from __future__ import annotations

import base64
import logging
from typing import TYPE_CHECKING, Any

import httpx

if TYPE_CHECKING:
    from imap_server.session import ImapSession

logger = logging.getLogger(__name__)

# Auth service URL (configured at server startup, set by register)
_auth_service_url: str = "http://localhost:8081"


def configure(auth_service_url: str) -> None:
    """Configure the auth service URL for credential verification."""
    global _auth_service_url
    _auth_service_url = auth_service_url


async def _verify_credentials(
    username: str,
    credential: str,
    protocol: str = "imap",
) -> dict[str, Any] | None:
    """Call auth service /internal/verify-credentials.

    Args:
        username: The username or email.
        credential: The password or API key.
        protocol: 'imap' or 'smtp'.

    Returns:
        User data dict on success, None on failure.
    """
    # Detect credential type
    credential_type = "apikey" if credential.startswith("ms_") else "password"

    payload = {
        "username": username,
        "credential": credential,
        "protocol": protocol,
        "credential_type": credential_type,
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"{_auth_service_url}/internal/verify-credentials",
                json=payload,
            )
            if resp.status_code == 200:
                return resp.json()
            logger.debug(
                "Auth verify failed: status=%d",
                resp.status_code,
                extra={"session_id": "auth"},
            )
            return None
    except httpx.HTTPError:
        logger.exception("Auth service request failed")
        return None


async def _load_rbac_context(
    user_data: dict[str, Any],
) -> dict[str, Any]:
    """Load RBAC policies and accessible mailboxes for the authenticated user.

    Calls auth service /internal/user-permissions endpoint.
    """
    user_id = user_data.get("user_id", "")

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                f"{_auth_service_url}/internal/user-permissions/{user_id}",
            )
            if resp.status_code == 200:
                return resp.json()
    except httpx.HTTPError:
        logger.exception("Failed to load RBAC context for user %s", user_id)

    # Fallback: empty permissions
    return {
        "user_id": user_id,
        "username": user_data.get("username", ""),
        "policies": [],
        "accessible_mailboxes": [],
    }


async def handle_login(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle LOGIN command.

    Format: tag LOGIN username password
    API key detection: if password starts with 'ms_', use API key auth path.
    3 failures -> close connection.
    """
    from imap_server.session import RbacContext

    if len(args) < 2:
        await session.send_tagged(tag, "BAD", "LOGIN requires username and password")
        return

    username = str(args[0]).strip('"')
    password = str(args[1]).strip('"')

    # Verify credentials via auth service
    user_data = await _verify_credentials(username, password)

    if user_data is None:
        should_close = session.record_login_failure()
        await session.send_tagged(tag, "NO", "[AUTHENTICATIONFAILED] Invalid credentials")
        if should_close:
            await session.send_untagged("BYE Too many authentication failures")
            await session.close()
        return

    # Load RBAC context
    rbac_data = await _load_rbac_context(user_data)

    import uuid

    rbac = RbacContext(
        user_id=uuid.UUID(str(rbac_data.get("user_id", user_data.get("user_id", "")))),
        username=rbac_data.get("username", username),
        policies=rbac_data.get("policies", []),
        accessible_mailboxes=rbac_data.get("accessible_mailboxes", []),
    )

    session.set_authenticated(rbac)

    await session.send_tagged(tag, "OK", "LOGIN completed")


async def handle_authenticate(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle AUTHENTICATE command.

    Format: tag AUTHENTICATE PLAIN [initial-response]
    SASL PLAIN per RFC 4616: base64 of [authzid]\\0authcid\\0passwd

    If the initial response is not provided on the command line,
    send a continuation (+) and read it from the next line.
    """
    from imap_server.session import RbacContext

    if not args:
        await session.send_tagged(tag, "BAD", "AUTHENTICATE requires mechanism")
        return

    mechanism = str(args[0]).upper()
    if mechanism != "PLAIN":
        await session.send_tagged(tag, "NO", f"Unsupported mechanism: {mechanism}")
        return

    # Get initial response (inline or via continuation)
    if len(args) >= 2:
        b64_data = str(args[1])
    else:
        # Send continuation request
        await session.send_continuation("")
        # Read the base64 response
        line = await session.parser._read_line()
        if line is None:
            return
        b64_data = line.strip()

    # Cancel
    if b64_data == "*":
        await session.send_tagged(tag, "BAD", "AUTHENTICATE cancelled")
        return

    # Decode base64
    try:
        decoded = base64.b64decode(b64_data)
    except Exception:
        await session.send_tagged(tag, "BAD", "Invalid base64 encoding")
        return

    # Split into 3 NUL-separated fields: authzid, authcid, passwd
    parts = decoded.split(b"\x00")
    if len(parts) != 3:
        await session.send_tagged(
            tag, "NO", "[AUTHENTICATIONFAILED] Invalid SASL PLAIN format (expected 3 fields)"
        )
        return

    _authzid = parts[0].decode("utf-8", errors="replace")
    authcid = parts[1].decode("utf-8", errors="replace")
    passwd = parts[2].decode("utf-8", errors="replace")

    if not authcid or not passwd:
        await session.send_tagged(tag, "NO", "[AUTHENTICATIONFAILED] Empty username or password")
        return

    # authzid: if present and different from authcid, would need authorization check
    # For now, we use authcid as the login identity
    username = authcid

    # Verify credentials (same as LOGIN)
    user_data = await _verify_credentials(username, passwd)

    if user_data is None:
        should_close = session.record_login_failure()
        await session.send_tagged(tag, "NO", "[AUTHENTICATIONFAILED] Invalid credentials")
        if should_close:
            await session.send_untagged("BYE Too many authentication failures")
            await session.close()
        return

    # Load RBAC context
    rbac_data = await _load_rbac_context(user_data)

    import uuid

    rbac = RbacContext(
        user_id=uuid.UUID(str(rbac_data.get("user_id", user_data.get("user_id", "")))),
        username=rbac_data.get("username", username),
        policies=rbac_data.get("policies", []),
        accessible_mailboxes=rbac_data.get("accessible_mailboxes", []),
    )

    session.set_authenticated(rbac)

    await session.send_tagged(tag, "OK", "AUTHENTICATE completed")


async def handle_logout(
    session: ImapSession,
    tag: str,
    args: list[str | list],
) -> None:
    """Handle LOGOUT command.

    Sends BYE untagged response, then OK tagged response, then closes.
    """
    await session.send_untagged("BYE Server shutting down")
    await session.send_tagged(tag, "OK", "LOGOUT completed")
    session.set_logout()


def get_auth_commands() -> dict[str, Any]:
    """Return the command dispatch table for auth commands."""
    return {
        "LOGIN": handle_login,
        "AUTHENTICATE": handle_authenticate,
        "LOGOUT": handle_logout,
    }
