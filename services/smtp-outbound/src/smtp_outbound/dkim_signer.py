"""DKIM signing for outbound mail (Phase 6A).

Signs outbound messages with a DKIM-Signature header per RFC 6376.

- Signed headers: From, To, Subject, Date, Message-ID, MIME-Version, Content-Type
- Canonicalization: relaxed/relaxed
- Algorithm: rsa-sha256
- Per-domain key selection (sender address → domain → DKIM key path)
- Key loading: DB first (encrypted with Fernet), then file fallback
- If no key for domain → skip signing + warning log
- DB keys cached in-memory with TTL; invalidated on Kafka ``dkim.rotated``

Includes a CLI command ``generate-dkim --domain X --selector Y`` for
RSA 2048-bit key pair generation.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

if TYPE_CHECKING:
    from smtp_outbound.main import SmtpOutboundConfig

logger = logging.getLogger(__name__)

# Headers to sign (RFC 6376 recommended set)
SIGNED_HEADERS = [
    "from",
    "to",
    "subject",
    "date",
    "message-id",
    "mime-version",
    "content-type",
]

# Default DKIM selector
DEFAULT_SELECTOR = "default"

# Cache TTL for DB-loaded keys (seconds)
DB_KEY_CACHE_TTL = 300  # 5 minutes


class _CachedKey:
    """In-memory cache entry for a DB-loaded DKIM key."""

    __slots__ = ("private_key", "selector", "loaded_at")

    def __init__(self, private_key: rsa.RSAPrivateKey, selector: str) -> None:
        self.private_key = private_key
        self.selector = selector
        self.loaded_at = time.monotonic()

    def is_expired(self, ttl: float = DB_KEY_CACHE_TTL) -> bool:
        """Return True if the cache entry has exceeded its TTL."""
        return (time.monotonic() - self.loaded_at) > ttl


class DkimSigner:
    """DKIM signer using RSA-SHA256 with relaxed/relaxed canonicalization.

    Loads private keys from the database first (Fernet-encrypted), then
    falls back to PEM files on disk.  DB-loaded keys are cached in memory
    with a configurable TTL and can be invalidated on Kafka events.

    Key path convention for file fallback:
    ``{dkim_keys_dir}/{domain}/{selector}.pem``
    """

    def __init__(
        self,
        config: SmtpOutboundConfig,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self._keys_dir = Path(config.dkim_keys_dir)
        self._file_key_cache: dict[str, rsa.RSAPrivateKey] = {}
        self._db_key_cache: dict[str, _CachedKey] = {}
        self._hostname = config.mail_hostname
        self._session_factory = session_factory
        self._fernet = self._init_fernet()

    @staticmethod
    def _init_fernet() -> Fernet | None:
        """Initialise Fernet from the ``DKIM_ENCRYPTION_KEY`` env var."""
        raw_key = os.environ.get("DKIM_ENCRYPTION_KEY")
        if raw_key:
            return Fernet(raw_key.encode() if isinstance(raw_key, str) else raw_key)
        return None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def sign(
        self,
        raw_message: bytes,
        sender: str,
        *,
        selector: str | None = None,
        session_id: str = "",
    ) -> bytes:
        """Sign a raw message with DKIM and prepend the signature header.

        Args:
            raw_message: Raw RFC 822 message bytes.
            sender: Envelope sender address (used to determine domain).
            selector: DKIM selector override.  When ``None`` the active
                DB key's selector is used, falling back to ``"default"``.
            session_id: For structured logging.

        Returns:
            The message with DKIM-Signature header prepended.
            If signing fails or no key is available, returns the original
            message unchanged.
        """
        if not sender or "@" not in sender:
            return raw_message

        domain = sender.rsplit("@", 1)[1].lower()
        extra = {"session_id": session_id}

        # Try DB key first, then file fallback
        resolved_selector: str
        private_key: rsa.RSAPrivateKey | None = None

        if selector is None:
            # Attempt DB-based key resolution
            private_key, resolved_selector = await self._load_db_key(domain)
            if private_key is None:
                # Fall back to file-based key with default selector
                resolved_selector = DEFAULT_SELECTOR
                private_key = self._load_file_key(domain, resolved_selector)
        else:
            resolved_selector = selector
            # Try DB first with explicit selector, then file
            private_key, _ = await self._load_db_key(domain, selector_hint=selector)
            if private_key is None:
                private_key = self._load_file_key(domain, selector)

        if private_key is None:
            logger.warning(
                "No DKIM key for domain %s, skipping signing",
                domain,
                extra=extra,
            )
            return raw_message

        try:
            signature_header = self._create_signature(
                raw_message, domain, resolved_selector, private_key
            )
            return signature_header.encode("utf-8") + raw_message
        except Exception as exc:
            logger.exception(
                "DKIM signing failed for domain %s: %s",
                domain,
                exc,
                extra=extra,
            )
            return raw_message

    def invalidate_cache(self, domain: str) -> None:
        """Remove cached DB key for a domain (called on rotation events)."""
        removed = self._db_key_cache.pop(domain, None)
        if removed:
            logger.info("Invalidated DKIM key cache for domain=%s", domain)

    # ------------------------------------------------------------------
    # DB-based key loading
    # ------------------------------------------------------------------

    async def _load_db_key(
        self,
        domain: str,
        *,
        selector_hint: str | None = None,
    ) -> tuple[rsa.RSAPrivateKey | None, str]:
        """Load the active DKIM key for *domain* from the database.

        Returns ``(private_key, selector)`` on success or
        ``(None, "")`` when unavailable.

        Uses an in-memory TTL cache to avoid repeated DB queries.
        """
        # Check cache first (only when no explicit selector hint)
        if selector_hint is None and domain in self._db_key_cache:
            cached = self._db_key_cache[domain]
            if not cached.is_expired():
                return cached.private_key, cached.selector

        if self._session_factory is None or self._fernet is None:
            return None, ""

        try:
            from mail_common.models.dkim_key import DkimKey
            from mail_common.models.domain import Domain

            async with self._session_factory() as session:
                # Find the active key for this domain
                stmt = (
                    select(DkimKey)
                    .join(Domain, DkimKey.domain_id == Domain.id)
                    .where(
                        Domain.name == domain,
                        DkimKey.is_active.is_(True),
                    )
                )
                if selector_hint is not None:
                    stmt = stmt.where(DkimKey.selector == selector_hint)
                stmt = stmt.limit(1)

                result = await session.execute(stmt)
                dkim_key = result.scalar_one_or_none()

                if dkim_key is None:
                    return None, ""

                # Decrypt private key
                decrypted_pem = self._fernet.decrypt(dkim_key.private_key_pem.encode("utf-8"))
                private_key = serialization.load_pem_private_key(decrypted_pem, password=None)
                if not isinstance(private_key, rsa.RSAPrivateKey):
                    logger.error(
                        "DB DKIM key for %s (selector=%s) is not RSA",
                        domain,
                        dkim_key.selector,
                    )
                    return None, ""

                # Cache the result
                self._db_key_cache[domain] = _CachedKey(private_key, dkim_key.selector)
                logger.info(
                    "Loaded DKIM key from DB for %s (selector=%s)",
                    domain,
                    dkim_key.selector,
                )
                return private_key, dkim_key.selector

        except Exception as exc:
            logger.error("Failed to load DKIM key from DB for %s: %s", domain, exc)
            return None, ""

    # ------------------------------------------------------------------
    # File-based key loading (fallback)
    # ------------------------------------------------------------------

    def _load_file_key(self, domain: str, selector: str) -> rsa.RSAPrivateKey | None:
        """Load an RSA private key from a PEM file, with caching."""
        cache_key = f"{domain}/{selector}"

        if cache_key in self._file_key_cache:
            return self._file_key_cache[cache_key]

        key_path = self._keys_dir / domain / f"{selector}.pem"
        if not key_path.exists():
            return None

        try:
            pem_data = key_path.read_bytes()
            private_key = serialization.load_pem_private_key(pem_data, password=None)
            if not isinstance(private_key, rsa.RSAPrivateKey):
                logger.error("DKIM key at %s is not an RSA key", key_path)
                return None
            self._file_key_cache[cache_key] = private_key
            logger.info(
                "Loaded DKIM key from file for %s (selector=%s)",
                domain,
                selector,
            )
            return private_key
        except Exception as exc:
            logger.error("Failed to load DKIM key from %s: %s", key_path, exc)
            return None

    def _create_signature(
        self,
        raw_message: bytes,
        domain: str,
        selector: str,
        private_key: rsa.RSAPrivateKey,
    ) -> str:
        """Create a DKIM-Signature header value.

        Process:
        1. Canonicalize body (relaxed) and compute body hash (SHA-256)
        2. Canonicalize headers (relaxed) for signing
        3. Construct DKIM-Signature header with b= empty
        4. Sign the canonicalized headers + signature header
        5. Fill in b= with the base64 signature

        Returns:
            The complete ``DKIM-Signature: ...\\r\\n`` header line.
        """
        now = int(datetime.now(UTC).timestamp())

        # Split headers and body
        headers_raw, body_raw = self._split_message(raw_message)

        # Step 1: Body hash (relaxed canonicalization)
        canon_body = self._canonicalize_body_relaxed(body_raw)
        body_hash = base64.b64encode(hashlib.sha256(canon_body).digest()).decode("ascii")

        # Step 2: Determine which headers to sign (only those present)
        parsed_headers = self._parse_headers(headers_raw)
        headers_to_sign = [
            h for h in SIGNED_HEADERS if h in {k.lower() for k, _v in parsed_headers}
        ]

        # Step 3: Build DKIM-Signature header template (b= empty for signing)
        h_field = ":".join(headers_to_sign)
        sig_header_value = (
            f"v=1; a=rsa-sha256; c=relaxed/relaxed;\r\n"
            f"\td={domain}; s={selector};\r\n"
            f"\tt={now};\r\n"
            f"\th={h_field};\r\n"
            f"\tbh={body_hash};\r\n"
            f"\tb="
        )
        # Step 4: Canonicalize headers for signing (relaxed)
        canon_headers = self._canonicalize_headers_relaxed(parsed_headers, headers_to_sign)
        # Append the DKIM-Signature header itself (without trailing CRLF)
        sig_canon = self._canonicalize_header_line_relaxed("dkim-signature", sig_header_value)
        data_to_sign = canon_headers + sig_canon

        # Step 5: RSA-SHA256 signature
        signature_bytes = private_key.sign(
            data_to_sign,
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
        signature_b64 = base64.b64encode(signature_bytes).decode("ascii")

        # Build final DKIM-Signature header
        final_sig = (
            f"DKIM-Signature: v=1; a=rsa-sha256; c=relaxed/relaxed;\r\n"
            f"\td={domain}; s={selector};\r\n"
            f"\tt={now};\r\n"
            f"\th={h_field};\r\n"
            f"\tbh={body_hash};\r\n"
            f"\tb={signature_b64}\r\n"
        )
        return final_sig

    # ------------------------------------------------------------------
    # Canonicalization (RFC 6376 §3.4)
    # ------------------------------------------------------------------

    @staticmethod
    def _split_message(raw: bytes) -> tuple[bytes, bytes]:
        """Split a raw message into headers and body."""
        for sep in (b"\r\n\r\n", b"\n\n"):
            idx = raw.find(sep)
            if idx != -1:
                return raw[:idx], raw[idx + len(sep) :]
        return raw, b""

    @staticmethod
    def _canonicalize_body_relaxed(body: bytes) -> bytes:
        """Relaxed body canonicalization (RFC 6376 §3.4.4).

        - Reduce all sequences of WSP to a single SP
        - Remove all trailing WSP on each line
        - Remove all empty lines at the end of the body
        - Ensure body ends with CRLF
        """
        text = body.decode("utf-8", errors="replace")
        lines = text.split("\n")

        # Process each line
        result_lines: list[str] = []
        for line in lines:
            line = line.rstrip("\r")
            # Reduce sequences of WSP to single SP
            line = re.sub(r"[ \t]+", " ", line)
            # Remove trailing WSP
            line = line.rstrip(" \t")
            result_lines.append(line)

        # Remove trailing empty lines
        while result_lines and result_lines[-1] == "":
            result_lines.pop()

        # Join with CRLF and ensure trailing CRLF
        canon = "\r\n".join(result_lines)
        if canon:
            canon += "\r\n"
        return canon.encode("utf-8")

    @staticmethod
    def _parse_headers(headers_raw: bytes) -> list[tuple[str, str]]:
        """Parse raw headers into (name, value) pairs, handling continuations."""
        text = headers_raw.decode("utf-8", errors="replace")
        result: list[tuple[str, str]] = []

        current_name = ""
        current_value = ""

        for line in text.split("\n"):
            line = line.rstrip("\r")
            if line.startswith((" ", "\t")) and current_name:
                # Continuation line
                current_value += "\r\n" + line
            else:
                # Save previous header
                if current_name:
                    result.append((current_name, current_value))
                # Start new header
                colon = line.find(":")
                if colon > 0:
                    current_name = line[:colon]
                    current_value = line[colon + 1 :]
                else:
                    current_name = ""
                    current_value = ""

        # Don't forget the last header
        if current_name:
            result.append((current_name, current_value))

        return result

    @staticmethod
    def _canonicalize_header_line_relaxed(name: str, value: str) -> bytes:
        """Relaxed header canonicalization for a single header (RFC 6376 §3.4.2).

        - Convert header name to lowercase
        - Unfold header value (remove CRLF before WSP)
        - Reduce all sequences of WSP to a single SP
        - Remove leading/trailing WSP from value
        """
        # Lowercase name
        canon_name = name.lower()
        # Unfold
        canon_value = re.sub(r"\r?\n[ \t]", " ", value)
        # Reduce WSP
        canon_value = re.sub(r"[ \t]+", " ", canon_value)
        # Strip
        canon_value = canon_value.strip()

        return f"{canon_name}:{canon_value}\r\n".encode()

    def _canonicalize_headers_relaxed(
        self,
        parsed_headers: list[tuple[str, str]],
        headers_to_sign: list[str],
    ) -> bytes:
        """Canonicalize headers for DKIM signing (relaxed).

        Processes headers in the order specified by ``headers_to_sign``,
        matching from the bottom of the header block (per RFC 6376 §5.4.2).
        """
        # Build a reverse-order index for each header name
        header_stacks: dict[str, list[tuple[str, str]]] = {}
        for name, value in parsed_headers:
            lower = name.lower()
            if lower not in header_stacks:
                header_stacks[lower] = []
            header_stacks[lower].append((name, value))

        result = b""
        for h in headers_to_sign:
            h_lower = h.lower()
            if h_lower in header_stacks and header_stacks[h_lower]:
                _name, value = header_stacks[h_lower].pop(0)
                result += self._canonicalize_header_line_relaxed(h_lower, value)

        return result


# ---------------------------------------------------------------------------
# CLI: DKIM key generation
# ---------------------------------------------------------------------------


def generate_dkim_keypair(
    domain: str,
    selector: str,
    output_dir: str | Path,
    key_size: int = 2048,
) -> tuple[Path, Path]:
    """Generate an RSA key pair for DKIM signing.

    Args:
        domain: The mail domain (e.g., ``example.com``).
        selector: The DKIM selector (e.g., ``default``).
        output_dir: Base directory for DKIM keys.
        key_size: RSA key size in bits (default: 2048).

    Returns:
        Tuple of (private_key_path, public_key_path).
    """
    base_dir = Path(output_dir) / domain
    base_dir.mkdir(parents=True, exist_ok=True)

    private_key_path = base_dir / f"{selector}.pem"
    public_key_path = base_dir / f"{selector}.pub.pem"

    # Generate RSA key pair
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=key_size,
    )

    # Write private key
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    private_key_path.write_bytes(private_pem)

    # Write public key
    public_key = private_key.public_key()
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    public_key_path.write_bytes(public_pem)

    # Generate DNS TXT record value
    public_der = public_key.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    dns_value = base64.b64encode(public_der).decode("ascii")

    logger.info(
        "Generated DKIM key pair for domain=%s selector=%s",
        domain,
        selector,
    )
    logger.info("Private key: %s", private_key_path)
    logger.info("Public key: %s", public_key_path)
    logger.info(
        'DNS TXT record: %s._domainkey.%s IN TXT "v=DKIM1; k=rsa; p=%s"',
        selector,
        domain,
        dns_value,
    )

    return private_key_path, public_key_path


def cli_generate_dkim() -> None:
    """CLI entry point for ``generate-dkim --domain X --selector Y``."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Generate DKIM RSA 2048-bit key pair for a domain."
    )
    parser.add_argument(
        "--domain",
        required=True,
        help="Mail domain (e.g., example.com)",
    )
    parser.add_argument(
        "--selector",
        default=DEFAULT_SELECTOR,
        help="DKIM selector (default: 'default')",
    )
    parser.add_argument(
        "--output-dir",
        default="/certs/dkim",
        help="Base directory for key output (default: /certs/dkim)",
    )
    parser.add_argument(
        "--key-size",
        type=int,
        default=2048,
        choices=[1024, 2048, 4096],
        help="RSA key size in bits (default: 2048)",
    )

    args = parser.parse_args()

    private_path, public_path = generate_dkim_keypair(
        domain=args.domain,
        selector=args.selector,
        output_dir=args.output_dir,
        key_size=args.key_size,
    )

    print(f"Private key written to: {private_path}")
    print(f"Public key written to: {public_path}")
    print(
        f"\nAdd this DNS TXT record:\n"
        f"  {args.selector}._domainkey.{args.domain}\n"
        f"  (see public key file for the p= value)"
    )
