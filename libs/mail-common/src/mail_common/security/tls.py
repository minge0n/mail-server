"""TLS/SSL context factory and hot-reload manager for SMTP and IMAP services."""

import logging
import ssl
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)

# Minimum interval between filesystem mtime checks (seconds)
_DEBOUNCE_SECONDS = 60.0


def create_server_ssl_context(
    cert_path: str | Path,
    key_path: str | Path,
) -> ssl.SSLContext:
    """Create an SSL context for a TLS server (SMTP/IMAP).

    Uses Mozilla's recommended 'intermediate' configuration.
    See references/docs/summaries/mozilla-ssl-config-generator.md.

    Args:
        cert_path: Path to the PEM certificate file.
        key_path: Path to the PEM private key file.

    Returns:
        Configured SSLContext for server use.
    """
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(cert_path), str(key_path))
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20:DHE+AESGCM:DHE+CHACHA20")
    return ctx


def create_client_ssl_context() -> ssl.SSLContext:
    """Create an SSL context for outbound TLS connections (relay, OIDC, etc.)."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.load_default_certs()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


class TlsContextManager:
    """Manages a TLS context with hot-reload capability.

    Watches certificate and key files for changes and automatically reloads
    the SSL context when they are updated.  Supports two modes:

    1. **Passive polling** — ``get_context()`` checks file mtime with a
       debounce interval (default 60 s) and reloads if changed.
    2. **Event-driven** — call ``reload()`` explicitly (e.g., from a Kafka
       ``config.changes`` consumer when ``tls.cert.renewed`` events arrive).

    Thread-safe: multiple asyncio tasks / threads can call ``get_context()``
    concurrently.

    Args:
        cert_path: Path to the PEM certificate chain file.
        key_path: Path to the PEM private key file.
        debounce_seconds: Minimum interval between mtime checks.
    """

    def __init__(
        self,
        cert_path: str | Path,
        key_path: str | Path,
        debounce_seconds: float = _DEBOUNCE_SECONDS,
    ) -> None:
        self._cert_path = Path(cert_path)
        self._key_path = Path(key_path)
        self._debounce = debounce_seconds
        self._lock = threading.Lock()

        # Track file modification times
        self._cert_mtime: float = 0.0
        self._key_mtime: float = 0.0
        self._last_check: float = 0.0

        # Build the initial context
        self._context = self._build_context()
        self._record_mtimes()

    def _build_context(self) -> ssl.SSLContext:
        """Build a fresh SSL context from the current cert/key files."""
        return create_server_ssl_context(self._cert_path, self._key_path)

    def _record_mtimes(self) -> None:
        """Record the current mtime of cert and key files."""
        try:
            self._cert_mtime = self._cert_path.stat().st_mtime
        except OSError:
            self._cert_mtime = 0.0
        try:
            self._key_mtime = self._key_path.stat().st_mtime
        except OSError:
            self._key_mtime = 0.0
        self._last_check = time.monotonic()

    def _files_changed(self) -> bool:
        """Check if cert or key files have been modified since last check."""
        try:
            cert_mt = self._cert_path.stat().st_mtime
        except OSError:
            cert_mt = 0.0
        try:
            key_mt = self._key_path.stat().st_mtime
        except OSError:
            key_mt = 0.0
        return cert_mt != self._cert_mtime or key_mt != self._key_mtime

    def get_context(self) -> ssl.SSLContext:
        """Get the current SSL context, reloading if files have changed.

        Checks file mtime at most once per debounce interval to avoid
        excessive filesystem calls on high-traffic services.

        Returns:
            The current (possibly refreshed) SSLContext.
        """
        now = time.monotonic()
        if now - self._last_check >= self._debounce:
            with self._lock:
                # Double-check after acquiring lock
                if now - self._last_check >= self._debounce:
                    if self._files_changed():
                        self._do_reload()
                    else:
                        self._last_check = now
        return self._context

    def reload(self) -> None:
        """Force-reload the TLS context from files.

        Call this when an external event (e.g., Kafka ``tls.cert.renewed``)
        indicates that certificate files have been updated, bypassing the
        debounce timer.
        """
        with self._lock:
            self._do_reload()

    def _do_reload(self) -> None:
        """Internal reload — must be called under self._lock."""
        try:
            new_ctx = self._build_context()
            self._context = new_ctx
            self._record_mtimes()
            logger.info(
                "TLS context reloaded (cert=%s, key=%s)",
                self._cert_path,
                self._key_path,
            )
        except Exception:
            logger.exception(
                "Failed to reload TLS context from %s / %s",
                self._cert_path,
                self._key_path,
            )
            # Keep the old context on failure
            self._last_check = time.monotonic()
