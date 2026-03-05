"""TLS/SSL context factory for SMTP and IMAP services."""

import ssl
from pathlib import Path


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
