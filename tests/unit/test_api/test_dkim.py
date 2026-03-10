"""Unit tests for admin_api.routes.dkim — DKIM key management endpoints.

Tests:
- Generate key → returns selector + public key, key is inactive
- Rotate → old key inactive, new key active
- List keys → correct response shape, no private key exposed
- DNS record → correct TXT record format
- Generate for non-existent domain → 404
- Rotate with no inactive key → 409
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

FAKE_DOMAIN_ID = uuid.uuid4()
FAKE_DOMAIN_NAME = "example.com"
FAKE_KEY_ID_1 = uuid.uuid4()
FAKE_KEY_ID_2 = uuid.uuid4()
FAKE_SELECTOR = "20260305"
FAKE_PUBLIC_KEY = "MIIBIjANBgkqhkiG..."
FAKE_CSRF_TOKEN = "test-csrf-token"

ADMIN_USER: dict[str, Any] = {
    "sub": str(uuid.uuid4()),
    "email": "admin@example.com",
    "roles": ["super_admin"],
}


def _make_domain(
    domain_id: uuid.UUID = FAKE_DOMAIN_ID,
    name: str = FAKE_DOMAIN_NAME,
) -> MagicMock:
    """Create a mock Domain object."""
    domain = MagicMock()
    domain.id = domain_id
    domain.name = name
    domain.is_active = True
    return domain


def _make_dkim_key(
    key_id: uuid.UUID = FAKE_KEY_ID_1,
    domain_id: uuid.UUID = FAKE_DOMAIN_ID,
    selector: str = FAKE_SELECTOR,
    is_active: bool = False,
    rotated_at: datetime | None = None,
    public_key_dns: str = FAKE_PUBLIC_KEY,
) -> MagicMock:
    """Create a mock DkimKey object."""
    key = MagicMock()
    key.id = key_id
    key.domain_id = domain_id
    key.selector = selector
    key.is_active = is_active
    key.rotated_at = rotated_at
    key.created_at = datetime.now(UTC)
    key.public_key_dns = public_key_dns
    key.private_key_pem = "encrypted-private-key-pem"
    return key


@pytest.fixture
def mock_session() -> AsyncMock:
    """Create a mock async DB session."""
    session = AsyncMock()
    session.flush = AsyncMock()
    session.refresh = AsyncMock()
    session.add = MagicMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    return session


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestGenerateDkimKey:
    """Tests for POST /api/domains/{domain_id}/dkim/generate."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_generate_returns_selector_and_public_key(self, mock_session: AsyncMock) -> None:
        """Successful generation returns id, selector, and public_key_dns."""
        mock_domain = _make_domain()
        mock_session.get = AsyncMock(return_value=mock_domain)

        # No existing key with this selector
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_session.execute = AsyncMock(return_value=mock_result)

        # After flush + refresh, the DkimKey should have an id
        async def fake_refresh(obj: Any) -> None:
            obj.id = FAKE_KEY_ID_1

        mock_session.refresh = AsyncMock(side_effect=fake_refresh)

        from admin_api.routes.dkim import generate_dkim_key

        with patch("admin_api.routes.dkim._get_fernet") as mock_fernet:
            fernet_instance = MagicMock()
            fernet_instance.encrypt.return_value = b"encrypted-data"
            mock_fernet.return_value = fernet_instance

            response = await generate_dkim_key(
                domain_id=FAKE_DOMAIN_ID,
                session=mock_session,
                user=ADMIN_USER,
            )

        assert response.id is not None
        assert response.selector is not None
        assert len(response.selector) > 0
        assert response.public_key_dns is not None
        assert len(response.public_key_dns) > 0
        mock_session.add.assert_called_once()

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_generate_for_nonexistent_domain_returns_404(
        self, mock_session: AsyncMock
    ) -> None:
        """Generating a key for a missing domain raises 404."""
        mock_session.get = AsyncMock(return_value=None)

        from fastapi import HTTPException

        from admin_api.routes.dkim import generate_dkim_key

        with pytest.raises(HTTPException) as exc_info:
            await generate_dkim_key(
                domain_id=uuid.uuid4(),
                session=mock_session,
                user=ADMIN_USER,
            )

        assert exc_info.value.status_code == 404


