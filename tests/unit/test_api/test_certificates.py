"""Unit tests for certificate management API endpoints.

Uses FastAPI TestClient with mocked DB sessions and ACME interactions.
"""

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from admin_api.routes.certificates import (
    CertificateResponse,
    _parse_pem_cert,
    _validate_privkey_pem,
    router,
)
from mail_common.models.certificate import AcmeChallengeRecord, Certificate


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _generate_self_signed_cert() -> tuple[str, str]:
    """Generate a self-signed certificate and key PEM pair for testing."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, "test.example.com"),
        ]
    )
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + timedelta(days=365))
        .sign(key, hashes.SHA256())
    )
    fullchain_pem = cert.public_bytes(serialization.Encoding.PEM).decode()
    privkey_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    ).decode()
    return fullchain_pem, privkey_pem


@pytest.fixture
def self_signed_cert():
    """Return (fullchain_pem, privkey_pem) for a self-signed test cert."""
    return _generate_self_signed_cert()


@pytest.fixture
def mock_session():
    """Create a mocked AsyncSession."""
    session = AsyncMock()
    session.flush = AsyncMock()
    session.refresh = AsyncMock()
    session.add = MagicMock()
    session.execute = AsyncMock()
    session.get = AsyncMock()
    session.info = {}
    return session


@pytest.fixture
def mock_user():
    """Return a mock admin user payload."""
    return {
        "sub": str(uuid.uuid4()),
        "email": "admin@example.com",
        "roles": ["super_admin"],
    }


def _make_test_app(mock_session, mock_user) -> FastAPI:
    """Create a minimal FastAPI app with the certificates router."""
    from admin_api.deps import get_session, require_dashboard_access

    app = FastAPI()
    app.include_router(router)

    async def override_session():
        yield mock_session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[require_dashboard_access] = lambda: mock_user

    return app


@pytest.fixture
def test_app(mock_session, mock_user):
    """FastAPI TestClient with mocked dependencies."""
    app = _make_test_app(mock_session, mock_user)
    return app


@pytest.fixture
def client(test_app):
    """TestClient instance."""
    return TestClient(test_app)


# ---------------------------------------------------------------------------
# PEM validation helpers
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPemParsing:
    """Test PEM parsing helpers."""

    def test_parse_valid_pem(self, self_signed_cert) -> None:
        fullchain, _ = self_signed_cert
        cert_obj = _parse_pem_cert(fullchain)
        assert cert_obj.not_valid_before_utc is not None
        assert cert_obj.not_valid_after_utc is not None

    def test_parse_invalid_pem(self) -> None:
        with pytest.raises(ValueError, match="Invalid PEM certificate"):
            _parse_pem_cert("not a cert")

    def test_validate_valid_privkey(self, self_signed_cert) -> None:
        _, privkey = self_signed_cert
        _validate_privkey_pem(privkey)  # Should not raise

    def test_validate_invalid_privkey(self) -> None:
        with pytest.raises(ValueError, match="Invalid PEM private key"):
            _validate_privkey_pem("not a key")


# ---------------------------------------------------------------------------
# List certificates
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestListCertificates:
    """Test GET /certificates."""

    def test_list_empty(self, client, mock_session) -> None:
        """List should return empty list when no certs exist."""
        result_mock = MagicMock()
        scalars_mock = MagicMock()
        scalars_mock.all.return_value = []
        result_mock.scalars.return_value = scalars_mock
        mock_session.execute.return_value = result_mock

        resp = client.get("/certificates")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_list_with_certs(self, client, mock_session) -> None:
        """List should return certificates."""
        now = datetime.now(timezone.utc)
        cert = Certificate(
            id=uuid.uuid4(),
            domain="test.example.com",
            fullchain_pem="---cert---",
            privkey_pem="---key---",
            issuer="manual",
            not_before=now,
            not_after=now + timedelta(days=90),
            is_active=True,
            auto_renew=False,
            created_at=now,
            updated_at=now,
        )

        result_mock = MagicMock()
        scalars_mock = MagicMock()
        scalars_mock.all.return_value = [cert]
        result_mock.scalars.return_value = scalars_mock
        mock_session.execute.return_value = result_mock

        resp = client.get("/certificates")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["domain"] == "test.example.com"
        assert data[0]["issuer"] == "manual"


# ---------------------------------------------------------------------------
# Get certificate detail
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestGetCertificate:
    """Test GET /certificates/{id}."""

    def test_get_existing(self, client, mock_session) -> None:
        now = datetime.now(timezone.utc)
        cert_id = uuid.uuid4()
        cert = Certificate(
            id=cert_id,
            domain="test.example.com",
            fullchain_pem="---fullchain---",
            privkey_pem="---key---",
            issuer="letsencrypt",
            not_before=now,
            not_after=now + timedelta(days=90),
            is_active=True,
            auto_renew=True,
            created_at=now,
            updated_at=now,
        )
        mock_session.get.return_value = cert

        resp = client.get(f"/certificates/{cert_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["domain"] == "test.example.com"
        assert data["fullchain_pem"] == "---fullchain---"

    def test_get_not_found(self, client, mock_session) -> None:
        mock_session.get.return_value = None
        resp = client.get(f"/certificates/{uuid.uuid4()}")
        assert resp.status_code == 404

    def test_get_inactive(self, client, mock_session) -> None:
        now = datetime.now(timezone.utc)
        cert = Certificate(
            id=uuid.uuid4(),
            domain="test.example.com",
            fullchain_pem="---fullchain---",
            privkey_pem="---key---",
            issuer="manual",
            not_before=now,
            not_after=now + timedelta(days=90),
            is_active=False,
            auto_renew=False,
            created_at=now,
            updated_at=now,
        )
        mock_session.get.return_value = cert
        resp = client.get(f"/certificates/{cert.id}")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Upload certificate
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestUploadCertificate:
    """Test POST /certificates/upload."""

    @patch("admin_api.routes.certificates._write_cert_files")
    def test_upload_valid(self, mock_write, client, mock_session, self_signed_cert) -> None:
        fullchain, privkey = self_signed_cert

        # Make refresh populate the mock cert
        async def fake_refresh(obj):
            if obj.id is None:
                obj.id = uuid.uuid4()
            obj.created_at = datetime.now(timezone.utc)
            obj.updated_at = datetime.now(timezone.utc)

        mock_session.refresh = AsyncMock(side_effect=fake_refresh)

        resp = client.post(
            "/certificates/upload",
            json={
                "domain": "test.example.com",
                "fullchain_pem": fullchain,
                "privkey_pem": privkey,
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["domain"] == "test.example.com"
        assert data["issuer"] == "manual"
        assert data["is_active"] is True
        mock_write.assert_called_once()

    def test_upload_invalid_cert(self, client, mock_session) -> None:
        resp = client.post(
            "/certificates/upload",
            json={
                "domain": "test.example.com",
                "fullchain_pem": "not valid",
                "privkey_pem": "not valid",
            },
        )
        assert resp.status_code == 400

    def test_upload_missing_fields(self, client) -> None:
        resp = client.post(
            "/certificates/upload",
            json={"domain": "test.example.com"},
        )
        assert resp.status_code == 422  # Pydantic validation error


# ---------------------------------------------------------------------------
# Delete certificate (soft delete)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDeleteCertificate:
    """Test DELETE /certificates/{id}."""

    def test_delete_existing(self, client, mock_session) -> None:
        now = datetime.now(timezone.utc)
        cert_id = uuid.uuid4()
        cert = Certificate(
            id=cert_id,
            domain="test.example.com",
            fullchain_pem="---cert---",
            privkey_pem="---key---",
            issuer="manual",
            not_before=now,
            not_after=now + timedelta(days=90),
            is_active=True,
            auto_renew=False,
            created_at=now,
            updated_at=now,
        )
        mock_session.get.return_value = cert

        resp = client.delete(f"/certificates/{cert_id}")
        assert resp.status_code == 204
        assert cert.is_active is False

    def test_delete_not_found(self, client, mock_session) -> None:
        mock_session.get.return_value = None
        resp = client.delete(f"/certificates/{uuid.uuid4()}")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Issue certificate (ACME flow)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestIssueCertificate:
    """Test POST /certificates/issue."""

    @patch("admin_api.routes.certificates.AcmeClient")
    def test_issue_creates_challenge(self, mock_acme_cls, client, mock_session) -> None:
        """Issue should create ACME challenges and return them."""
        from mail_common.acme import AcmeAccount, AcmeChallenge, AcmeOrder

        mock_acme = AsyncMock()
        mock_acme_cls.return_value = mock_acme

        mock_acme.create_account.return_value = AcmeAccount(
            key_pem="---key---", kid="https://acme.example.com/acct/1"
        )
        mock_acme.create_order.return_value = AcmeOrder(
            url="https://acme.example.com/order/1",
            status="pending",
            identifiers=[{"type": "dns", "value": "mail.example.com"}],
            authorizations=["https://acme.example.com/authz/1"],
            finalize_url="https://acme.example.com/order/1/finalize",
        )
        mock_acme.get_http01_challenge.return_value = AcmeChallenge(
            url="https://acme.example.com/chall/1",
            token="test-token",
            key_authorization="test-token.thumbprint",
            status="pending",
        )
        mock_acme.respond_to_challenge.return_value = None

        # Make flush/refresh work
        async def fake_refresh(obj):
            if not hasattr(obj, "id") or obj.id is None:
                obj.id = uuid.uuid4()
            obj.created_at = datetime.now(timezone.utc)
            obj.updated_at = datetime.now(timezone.utc)

        mock_session.refresh = AsyncMock(side_effect=fake_refresh)

        resp = client.post(
            "/certificates/issue",
            json={
                "domains": ["mail.example.com"],
                "auto_renew": True,
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert "certificate_id" in data
        assert len(data["challenges"]) == 1
        assert data["challenges"][0]["token"] == "test-token"


# ---------------------------------------------------------------------------
# ACME challenge endpoint
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestAcmeChallengeEndpoint:
    """Test GET /.well-known/acme-challenge/{token}.

    Uses a minimal FastAPI app (no lifespan) to avoid Kafka/DB connections.
    """

    @staticmethod
    def _make_test_app(mock_factory: MagicMock) -> FastAPI:
        """Create a minimal app with just the ACME challenge endpoint."""
        from fastapi.responses import PlainTextResponse

        test_app = FastAPI()
        test_app.state.session_factory = mock_factory

        @test_app.get("/.well-known/acme-challenge/{token}")
        async def serve_acme_challenge(token: str) -> PlainTextResponse:
            factory = test_app.state.session_factory
            async with factory() as session:
                result = await session.execute(
                    select(AcmeChallengeRecord).where(AcmeChallengeRecord.token == token)
                )
                record = result.scalar_one_or_none()
                if record is None:
                    return PlainTextResponse("Not found", status_code=404)
                return PlainTextResponse(
                    record.key_authorization,
                    media_type="application/octet-stream",
                )

        return test_app

    def test_serve_challenge(self) -> None:
        """Should return key authorization for a valid token."""
        record = AcmeChallengeRecord(
            id=uuid.uuid4(),
            certificate_id=uuid.uuid4(),
            token="test-token",
            key_authorization="test-token.thumbprint123",
            status="pending",
        )

        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = record

        mock_session = AsyncMock()
        mock_session.execute.return_value = result_mock
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        mock_factory = MagicMock(return_value=mock_session)
        test_app = self._make_test_app(mock_factory)

        with TestClient(test_app) as c:
            resp = c.get("/.well-known/acme-challenge/test-token")

        assert resp.status_code == 200
        assert resp.text == "test-token.thumbprint123"

    def test_challenge_not_found(self) -> None:
        """Should return 404 for unknown token."""
        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = None

        mock_session = AsyncMock()
        mock_session.execute.return_value = result_mock
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        mock_factory = MagicMock(return_value=mock_session)
        test_app = self._make_test_app(mock_factory)

        with TestClient(test_app) as c:
            resp = c.get("/.well-known/acme-challenge/unknown-token")

        assert resp.status_code == 404
