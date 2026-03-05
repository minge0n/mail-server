"""Unit tests for auth_service.jwt — RS256 JWT creation and verification."""

from __future__ import annotations

import hashlib
import uuid

import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from auth_service.jwt import _hash_token, create_access_token, verify_token

# ===================================================================
# Fixtures
# ===================================================================


@pytest.fixture(scope="module")
def rsa_keypair() -> tuple[str, str]:
    """Generate an RSA key pair for testing (module-scoped for speed)."""
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

    public_pem = (
        private_key.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("utf-8")
    )
    return private_pem, public_pem


@pytest.fixture(scope="module")
def another_rsa_keypair() -> tuple[str, str]:
    """Generate a second RSA key pair (wrong key for verification tests)."""
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

    public_pem = (
        private_key.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("utf-8")
    )
    return private_pem, public_pem


# ===================================================================
# create_access_token
# ===================================================================


@pytest.mark.unit
class TestCreateAccessToken:
    """Tests for create_access_token()."""

    def test_returns_string(self, rsa_keypair: tuple[str, str]) -> None:
        private_key, _ = rsa_keypair
        token = create_access_token(
            user_id=uuid.uuid4(),
            email="user@example.com",
            roles=["mailbox_user"],
            mailboxes=["user@example.com"],
            private_key=private_key,
        )
        assert isinstance(token, str)
        assert len(token) > 0

    def test_token_is_valid_jwt(self, rsa_keypair: tuple[str, str]) -> None:
        private_key, public_key = rsa_keypair
        uid = uuid.uuid4()
        token = create_access_token(
            user_id=uid,
            email="user@example.com",
            roles=["mailbox_user"],
            mailboxes=["user@example.com"],
            private_key=private_key,
        )
        # Decode without verification just to check structure
        payload = pyjwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            audience="mail-server",
            issuer="mail-server-auth",
        )
        assert payload is not None

    def test_claims_present(self, rsa_keypair: tuple[str, str]) -> None:
        private_key, public_key = rsa_keypair
        uid = uuid.uuid4()
        email = "admin@example.com"
        roles = ["super_admin", "mailbox_user"]
        mailboxes = ["admin@example.com", "info@example.com"]

        token = create_access_token(
            user_id=uid,
            email=email,
            roles=roles,
            mailboxes=mailboxes,
            private_key=private_key,
        )
        payload = pyjwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            audience="mail-server",
            issuer="mail-server-auth",
        )

        assert payload["sub"] == str(uid)
        assert payload["email"] == email
        assert payload["roles"] == roles
        assert payload["mailboxes"] == mailboxes
        assert payload["iss"] == "mail-server-auth"
        assert payload["aud"] == "mail-server"
        assert "exp" in payload
        assert "iat" in payload

    def test_expiry_seconds_default(self, rsa_keypair: tuple[str, str]) -> None:
        private_key, public_key = rsa_keypair
        token = create_access_token(
            user_id=uuid.uuid4(),
            email="user@example.com",
            roles=[],
            mailboxes=[],
            private_key=private_key,
        )
        payload = pyjwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            audience="mail-server",
            issuer="mail-server-auth",
        )
        assert payload["exp"] - payload["iat"] == 900

    def test_custom_expiry(self, rsa_keypair: tuple[str, str]) -> None:
        private_key, public_key = rsa_keypair
        token = create_access_token(
            user_id=uuid.uuid4(),
            email="user@example.com",
            roles=[],
            mailboxes=[],
            private_key=private_key,
            expiry_seconds=3600,
        )
        payload = pyjwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            audience="mail-server",
            issuer="mail-server-auth",
        )
        assert payload["exp"] - payload["iat"] == 3600

    def test_custom_issuer_and_audience(self, rsa_keypair: tuple[str, str]) -> None:
        private_key, public_key = rsa_keypair
        token = create_access_token(
            user_id=uuid.uuid4(),
            email="user@example.com",
            roles=[],
            mailboxes=[],
            private_key=private_key,
            issuer="custom-issuer",
            audience="custom-audience",
        )
        payload = pyjwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            audience="custom-audience",
            issuer="custom-issuer",
        )
        assert payload["iss"] == "custom-issuer"
        assert payload["aud"] == "custom-audience"


# ===================================================================
# verify_token
# ===================================================================