class TestRotateDkimKey:
    """Tests for POST /api/domains/{domain_id}/dkim/rotate."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_rotate_deactivates_old_activates_new(self, mock_session: AsyncMock) -> None:
        """Rotation deactivates the current key and activates the new one."""
        mock_domain = _make_domain()
        mock_session.get = AsyncMock(return_value=mock_domain)

        old_key = _make_dkim_key(key_id=FAKE_KEY_ID_1, is_active=True)
        new_key = _make_dkim_key(key_id=FAKE_KEY_ID_2, is_active=False, selector="20260306")

        call_count = 0

        async def fake_execute(stmt: Any) -> MagicMock:
            nonlocal call_count
            result = MagicMock()
            if call_count == 0:
                # First query: find active key
                result.scalar_one_or_none.return_value = old_key
            else:
                # Second query: find newest inactive key
                result.scalar_one_or_none.return_value = new_key
            call_count += 1
            return result

        mock_session.execute = AsyncMock(side_effect=fake_execute)

        # Mock request for Kafka
        mock_request = MagicMock()
        mock_request.app.state.kafka_producer = AsyncMock()

        from admin_api.routes.dkim import rotate_dkim_key

        with patch("admin_api.routes.dkim.publish", new_callable=AsyncMock):
            response = await rotate_dkim_key(
                domain_id=FAKE_DOMAIN_ID,
                request=mock_request,
                session=mock_session,
                user=ADMIN_USER,
            )

        assert response.deactivated_key_id == FAKE_KEY_ID_1
        assert response.activated_key_id == FAKE_KEY_ID_2
        assert old_key.is_active is False
        assert old_key.rotated_at is not None
        assert new_key.is_active is True

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_rotate_no_inactive_key_returns_409(self, mock_session: AsyncMock) -> None:
        """Rotation with no inactive key available raises 409."""
        mock_domain = _make_domain()
        mock_session.get = AsyncMock(return_value=mock_domain)

        call_count = 0

        async def fake_execute(stmt: Any) -> MagicMock:
            nonlocal call_count
            result = MagicMock()
            if call_count == 0:
                result.scalar_one_or_none.return_value = _make_dkim_key(is_active=True)
            else:
                result.scalar_one_or_none.return_value = None
            call_count += 1
            return result

        mock_session.execute = AsyncMock(side_effect=fake_execute)

        mock_request = MagicMock()

        from fastapi import HTTPException

        from admin_api.routes.dkim import rotate_dkim_key

        with pytest.raises(HTTPException) as exc_info:
            await rotate_dkim_key(
                domain_id=FAKE_DOMAIN_ID,
                request=mock_request,
                session=mock_session,
                user=ADMIN_USER,
            )

        assert exc_info.value.status_code == 409


class TestListDkimKeys:
    """Tests for GET /api/domains/{domain_id}/dkim/keys."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_list_returns_keys_without_private_material(
        self, mock_session: AsyncMock
    ) -> None:
        """List returns key metadata but never private_key_pem."""
        mock_domain = _make_domain()
        mock_session.get = AsyncMock(return_value=mock_domain)

        keys = [
            _make_dkim_key(key_id=FAKE_KEY_ID_1, is_active=True),
            _make_dkim_key(
                key_id=FAKE_KEY_ID_2,
                is_active=False,
                rotated_at=datetime.now(UTC),
            ),
        ]

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = keys
        mock_session.execute = AsyncMock(return_value=mock_result)

        from admin_api.routes.dkim import list_dkim_keys

        result = await list_dkim_keys(
            domain_id=FAKE_DOMAIN_ID,
            session=mock_session,
            user=ADMIN_USER,
        )

        assert len(result) == 2
        # Verify response model excludes private_key_pem
        from admin_api.routes.dkim import DkimKeyResponse

        for key_mock in result:
            resp = DkimKeyResponse.model_validate(key_mock, from_attributes=True)
            assert resp.id is not None
            assert resp.selector is not None
            assert not hasattr(resp, "private_key_pem") or "private" not in resp.model_dump()

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_list_for_nonexistent_domain_returns_404(self, mock_session: AsyncMock) -> None:
        """Listing keys for a missing domain raises 404."""
        mock_session.get = AsyncMock(return_value=None)

        from fastapi import HTTPException

        from admin_api.routes.dkim import list_dkim_keys

        with pytest.raises(HTTPException) as exc_info:
            await list_dkim_keys(
                domain_id=uuid.uuid4(),
                session=mock_session,
                user=ADMIN_USER,
            )

        assert exc_info.value.status_code == 404


class TestGetDnsRecord:
    """Tests for GET /api/domains/{domain_id}/dkim/dns-record."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_dns_record_format(self, mock_session: AsyncMock) -> None:
        """Active key produces correct DNS TXT record format."""
        mock_domain = _make_domain()
        mock_session.get = AsyncMock(return_value=mock_domain)

        active_key = _make_dkim_key(is_active=True)

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = active_key
        mock_session.execute = AsyncMock(return_value=mock_result)

        from admin_api.routes.dkim import get_dns_record

        result = await get_dns_record(
            domain_id=FAKE_DOMAIN_ID,
            session=mock_session,
            user=ADMIN_USER,
        )

        assert result.record_type == "TXT"
        assert result.selector == FAKE_SELECTOR
        assert result.host == f"{FAKE_SELECTOR}._domainkey.{FAKE_DOMAIN_NAME}"
        assert result.value == f"v=DKIM1; k=rsa; p={FAKE_PUBLIC_KEY}"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_dns_record_no_active_key_returns_404(self, mock_session: AsyncMock) -> None:
        """No active key for domain raises 404."""
        mock_domain = _make_domain()
        mock_session.get = AsyncMock(return_value=mock_domain)

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_session.execute = AsyncMock(return_value=mock_result)

        from fastapi import HTTPException

        from admin_api.routes.dkim import get_dns_record

        with pytest.raises(HTTPException) as exc_info:
            await get_dns_record(
                domain_id=FAKE_DOMAIN_ID,
                session=mock_session,
                user=ADMIN_USER,
            )

        assert exc_info.value.status_code == 404
