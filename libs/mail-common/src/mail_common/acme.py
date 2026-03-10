"""Lightweight ACME v2 client (RFC 8555) for automated TLS certificate management.

Uses httpx for async HTTP and the cryptography library for JWS signing,
RSA key generation, CSR creation, and JWK thumbprint computation.
"""

import base64
import hashlib
import json
import logging
from dataclasses import dataclass, field

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID

logger = logging.getLogger(__name__)

LETSENCRYPT_STAGING = "https://acme-staging-v02.api.letsencrypt.org/directory"
LETSENCRYPT_PRODUCTION = "https://acme-v02.api.letsencrypt.org/directory"


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class AcmeAccount:
    """Represents a registered ACME account."""

    key_pem: str  # Account RSA private key in PEM format
    kid: str  # Key ID — the account URL returned by the CA


@dataclass
class AcmeChallenge:
    """Represents a single ACME HTTP-01 challenge."""

    url: str
    token: str
    key_authorization: str
    status: str


@dataclass
class AcmeOrder:
    """Represents an ACME certificate order."""

    url: str
    status: str
    identifiers: list[dict[str, str]]
    authorizations: list[str]
    finalize_url: str
    certificate_url: str | None = None


@dataclass
class AcmeDirectory:
    """Cached ACME directory resource URLs."""

    new_nonce: str = ""
    new_account: str = ""
    new_order: str = ""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _b64url(data: bytes) -> str:
    """Base64url-encode without padding (ACME convention)."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _generate_rsa_key(key_size: int = 2048) -> rsa.RSAPrivateKey:
    """Generate a new RSA private key."""
    return rsa.generate_private_key(public_exponent=65537, key_size=key_size)


def _key_to_pem(key: rsa.RSAPrivateKey) -> str:
    """Serialize an RSA private key to PEM string."""
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")


def _pem_to_key(pem: str) -> rsa.RSAPrivateKey:
    """Load an RSA private key from a PEM string."""
    key = serialization.load_pem_private_key(pem.encode("ascii"), password=None)
    if not isinstance(key, rsa.RSAPrivateKey):
        msg = "Expected RSA private key"
        raise TypeError(msg)
    return key


def _jwk_public(key: rsa.RSAPrivateKey) -> dict[str, str]:
    """Return the JWK public key representation (for new-account requests)."""
    pub = key.public_key().public_numbers()
    e_bytes = pub.e.to_bytes((pub.e.bit_length() + 7) // 8, "big")
    n_bytes = pub.n.to_bytes((pub.n.bit_length() + 7) // 8, "big")
    return {"kty": "RSA", "e": _b64url(e_bytes), "n": _b64url(n_bytes)}


def _jwk_thumbprint(key: rsa.RSAPrivateKey) -> str:
    """Compute the JWK thumbprint per RFC 7638.

    Uses the canonical JSON form with sorted keys: {"e","kty","n"}.
    """
    jwk = _jwk_public(key)
    canonical = json.dumps(
        {"e": jwk["e"], "kty": jwk["kty"], "n": jwk["n"]},
        separators=(",", ":"),
        sort_keys=True,
    )
    digest = hashlib.sha256(canonical.encode("ascii")).digest()
    return _b64url(digest)


def _sign_jws(
    key: rsa.RSAPrivateKey,
    protected: dict[str, object],
    payload: bytes | str,
) -> dict[str, str]:
    """Build a JWS Flattened JSON object with RS256 signature.

    Args:
        key: RSA private key for signing.
        protected: JWS protected header dict.
        payload: Raw payload bytes or empty string for POST-as-GET.

    Returns:
        JWS Flattened JSON dict with protected, payload, signature fields.
    """
    protected_b64 = _b64url(json.dumps(protected).encode("utf-8"))

    if isinstance(payload, str) and payload == "":
        payload_b64 = ""  # POST-as-GET uses empty string
    else:
        payload_b64 = _b64url(payload if isinstance(payload, bytes) else payload.encode("utf-8"))

    signing_input = f"{protected_b64}.{payload_b64}".encode("ascii")
    signature = key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())

    return {
        "protected": protected_b64,
        "payload": payload_b64,
        "signature": _b64url(signature),
    }


def _build_csr(domains: list[str], key: rsa.RSAPrivateKey) -> bytes:
    """Generate a DER-encoded CSR for the given domains.

    The first domain becomes the CN; all domains are included as SANs.
    """
    builder = x509.CertificateSigningRequestBuilder()
    builder = builder.subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, domains[0])]))
    san_names = [x509.DNSName(d) for d in domains]
    builder = builder.add_extension(
        x509.SubjectAlternativeName(san_names),
        critical=False,
    )
    csr = builder.sign(key, hashes.SHA256())
    return csr.public_bytes(serialization.Encoding.DER)


# ---------------------------------------------------------------------------
# AcmeClient
# ---------------------------------------------------------------------------


class AcmeClient:
    """Async ACME v2 client for certificate issuance and renewal.

    Implements the RFC 8555 protocol flow: directory discovery, account
    registration, order creation, HTTP-01 challenge, finalization.
    """

    def __init__(self, directory_url: str = LETSENCRYPT_PRODUCTION) -> None:
        self._directory_url = directory_url
        self._directory: AcmeDirectory | None = None
        self._nonce: str | None = None
        self._http: httpx.AsyncClient | None = None

    async def _client(self) -> httpx.AsyncClient:
        """Return (or lazily create) the httpx client."""
        if self._http is None or self._http.is_closed:
            self._http = httpx.AsyncClient(timeout=30.0)
        return self._http

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        if self._http and not self._http.is_closed:
            await self._http.aclose()
            self._http = None

    # -- Directory & nonce ---------------------------------------------------

    async def _ensure_directory(self) -> AcmeDirectory:
        """Fetch and cache the ACME directory."""
        if self._directory is not None:
            return self._directory

        client = await self._client()
        resp = await client.get(self._directory_url)
        resp.raise_for_status()
        data = resp.json()

        self._directory = AcmeDirectory(
            new_nonce=data["newNonce"],
            new_account=data["newAccount"],
            new_order=data["newOrder"],
        )
        return self._directory

    async def _get_nonce(self) -> str:
        """Get a fresh anti-replay nonce.

        Uses a cached nonce if available, otherwise fetches one from newNonce.
        """
        if self._nonce:
            nonce = self._nonce
            self._nonce = None
            return nonce

        directory = await self._ensure_directory()
        client = await self._client()
        resp = await client.head(directory.new_nonce)
        resp.raise_for_status()
        return resp.headers["Replay-Nonce"]

    def _save_nonce(self, resp: httpx.Response) -> None:
        """Cache the nonce from a response header for the next request."""
        nonce = resp.headers.get("Replay-Nonce")
        if nonce:
            self._nonce = nonce

    # -- Signed requests -----------------------------------------------------

    async def _signed_request(
        self,
        url: str,
        key: rsa.RSAPrivateKey,
        payload: dict[str, object] | str,
        *,
        kid: str | None = None,
    ) -> httpx.Response:
        """Send a JWS-signed POST to an ACME endpoint.

        Args:
            url: The ACME endpoint URL.
            key: RSA private key for signing.
            payload: Payload dict (or empty string for POST-as-GET).
            kid: Account key ID. If None, uses JWK in the protected header
                (for new-account requests only).

        Returns:
            The httpx Response object.
        """
        nonce = await self._get_nonce()

        protected: dict[str, object] = {
            "alg": "RS256",
            "nonce": nonce,
            "url": url,
        }
        if kid:
            protected["kid"] = kid
        else:
            protected["jwk"] = _jwk_public(key)

        payload_bytes: bytes | str
        if isinstance(payload, str) and payload == "":
            payload_bytes = ""
        else:
            payload_bytes = json.dumps(payload).encode("utf-8")

        body = _sign_jws(key, protected, payload_bytes)

        client = await self._client()
        resp = await client.post(
            url,
            json=body,
            headers={"Content-Type": "application/jose+json"},
        )
        self._save_nonce(resp)
        return resp

    # -- Public API ----------------------------------------------------------

    async def create_account(self, email: str) -> AcmeAccount:
        """Register a new ACME account (or retrieve an existing one).

        Args:
            email: Contact email for the account.

        Returns:
            AcmeAccount with the account key PEM and key ID.
        """
        directory = await self._ensure_directory()
        key = _generate_rsa_key(4096)

        payload = {
            "termsOfServiceAgreed": True,
            "contact": [f"mailto:{email}"],
        }

        resp = await self._signed_request(directory.new_account, key, payload)
        if resp.status_code not in (200, 201):
            msg = f"ACME account creation failed: {resp.status_code} {resp.text}"
            raise RuntimeError(msg)

        kid = resp.headers["Location"]
        logger.info("ACME account registered: %s", kid)

        return AcmeAccount(key_pem=_key_to_pem(key), kid=kid)

    async def create_order(self, account: AcmeAccount, domains: list[str]) -> AcmeOrder:
        """Create a new certificate order for the given domains.

        Args:
            account: Registered ACME account.
            domains: List of domain names for the certificate.

        Returns:
            AcmeOrder with authorization URLs and finalize URL.
        """
        directory = await self._ensure_directory()
        key = _pem_to_key(account.key_pem)

        payload = {
            "identifiers": [{"type": "dns", "value": d} for d in domains],
        }

        resp = await self._signed_request(directory.new_order, key, payload, kid=account.kid)
        if resp.status_code not in (200, 201):
            msg = f"ACME order creation failed: {resp.status_code} {resp.text}"
            raise RuntimeError(msg)

        data = resp.json()
        order_url = resp.headers["Location"]

        logger.info("ACME order created: %s (domains=%s)", order_url, domains)

        return AcmeOrder(
            url=order_url,
            status=data["status"],
            identifiers=data["identifiers"],
            authorizations=data["authorizations"],
            finalize_url=data["finalize"],
            certificate_url=data.get("certificate"),
        )

    async def get_http01_challenge(self, account: AcmeAccount, authz_url: str) -> AcmeChallenge:
        """Retrieve the HTTP-01 challenge from an authorization URL.

        Args:
            account: Registered ACME account.
            authz_url: Authorization URL from the order.

        Returns:
            AcmeChallenge with token and key_authorization for HTTP-01.

        Raises:
            RuntimeError: If no HTTP-01 challenge is found.
        """
        key = _pem_to_key(account.key_pem)

        resp = await self._signed_request(authz_url, key, "", kid=account.kid)
        resp.raise_for_status()
        data = resp.json()

        for challenge in data["challenges"]:
            if challenge["type"] == "http-01":
                token: str = challenge["token"]
                thumbprint = _jwk_thumbprint(key)
                key_authz = f"{token}.{thumbprint}"

                return AcmeChallenge(
                    url=challenge["url"],
                    token=token,
                    key_authorization=key_authz,
                    status=challenge["status"],
                )

        msg = f"No HTTP-01 challenge found at {authz_url}"
        raise RuntimeError(msg)

    async def respond_to_challenge(self, account: AcmeAccount, challenge: AcmeChallenge) -> None:
        """Notify the ACME server that the challenge is ready for validation.

        The HTTP-01 token file must already be served before calling this.

        Args:
            account: Registered ACME account.
            challenge: The challenge to respond to.
        """
        key = _pem_to_key(account.key_pem)

        resp = await self._signed_request(challenge.url, key, {}, kid=account.kid)
        if resp.status_code not in (200, 201):
            msg = f"Challenge response failed: {resp.status_code} {resp.text}"
            raise RuntimeError(msg)

        logger.info("Challenge response sent for token=%s", challenge.token)

    async def check_order_status(self, account: AcmeAccount, order_url: str) -> AcmeOrder:
        """Poll the order URL to check its current status.

        Args:
            account: Registered ACME account.
            order_url: The order URL to check.

        Returns:
            Updated AcmeOrder with current status.
        """
        key = _pem_to_key(account.key_pem)

        resp = await self._signed_request(order_url, key, "", kid=account.kid)
        resp.raise_for_status()
        data = resp.json()

        return AcmeOrder(
            url=order_url,
            status=data["status"],
            identifiers=data["identifiers"],
            authorizations=data["authorizations"],
            finalize_url=data["finalize"],
            certificate_url=data.get("certificate"),
        )

    async def finalize_order(
        self,
        account: AcmeAccount,
        order: AcmeOrder,
        domains: list[str],
    ) -> str:
        """Finalize the order by submitting a CSR and downloading the certificate.

        Generates a new RSA key pair for the certificate and builds a CSR
        with the requested domains as SANs.

        Args:
            account: Registered ACME account.
            order: An order in "ready" status.
            domains: Domain names matching the order identifiers.

        Returns:
            Tuple-like string isn't used — returns PEM certificate chain.

        Raises:
            RuntimeError: If finalization or certificate download fails.
        """
        account_key = _pem_to_key(account.key_pem)
        cert_key = _generate_rsa_key(2048)

        csr_der = _build_csr(domains, cert_key)
        payload = {"csr": _b64url(csr_der)}

        resp = await self._signed_request(order.finalize_url, account_key, payload, kid=account.kid)
        if resp.status_code not in (200, 201):
            msg = f"Order finalization failed: {resp.status_code} {resp.text}"
            raise RuntimeError(msg)

        # Poll until order reaches "valid" and certificate URL is available
        finalized = resp.json()
        cert_url = finalized.get("certificate")
        if not cert_url:
            # Order might still be "processing"; poll
            import asyncio

            for _ in range(10):
                await asyncio.sleep(2)
                updated = await self.check_order_status(account, order.url)
                if updated.certificate_url:
                    cert_url = updated.certificate_url
                    break
            else:
                msg = "Timed out waiting for certificate URL"
                raise RuntimeError(msg)

        # Download the certificate chain
        resp = await self._signed_request(cert_url, account_key, "", kid=account.kid)
        resp.raise_for_status()

        fullchain_pem = resp.text
        privkey_pem = _key_to_pem(cert_key)

        logger.info(
            "Certificate issued for domains=%s (cert_url=%s)",
            domains,
            cert_url,
        )

        # Return fullchain + privkey concatenated, separated by a sentinel
        # Caller should split on the sentinel
        return f"{fullchain_pem}\n---PRIVKEY---\n{privkey_pem}"
