"""Unit tests for the ACME v2 client (mail_common.acme).

All HTTP interactions with the ACME server are mocked using httpx's
MockTransport so that tests run without network access.
"""

import json
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from mail_common.acme import (
    AcmeAccount,
    AcmeChallenge,
    AcmeClient,
    _b64url,
    _build_csr,
    _generate_rsa_key,
    _jwk_public,
    _jwk_thumbprint,
    _key_to_pem,
    _pem_to_key,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def rsa_key():
    """Generate a fresh RSA key for tests."""
    return _generate_rsa_key(2048)


@pytest.fixture
def account_key_pem(rsa_key):
    """PEM-encoded account key."""
    return _key_to_pem(rsa_key)


MOCK_DIRECTORY = {
    "newNonce": "https://acme.example.com/acme/new-nonce",
    "newAccount": "https://acme.example.com/acme/new-acct",
    "newOrder": "https://acme.example.com/acme/new-order",
}


# ---------------------------------------------------------------------------
# Helper tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestBase64Url:
    """Test ACME base64url encoding."""

    def test_empty(self) -> None:
        assert _b64url(b"") == ""

    def test_no_padding(self) -> None:
        result = _b64url(b"test")
        assert "=" not in result

    def test_url_safe(self) -> None:
        # bytes that produce + and / in standard base64
        data = b"\xfb\xff\xfe"
        result = _b64url(data)
        assert "+" not in result
        assert "/" not in result


@pytest.mark.unit
class TestRsaKeyOps:
    """Test RSA key generation, serialization, and deserialization."""

    def test_generate_key(self, rsa_key) -> None:
        assert rsa_key.key_size == 2048

    def test_pem_roundtrip(self, rsa_key) -> None:
        pem = _key_to_pem(rsa_key)
        restored = _pem_to_key(pem)
        assert restored.private_numbers().p == rsa_key.private_numbers().p

    def test_pem_to_key_invalid(self) -> None:
        with pytest.raises(Exception):
            _pem_to_key("not a pem")


@pytest.mark.unit
class TestJwk:
    """Test JWK construction and thumbprint."""

    def test_jwk_public_has_required_fields(self, rsa_key) -> None:
        jwk = _jwk_public(rsa_key)
        assert jwk["kty"] == "RSA"
        assert "e" in jwk
        assert "n" in jwk

    def test_thumbprint_is_deterministic(self, rsa_key) -> None:
        t1 = _jwk_thumbprint(rsa_key)
        t2 = _jwk_thumbprint(rsa_key)
        assert t1 == t2
        assert len(t1) > 10  # base64url-encoded SHA-256 is 43 chars

    def test_thumbprint_different_keys(self) -> None:
        k1 = _generate_rsa_key(2048)
        k2 = _generate_rsa_key(2048)
        assert _jwk_thumbprint(k1) != _jwk_thumbprint(k2)


@pytest.mark.unit
class TestKeyAuthorization:
    """Test HTTP-01 key authorization string construction."""

    def test_key_authorization_format(self, rsa_key) -> None:
        token = "test-token-12345"
        thumbprint = _jwk_thumbprint(rsa_key)
        key_authz = f"{token}.{thumbprint}"
        assert key_authz.startswith("test-token-12345.")
        assert len(key_authz.split(".")) == 2


@pytest.mark.unit
class TestCsr:
    """Test CSR generation."""

    def test_build_csr_single_domain(self) -> None:
        key = _generate_rsa_key(2048)
        csr_der = _build_csr(["example.com"], key)
        assert isinstance(csr_der, bytes)
        assert len(csr_der) > 100

    def test_build_csr_multiple_domains(self) -> None:
        key = _generate_rsa_key(2048)
        csr_der = _build_csr(["example.com", "www.example.com", "mail.example.com"], key)
        assert isinstance(csr_der, bytes)

        # Parse the CSR to verify SANs
        from cryptography import x509

        csr = x509.load_der_x509_csr(csr_der)
        san_ext = csr.extensions.get_extension_for_class(x509.SubjectAlternativeName)
        dns_names = san_ext.value.get_values_for_type(x509.DNSName)
        assert "example.com" in dns_names
        assert "www.example.com" in dns_names
        assert "mail.example.com" in dns_names


# ---------------------------------------------------------------------------
# AcmeClient tests (mocked HTTP)
# ---------------------------------------------------------------------------


def _make_mock_transport(responses: list[tuple[int, dict[str, str], bytes | str]]):
    """Create an httpx MockTransport from a list of (status, headers, body).

    Responses are consumed in order.
    """
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        if call_count >= len(responses):
            return httpx.Response(500, text="No more mocked responses")
        status, headers, body = responses[call_count]
        call_count += 1
        content = body if isinstance(body, bytes) else body.encode()
        return httpx.Response(status, headers=headers, content=content)

    return httpx.MockTransport(handler)


@pytest.mark.unit
@pytest.mark.asyncio
class TestAcmeClientCreateAccount:
    """Test ACME account creation."""

    async def test_create_account_success(self) -> None:
        """Account creation should return an AcmeAccount with kid."""
        nonce = "test-nonce-1"
        kid = "https://acme.example.com/acme/acct/12345"

        transport = _make_mock_transport(
            [
                # GET directory
                (200, {}, json.dumps(MOCK_DIRECTORY)),
                # HEAD newNonce
                (200, {"Replay-Nonce": nonce}, ""),
                # POST newAccount
                (
                    201,
                    {"Location": kid, "Replay-Nonce": "nonce-2"},
                    json.dumps({"status": "valid"}),
                ),
            ]
        )

        async with httpx.AsyncClient(transport=transport) as http:
            client = AcmeClient(directory_url="https://acme.example.com/directory")
            client._http = http

            account = await client.create_account("admin@example.com")

        assert isinstance(account, AcmeAccount)
        assert account.kid == kid
        assert "BEGIN RSA PRIVATE KEY" in account.key_pem

    async def test_create_account_failure(self) -> None:
        """Account creation failure should raise RuntimeError."""
        transport = _make_mock_transport(
            [
                (200, {}, json.dumps(MOCK_DIRECTORY)),
                (200, {"Replay-Nonce": "nonce-1"}, ""),
                (403, {"Replay-Nonce": "nonce-2"}, '{"detail":"forbidden"}'),
            ]
        )

        async with httpx.AsyncClient(transport=transport) as http:
            client = AcmeClient(directory_url="https://acme.example.com/directory")
            client._http = http

            with pytest.raises(RuntimeError, match="account creation failed"):
                await client.create_account("bad@example.com")


@pytest.mark.unit
@pytest.mark.asyncio
class TestAcmeClientCreateOrder:
    """Test ACME order creation."""

    async def test_create_order_success(self, account_key_pem) -> None:
        """Order creation should return an AcmeOrder."""
        order_url = "https://acme.example.com/acme/order/1"
        order_body = {
            "status": "pending",
            "identifiers": [{"type": "dns", "value": "mail.example.com"}],
            "authorizations": ["https://acme.example.com/acme/authz/1"],
            "finalize": "https://acme.example.com/acme/order/1/finalize",
        }

        transport = _make_mock_transport(
            [
                (200, {}, json.dumps(MOCK_DIRECTORY)),
                (200, {"Replay-Nonce": "nonce-1"}, ""),
                (
                    201,
                    {
                        "Location": order_url,
                        "Replay-Nonce": "nonce-2",
                    },
                    json.dumps(order_body),
                ),
            ]
        )

        account = AcmeAccount(key_pem=account_key_pem, kid="https://acme.example.com/acct/1")

        async with httpx.AsyncClient(transport=transport) as http:
            client = AcmeClient(directory_url="https://acme.example.com/directory")
            client._http = http

            order = await client.create_order(account, ["mail.example.com"])

        assert order.url == order_url
        assert order.status == "pending"
        assert len(order.authorizations) == 1
        assert order.finalize_url.endswith("/finalize")


@pytest.mark.unit
@pytest.mark.asyncio
class TestAcmeClientChallenge:
    """Test ACME challenge retrieval."""

    async def test_get_http01_challenge(self, account_key_pem) -> None:
        """Should extract the HTTP-01 challenge and compute key authorization."""
        authz_body = {
            "status": "pending",
            "identifier": {"type": "dns", "value": "mail.example.com"},
            "challenges": [
                {
                    "type": "dns-01",
                    "url": "https://acme.example.com/chall/dns-1",
                    "token": "dns-token",
                    "status": "pending",
                },
                {
                    "type": "http-01",
                    "url": "https://acme.example.com/chall/http-1",
                    "token": "http-token-abc",
                    "status": "pending",
                },
            ],
        }

        transport = _make_mock_transport(
            [
                (200, {}, json.dumps(MOCK_DIRECTORY)),
                (200, {"Replay-Nonce": "nonce-1"}, ""),
                (
                    200,
                    {"Replay-Nonce": "nonce-2"},
                    json.dumps(authz_body),
                ),
            ]
        )

        account = AcmeAccount(key_pem=account_key_pem, kid="https://acme.example.com/acct/1")

        async with httpx.AsyncClient(transport=transport) as http:
            client = AcmeClient(directory_url="https://acme.example.com/directory")
            client._http = http

            challenge = await client.get_http01_challenge(
                account,
                "https://acme.example.com/acme/authz/1",
            )

        assert isinstance(challenge, AcmeChallenge)
        assert challenge.token == "http-token-abc"
        assert challenge.key_authorization.startswith("http-token-abc.")
        assert challenge.status == "pending"

    async def test_no_http01_challenge(self, account_key_pem) -> None:
        """Should raise RuntimeError if no HTTP-01 challenge is found."""
        authz_body = {
            "status": "pending",
            "challenges": [
                {
                    "type": "dns-01",
                    "url": "https://acme.example.com/chall/dns-1",
                    "token": "dns-token",
                    "status": "pending",
                },
            ],
        }

        transport = _make_mock_transport(
            [
                (200, {}, json.dumps(MOCK_DIRECTORY)),
                (200, {"Replay-Nonce": "nonce-1"}, ""),
                (200, {"Replay-Nonce": "nonce-2"}, json.dumps(authz_body)),
            ]
        )

        account = AcmeAccount(key_pem=account_key_pem, kid="https://acme.example.com/acct/1")

        async with httpx.AsyncClient(transport=transport) as http:
            client = AcmeClient(directory_url="https://acme.example.com/directory")
            client._http = http

            with pytest.raises(RuntimeError, match="No HTTP-01 challenge"):
                await client.get_http01_challenge(
                    account,
                    "https://acme.example.com/acme/authz/1",
                )


@pytest.mark.unit
@pytest.mark.asyncio
class TestAcmeClientRespond:
    """Test challenge response."""

    async def test_respond_success(self, account_key_pem) -> None:
        """Respond should succeed on 200."""
        transport = _make_mock_transport(
            [
                (200, {}, json.dumps(MOCK_DIRECTORY)),
                (200, {"Replay-Nonce": "nonce-1"}, ""),
                (
                    200,
                    {"Replay-Nonce": "nonce-2"},
                    json.dumps({"status": "pending"}),
                ),
            ]
        )

        account = AcmeAccount(key_pem=account_key_pem, kid="https://acme.example.com/acct/1")
        challenge = AcmeChallenge(
            url="https://acme.example.com/chall/http-1",
            token="test-token",
            key_authorization="test-token.thumbprint",
            status="pending",
        )

        async with httpx.AsyncClient(transport=transport) as http:
            client = AcmeClient(directory_url="https://acme.example.com/directory")
            client._http = http
            await client.respond_to_challenge(account, challenge)

    async def test_respond_failure(self, account_key_pem) -> None:
        """Respond should raise RuntimeError on non-200/201."""
        transport = _make_mock_transport(
            [
                (200, {}, json.dumps(MOCK_DIRECTORY)),
                (200, {"Replay-Nonce": "nonce-1"}, ""),
                (
                    403,
                    {"Replay-Nonce": "nonce-2"},
                    '{"detail":"unauthorized"}',
                ),
            ]
        )

        account = AcmeAccount(key_pem=account_key_pem, kid="https://acme.example.com/acct/1")
        challenge = AcmeChallenge(
            url="https://acme.example.com/chall/http-1",
            token="test-token",
            key_authorization="test-token.thumbprint",
            status="pending",
        )

        async with httpx.AsyncClient(transport=transport) as http:
            client = AcmeClient(directory_url="https://acme.example.com/directory")
            client._http = http
            with pytest.raises(RuntimeError, match="Challenge response failed"):
                await client.respond_to_challenge(account, challenge)


@pytest.mark.unit
@pytest.mark.asyncio
class TestAcmeClientOrderStatus:
    """Test order status polling."""

    async def test_check_order_status(self, account_key_pem) -> None:
        """Should return an updated AcmeOrder."""
        order_body = {
            "status": "ready",
            "identifiers": [{"type": "dns", "value": "mail.example.com"}],
            "authorizations": ["https://acme.example.com/acme/authz/1"],
            "finalize": "https://acme.example.com/acme/order/1/finalize",
            "certificate": None,
        }

        transport = _make_mock_transport(
            [
                (200, {}, json.dumps(MOCK_DIRECTORY)),
                (200, {"Replay-Nonce": "nonce-1"}, ""),
                (200, {"Replay-Nonce": "nonce-2"}, json.dumps(order_body)),
            ]
        )

        account = AcmeAccount(key_pem=account_key_pem, kid="https://acme.example.com/acct/1")

        async with httpx.AsyncClient(transport=transport) as http:
            client = AcmeClient(directory_url="https://acme.example.com/directory")
            client._http = http

            order = await client.check_order_status(
                account,
                "https://acme.example.com/acme/order/1",
            )

        assert order.status == "ready"
        assert order.certificate_url is None