@pytest.mark.unit
class TestVerifyToken:
    """Tests for verify_token()."""

    def test_valid_token(self, rsa_keypair: tuple[str, str]) -> None:
        private_key, public_key = rsa_keypair
        uid = uuid.uuid4()
        token = create_access_token(
            user_id=uid,
            email="user@example.com",
            roles=["mailbox_user"],
            mailboxes=["user@example.com"],
            private_key=private_key,
        )
        payload = verify_token(token, public_key)
        assert payload is not None
        assert payload["sub"] == str(uid)
        assert payload["email"] == "user@example.com"

    def test_expired_token(self, rsa_keypair: tuple[str, str]) -> None:
        private_key, public_key = rsa_keypair
        token = create_access_token(
            user_id=uuid.uuid4(),
            email="user@example.com",
            roles=[],
            mailboxes=[],
            private_key=private_key,
            expiry_seconds=-10,  # Already expired
        )
        payload = verify_token(token, public_key)
        assert payload is None

    def test_wrong_key(
        self,
        rsa_keypair: tuple[str, str],
        another_rsa_keypair: tuple[str, str],
    ) -> None:
        private_key, _ = rsa_keypair
        _, wrong_public_key = another_rsa_keypair

        token = create_access_token(
            user_id=uuid.uuid4(),
            email="user@example.com",
            roles=[],
            mailboxes=[],
            private_key=private_key,
        )
        payload = verify_token(token, wrong_public_key)
        assert payload is None

    def test_wrong_issuer(self, rsa_keypair: tuple[str, str]) -> None:
        private_key, public_key = rsa_keypair
        token = create_access_token(
            user_id=uuid.uuid4(),
            email="user@example.com",
            roles=[],
            mailboxes=[],
            private_key=private_key,
            issuer="correct-issuer",
        )
        payload = verify_token(token, public_key, issuer="wrong-issuer")
        assert payload is None

    def test_wrong_audience(self, rsa_keypair: tuple[str, str]) -> None:
        private_key, public_key = rsa_keypair
        token = create_access_token(
            user_id=uuid.uuid4(),
            email="user@example.com",
            roles=[],
            mailboxes=[],
            private_key=private_key,
            audience="correct-audience",
        )
        payload = verify_token(token, public_key, audience="wrong-audience")
        assert payload is None

    def test_tampered_token(self, rsa_keypair: tuple[str, str]) -> None:
        private_key, public_key = rsa_keypair
        token = create_access_token(
            user_id=uuid.uuid4(),
            email="user@example.com",
            roles=[],
            mailboxes=[],
            private_key=private_key,
        )
        # Tamper with the payload segment
        parts = token.split(".")
        parts[1] = parts[1] + "tampered"
        tampered = ".".join(parts)
        payload = verify_token(tampered, public_key)
        assert payload is None


# ===================================================================
# Round-trip: create then verify
# ===================================================================


@pytest.mark.unit
class TestJWTRoundTrip:
    """Round-trip tests: create_access_token -> verify_token."""

    def test_round_trip_preserves_all_claims(self, rsa_keypair: tuple[str, str]) -> None:
        private_key, public_key = rsa_keypair
        uid = uuid.uuid4()
        email = "roundtrip@example.com"
        roles = ["super_admin", "operator"]
        mailboxes = ["roundtrip@example.com", "shared@example.com"]

        token = create_access_token(
            user_id=uid,
            email=email,
            roles=roles,
            mailboxes=mailboxes,
            private_key=private_key,
        )
        payload = verify_token(token, public_key)
        assert payload is not None
        assert payload["sub"] == str(uid)
        assert payload["email"] == email
        assert payload["roles"] == roles
        assert payload["mailboxes"] == mailboxes
        assert payload["iss"] == "mail-server-auth"
        assert payload["aud"] == "mail-server"

    def test_round_trip_custom_issuer_audience(self, rsa_keypair: tuple[str, str]) -> None:
        private_key, public_key = rsa_keypair
        token = create_access_token(
            user_id=uuid.uuid4(),
            email="user@example.com",
            roles=[],
            mailboxes=[],
            private_key=private_key,
            issuer="my-auth",
            audience="my-app",
        )
        payload = verify_token(token, public_key, issuer="my-auth", audience="my-app")
        assert payload is not None
        assert payload["iss"] == "my-auth"
        assert payload["aud"] == "my-app"

    def test_round_trip_empty_roles_and_mailboxes(self, rsa_keypair: tuple[str, str]) -> None:
        private_key, public_key = rsa_keypair
        token = create_access_token(
            user_id=uuid.uuid4(),
            email="empty@example.com",
            roles=[],
            mailboxes=[],
            private_key=private_key,
        )
        payload = verify_token(token, public_key)
        assert payload is not None
        assert payload["roles"] == []
        assert payload["mailboxes"] == []


# ===================================================================
# _hash_token
# ===================================================================


@pytest.mark.unit
class TestHashToken:
    """Tests for _hash_token()."""

    def test_deterministic(self) -> None:
        raw = "my-refresh-token-value"
        hash1 = _hash_token(raw)
        hash2 = _hash_token(raw)
        assert hash1 == hash2

    def test_returns_sha256_hex(self) -> None:
        raw = "test-token"
        result = _hash_token(raw)
        expected = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        assert result == expected

    def test_different_inputs_different_hashes(self) -> None:
        assert _hash_token("token-a") != _hash_token("token-b")

    def test_hash_length(self) -> None:
        result = _hash_token("some-value")
        # SHA-256 hex digest is 64 chars
        assert len(result) == 64

    def test_is_hex_string(self) -> None:
        result = _hash_token("another-value")
        int(result, 16)  # Should not raise — valid hex
