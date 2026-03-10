"""Unit tests for admin_api.routes.domains — DNS verification + DNS guide.

Tests:
- PTR verification: pass, fail (mismatch), no PTR record
- MTA-STS verification: valid, invalid (no v=STSv1), missing
- TLS-RPT verification: valid, invalid, missing
- DNS guide: all records ok, some missing, some mismatch
- DNS guide for domain with no DKIM key → DKIM record status "missing"
- Verification updates domain model in DB
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Test constants
# ---------------------------------------------------------------------------

FAKE_DOMAIN_ID = uuid.uuid4()
FAKE_DOMAIN_NAME = "example.com"
FAKE_HOSTNAME = "mail.example.com"
FAKE_SERVER_IP = "93.184.216.34"
FAKE_DKIM_SELECTOR = "20260305"
FAKE_DKIM_PUBLIC_KEY = "MIIBIjANBgkqhkiG..."

ADMIN_USER: dict[str, Any] = {
    "sub": str(uuid.uuid4()),
    "email": "admin@example.com",
    "roles": ["super_admin"],
}


# ---------------------------------------------------------------------------
# Mock helpers
# ---------------------------------------------------------------------------


def _make_domain(
    domain_id: uuid.UUID = FAKE_DOMAIN_ID,
    name: str = FAKE_DOMAIN_NAME,
) -> MagicMock:
    """Create a mock Domain object with all verification columns."""
    domain = MagicMock()
    domain.id = domain_id
    domain.name = name
    domain.is_active = True
    domain.mx_verified = False
    domain.spf_verified = False
    domain.dkim_verified = False
    domain.dmarc_verified = False
    domain.ptr_verified = False
    domain.mta_sts_verified = False
    domain.tls_rpt_verified = False
    return domain


def _make_dkim_key(
    domain_id: uuid.UUID = FAKE_DOMAIN_ID,
    selector: str = FAKE_DKIM_SELECTOR,
    public_key_dns: str = FAKE_DKIM_PUBLIC_KEY,
    is_active: bool = True,
) -> MagicMock:
    """Create a mock DkimKey."""
    key = MagicMock()
    key.id = uuid.uuid4()
    key.domain_id = domain_id
    key.selector = selector
    key.public_key_dns = public_key_dns
    key.is_active = is_active
    key.created_at = datetime.now(UTC)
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


def _patch_get_hostname(hostname: str = FAKE_HOSTNAME):
    """Patch _get_hostname to return a fixed value."""
    return patch(
        "admin_api.routes.domains._get_hostname",
        new_callable=AsyncMock,
        return_value=hostname,
    )


# ---------------------------------------------------------------------------
# PTR verification tests
# ---------------------------------------------------------------------------


class TestPtrVerification:
    """Tests for PTR/rDNS verification."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_ptr_pass(self) -> None:
        """PTR check passes when rDNS resolves back to hostname."""
        from admin_api.routes.domains import _check_ptr

        with (
            patch(
                "admin_api.routes.domains._resolve_a",
                new_callable=AsyncMock,
                return_value=[FAKE_SERVER_IP],
            ),
            patch(
                "admin_api.routes.domains._resolve_aaaa",
                new_callable=AsyncMock,
                return_value=[],
            ),
            patch(
                "admin_api.routes.domains._resolve_ptr",
                new_callable=AsyncMock,
                return_value=[FAKE_HOSTNAME],
            ),
        ):
            result = await _check_ptr(FAKE_HOSTNAME)

        assert result is True

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_ptr_fail_mismatch(self) -> None:
        """PTR check fails when rDNS returns a different hostname."""
        from admin_api.routes.domains import _check_ptr

        with (
            patch(
                "admin_api.routes.domains._resolve_a",
                new_callable=AsyncMock,
                return_value=[FAKE_SERVER_IP],
            ),
            patch(
                "admin_api.routes.domains._resolve_aaaa",
                new_callable=AsyncMock,
                return_value=[],
            ),
            patch(
                "admin_api.routes.domains._resolve_ptr",
                new_callable=AsyncMock,
                return_value=["other.host.com"],
            ),
        ):
            result = await _check_ptr(FAKE_HOSTNAME)

        assert result is False

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_ptr_fail_no_record(self) -> None:
        """PTR check fails when no PTR record exists."""
        from admin_api.routes.domains import _check_ptr

        with (
            patch(
                "admin_api.routes.domains._resolve_a",
                new_callable=AsyncMock,
                return_value=[FAKE_SERVER_IP],
            ),
            patch(
                "admin_api.routes.domains._resolve_aaaa",
                new_callable=AsyncMock,
                return_value=[],
            ),
            patch(
                "admin_api.routes.domains._resolve_ptr",
                new_callable=AsyncMock,
                return_value=[],
            ),
        ):
            result = await _check_ptr(FAKE_HOSTNAME)

        assert result is False

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_ptr_localhost_returns_false(self) -> None:
        """PTR check returns False for localhost hostname."""
        from admin_api.routes.domains import _check_ptr

        result = await _check_ptr("localhost")
        assert result is False


# ---------------------------------------------------------------------------
# MTA-STS verification tests
# ---------------------------------------------------------------------------


class TestMtaStsVerification:
    """Tests for MTA-STS verification."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_mta_sts_valid(self) -> None:
        """MTA-STS passes with valid TXT record and valid policy file."""
        from admin_api.routes.domains import _check_mta_sts

        policy_body = "version: STSv1\nmode: enforce\nmx: mail.example.com\nmax_age: 86400\n"
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = policy_body

        with (
            patch(
                "admin_api.routes.domains._resolve_txt",
                new_callable=AsyncMock,
                return_value=["v=STSv1; id=20260305T010101"],
            ),
            patch("admin_api.routes.domains.httpx.AsyncClient") as mock_client_cls,
        ):
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            result = await _check_mta_sts(FAKE_DOMAIN_NAME)

        assert result is True

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_mta_sts_invalid_no_v_sts(self) -> None:
        """MTA-STS fails when TXT record doesn't start with v=STSv1."""
        from admin_api.routes.domains import _check_mta_sts

        with patch(
            "admin_api.routes.domains._resolve_txt",
            new_callable=AsyncMock,
            return_value=["v=spf1 include:example.com"],
        ):
            result = await _check_mta_sts(FAKE_DOMAIN_NAME)

        assert result is False

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_mta_sts_missing(self) -> None:
        """MTA-STS fails when no TXT record exists."""
        from admin_api.routes.domains import _check_mta_sts

        with patch(
            "admin_api.routes.domains._resolve_txt",
            new_callable=AsyncMock,
            return_value=[],
        ):
            result = await _check_mta_sts(FAKE_DOMAIN_NAME)

        assert result is False

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_mta_sts_invalid_policy_no_version(self) -> None:
        """MTA-STS fails when policy file is missing version field."""
        from admin_api.routes.domains import _check_mta_sts

        policy_body = "mode: enforce\nmx: mail.example.com\nmax_age: 86400\n"
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = policy_body

        with (
            patch(
                "admin_api.routes.domains._resolve_txt",
                new_callable=AsyncMock,
                return_value=["v=STSv1; id=20260305T010101"],
            ),
            patch("admin_api.routes.domains.httpx.AsyncClient") as mock_client_cls,
        ):
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            result = await _check_mta_sts(FAKE_DOMAIN_NAME)

        assert result is False


# ---------------------------------------------------------------------------
# TLS-RPT verification tests
# ---------------------------------------------------------------------------


class TestTlsRptVerification:
    """Tests for TLS-RPT verification."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_tls_rpt_valid(self) -> None:
        """TLS-RPT passes with valid v=TLSRPTv1 record containing rua=."""
        from admin_api.routes.domains import _check_tls_rpt

        with patch(
            "admin_api.routes.domains._resolve_txt",
            new_callable=AsyncMock,
            return_value=["v=TLSRPTv1; rua=mailto:reports@example.com"],
        ):
            result = await _check_tls_rpt(FAKE_DOMAIN_NAME)

        assert result is True

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_tls_rpt_invalid_no_rua(self) -> None:
        """TLS-RPT fails when record has v=TLSRPTv1 but no rua= directive."""
        from admin_api.routes.domains import _check_tls_rpt

        with patch(
            "admin_api.routes.domains._resolve_txt",
            new_callable=AsyncMock,
            return_value=["v=TLSRPTv1;"],
        ):
            result = await _check_tls_rpt(FAKE_DOMAIN_NAME)

        assert result is False

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_tls_rpt_missing(self) -> None:
        """TLS-RPT fails when no TXT record exists."""
        from admin_api.routes.domains import _check_tls_rpt

        with patch(
            "admin_api.routes.domains._resolve_txt",
            new_callable=AsyncMock,
            return_value=[],
        ):
            result = await _check_tls_rpt(FAKE_DOMAIN_NAME)

        assert result is False

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_tls_rpt_invalid_wrong_version(self) -> None:
        """TLS-RPT fails when record doesn't start with v=TLSRPTv1."""
        from admin_api.routes.domains import _check_tls_rpt

        with patch(
            "admin_api.routes.domains._resolve_txt",
            new_callable=AsyncMock,
            return_value=["v=TLSRPTv2; rua=mailto:reports@example.com"],
        ):
            result = await _check_tls_rpt(FAKE_DOMAIN_NAME)

        assert result is False


# ---------------------------------------------------------------------------
# Full verification endpoint tests
# ---------------------------------------------------------------------------


class TestVerifyDns:
    """Tests for POST /api/domains/{id}/verify — full 7-check verification."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_verify_updates_all_seven_fields(self, mock_session: AsyncMock) -> None:
        """Verification updates all 7 domain columns in DB."""
        mock_domain = _make_domain()
        mock_session.get = AsyncMock(return_value=mock_domain)

        fake_result = MagicMock()
        fake_result.mx_verified = True
        fake_result.spf_verified = True
        fake_result.dkim_verified = False
        fake_result.dmarc_verified = True
        fake_result.ptr_verified = True
        fake_result.mta_sts_verified = False
        fake_result.tls_rpt_verified = True

        from admin_api.routes.domains import verify_dns

        with (
            _patch_get_hostname(),
            patch(
                "admin_api.routes.domains.verify_domain_dns",
                new_callable=AsyncMock,
                return_value=fake_result,
            ),
        ):
            result = await verify_dns(
                domain_id=FAKE_DOMAIN_ID,
                session=mock_session,
                user=ADMIN_USER,
            )

        assert result.mx_verified is True
        assert result.spf_verified is True
        assert result.dkim_verified is False
        assert result.dmarc_verified is True
        assert result.ptr_verified is True
        assert result.mta_sts_verified is False
        assert result.tls_rpt_verified is True

        # Verify domain model was updated
        assert mock_domain.mx_verified is True
        assert mock_domain.ptr_verified is True
        assert mock_domain.mta_sts_verified is False
        assert mock_domain.tls_rpt_verified is True
        mock_session.flush.assert_awaited_once()

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_verify_nonexistent_domain_returns_404(self, mock_session: AsyncMock) -> None:
        """Verifying a non-existent domain raises 404."""
        mock_session.get = AsyncMock(return_value=None)

        from fastapi import HTTPException

        from admin_api.routes.domains import verify_dns

        with pytest.raises(HTTPException) as exc_info:
            await verify_dns(
                domain_id=uuid.uuid4(),
                session=mock_session,
                user=ADMIN_USER,
            )

        assert exc_info.value.status_code == 404


# ---------------------------------------------------------------------------
# DNS guide endpoint tests
# ---------------------------------------------------------------------------


class TestDnsGuide:
    """Tests for GET /api/domains/{id}/dns-guide."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_dns_guide_all_ok(self, mock_session: AsyncMock) -> None:
        """DNS guide returns all 'ok' when records match expected values."""
        mock_domain = _make_domain()
        mock_session.get = AsyncMock(return_value=mock_domain)

        dkim_key = _make_dkim_key()

        # Mock _get_active_dkim_key
        dkim_result = MagicMock()
        dkim_result.scalar_one_or_none.return_value = dkim_key

        # Mock _get_server_config → hostname
        config_result = MagicMock()
        config_result.scalar_one_or_none.return_value = FAKE_HOSTNAME

        call_count = 0

        async def fake_execute(stmt: Any) -> MagicMock:
            nonlocal call_count
            result = MagicMock()
            if call_count == 0:
                # First: server_config query for hostname
                result.scalar_one_or_none.return_value = FAKE_HOSTNAME
            elif call_count == 1:
                # Second: DKIM key query
                result.scalar_one_or_none.return_value = dkim_key
            else:
                result.scalar_one_or_none.return_value = None
            call_count += 1
            return result

        mock_session.execute = AsyncMock(side_effect=fake_execute)

        dkim_host = f"{FAKE_DKIM_SELECTOR}._domainkey.{FAKE_DOMAIN_NAME}"
        dkim_value = f"v=DKIM1; k=rsa; p={FAKE_DKIM_PUBLIC_KEY}"
        dmarc_value = f"v=DMARC1; p=none; rua=mailto:postmaster@{FAKE_DOMAIN_NAME}"
        tls_rpt_value = f"v=TLSRPTv1; rua=mailto:postmaster@{FAKE_DOMAIN_NAME}"

        resolve_map: dict[str, list[str]] = {
            FAKE_DOMAIN_NAME: [f"v=spf1 ip4:{FAKE_SERVER_IP} -all"],
            dkim_host: [dkim_value],
            f"_dmarc.{FAKE_DOMAIN_NAME}": [dmarc_value],
            f"_mta-sts.{FAKE_DOMAIN_NAME}": ["v=STSv1; id=20260305"],
            f"_smtp._tls.{FAKE_DOMAIN_NAME}": [tls_rpt_value],
        }

        from admin_api.routes.domains import get_dns_guide

        with (
            patch(
                "admin_api.routes.domains._resolve_a",
                new_callable=AsyncMock,
                return_value=[FAKE_SERVER_IP],
            ),
            patch(
                "admin_api.routes.domains._resolve_mx",
                new_callable=AsyncMock,
                return_value=[f"10 {FAKE_HOSTNAME}."],
            ),
            patch(
                "admin_api.routes.domains._resolve_txt",
                new_callable=AsyncMock,
                side_effect=lambda name: resolve_map.get(name, []),
            ),
        ):
            result = await get_dns_guide(
                domain_id=FAKE_DOMAIN_ID,
                session=mock_session,
                user=ADMIN_USER,
            )

        assert len(result.records) == 7

        # Check statuses by type/host
        by_host = {r.host: r for r in result.records}

        assert by_host[FAKE_HOSTNAME].status == "ok"  # A record
        assert by_host[FAKE_DOMAIN_NAME].status == "ok"  # SPF
        assert by_host[dkim_host].status == "ok"  # DKIM
        assert by_host[f"_dmarc.{FAKE_DOMAIN_NAME}"].status == "ok"  # DMARC
        assert by_host[f"_mta-sts.{FAKE_DOMAIN_NAME}"].status == "ok"  # MTA-STS
        assert by_host[f"_smtp._tls.{FAKE_DOMAIN_NAME}"].status == "ok"  # TLS-RPT

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_dns_guide_some_missing(self, mock_session: AsyncMock) -> None:
        """DNS guide returns 'missing' for records not found in DNS."""
        mock_domain = _make_domain()
        mock_session.get = AsyncMock(return_value=mock_domain)

        call_count = 0

        async def fake_execute(stmt: Any) -> MagicMock:
            nonlocal call_count
            result = MagicMock()
            if call_count == 0:
                result.scalar_one_or_none.return_value = FAKE_HOSTNAME
            else:
                # No DKIM key
                result.scalar_one_or_none.return_value = None
            call_count += 1
            return result

        mock_session.execute = AsyncMock(side_effect=fake_execute)

        from admin_api.routes.domains import get_dns_guide

        with (
            patch(
                "admin_api.routes.domains._resolve_a",
                new_callable=AsyncMock,
                return_value=[FAKE_SERVER_IP],
            ),
            patch(
                "admin_api.routes.domains._resolve_mx",
                new_callable=AsyncMock,
                return_value=[],
            ),
            patch(
                "admin_api.routes.domains._resolve_txt",
                new_callable=AsyncMock,
                return_value=[],
            ),
        ):
            result = await get_dns_guide(
                domain_id=FAKE_DOMAIN_ID,
                session=mock_session,
                user=ADMIN_USER,
            )

        by_host = {r.host: r for r in result.records}

        # MX should be missing
        assert by_host[FAKE_DOMAIN_NAME].status == "missing"
        # DKIM should be missing (no key, no DNS)
        dkim_host = f"default._domainkey.{FAKE_DOMAIN_NAME}"
        assert by_host[dkim_host].status == "missing"
        # MTA-STS should be missing
        assert by_host[f"_mta-sts.{FAKE_DOMAIN_NAME}"].status == "missing"
        # TLS-RPT should be missing
        assert by_host[f"_smtp._tls.{FAKE_DOMAIN_NAME}"].status == "missing"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_dns_guide_mismatch(self, mock_session: AsyncMock) -> None:
        """DNS guide returns 'mismatch' for records that don't match expected."""
        mock_domain = _make_domain()
        mock_session.get = AsyncMock(return_value=mock_domain)

        dkim_key = _make_dkim_key()

        call_count = 0

        async def fake_execute(stmt: Any) -> MagicMock:
            nonlocal call_count
            result = MagicMock()
            if call_count == 0:
                result.scalar_one_or_none.return_value = FAKE_HOSTNAME
            elif call_count == 1:
                result.scalar_one_or_none.return_value = dkim_key
            else:
                result.scalar_one_or_none.return_value = None
            call_count += 1
            return result

        mock_session.execute = AsyncMock(side_effect=fake_execute)

        dkim_host = f"{FAKE_DKIM_SELECTOR}._domainkey.{FAKE_DOMAIN_NAME}"
        resolve_map: dict[str, list[str]] = {
            FAKE_DOMAIN_NAME: ["v=spf1 include:other.com -all"],
            dkim_host: ["v=DKIM1; k=rsa; p=DIFFERENTKEY"],
            f"_dmarc.{FAKE_DOMAIN_NAME}": ["v=DMARC1; p=quarantine; rua=mailto:other@other.com"],
            f"_mta-sts.{FAKE_DOMAIN_NAME}": [],
            f"_smtp._tls.{FAKE_DOMAIN_NAME}": [],
        }

        from admin_api.routes.domains import get_dns_guide

        with (
            patch(
                "admin_api.routes.domains._resolve_a",
                new_callable=AsyncMock,
                return_value=[FAKE_SERVER_IP],
            ),
            patch(
                "admin_api.routes.domains._resolve_mx",
                new_callable=AsyncMock,
                return_value=["10 other-server.com."],
            ),
            patch(
                "admin_api.routes.domains._resolve_txt",
                new_callable=AsyncMock,
                side_effect=lambda name: resolve_map.get(name, []),
            ),
        ):
            result = await get_dns_guide(
                domain_id=FAKE_DOMAIN_ID,
                session=mock_session,
                user=ADMIN_USER,
            )

        by_host = {r.host: r for r in result.records}

        # SPF record exists but is different → mismatch
        assert by_host[FAKE_DOMAIN_NAME].status == "mismatch"
        # DKIM record exists but different key → mismatch
        assert by_host[dkim_host].status == "mismatch"
        # DMARC record exists but different → mismatch
        assert by_host[f"_dmarc.{FAKE_DOMAIN_NAME}"].status == "mismatch"
        # MX record exists but points elsewhere → mismatch
        mx_entry = next(r for r in result.records if r.host == FAKE_DOMAIN_NAME and r.type == "MX")
        assert mx_entry.status == "mismatch"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_dns_guide_no_dkim_key_shows_missing(self, mock_session: AsyncMock) -> None:
        """DNS guide with no active DKIM key shows DKIM as 'missing'."""
        mock_domain = _make_domain()
        mock_session.get = AsyncMock(return_value=mock_domain)

        call_count = 0

        async def fake_execute(stmt: Any) -> MagicMock:
            nonlocal call_count
            result = MagicMock()
            if call_count == 0:
                result.scalar_one_or_none.return_value = FAKE_HOSTNAME
            else:
                # No active DKIM key
                result.scalar_one_or_none.return_value = None
            call_count += 1
            return result

        mock_session.execute = AsyncMock(side_effect=fake_execute)

        from admin_api.routes.domains import get_dns_guide

        with (
            patch(
                "admin_api.routes.domains._resolve_a",
                new_callable=AsyncMock,
                return_value=[FAKE_SERVER_IP],
            ),
            patch(
                "admin_api.routes.domains._resolve_mx",
                new_callable=AsyncMock,
                return_value=[],
            ),
            patch(
                "admin_api.routes.domains._resolve_txt",
                new_callable=AsyncMock,
                return_value=[],
            ),
        ):
            result = await get_dns_guide(
                domain_id=FAKE_DOMAIN_ID,
                session=mock_session,
                user=ADMIN_USER,
            )

        # Find the DKIM entry
        dkim_entry = next(r for r in result.records if "._domainkey." in r.host)
        assert dkim_entry.status == "missing"
        assert dkim_entry.host == f"default._domainkey.{FAKE_DOMAIN_NAME}"
        assert "<public-key>" in dkim_entry.expected

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_dns_guide_misconfigured_mta_sts(self, mock_session: AsyncMock) -> None:
        """MTA-STS TXT record that exists but is malformed → misconfigured."""
        mock_domain = _make_domain()
        mock_session.get = AsyncMock(return_value=mock_domain)

        call_count = 0

        async def fake_execute(stmt: Any) -> MagicMock:
            nonlocal call_count
            result = MagicMock()
            if call_count == 0:
                result.scalar_one_or_none.return_value = FAKE_HOSTNAME
            else:
                result.scalar_one_or_none.return_value = None
            call_count += 1
            return result

        mock_session.execute = AsyncMock(side_effect=fake_execute)

        resolve_map: dict[str, list[str]] = {
            FAKE_DOMAIN_NAME: [],
            f"default._domainkey.{FAKE_DOMAIN_NAME}": [],
            f"_dmarc.{FAKE_DOMAIN_NAME}": [],
            # Malformed: contains STSv1 substring but doesn't start with v=STSv1
            f"_mta-sts.{FAKE_DOMAIN_NAME}": ["id=123; STSv1"],
            f"_smtp._tls.{FAKE_DOMAIN_NAME}": [],
        }

        from admin_api.routes.domains import get_dns_guide

        with (
            patch(
                "admin_api.routes.domains._resolve_a",
                new_callable=AsyncMock,
                return_value=[FAKE_SERVER_IP],
            ),
            patch(
                "admin_api.routes.domains._resolve_mx",
                new_callable=AsyncMock,
                return_value=[],
            ),
            patch(
                "admin_api.routes.domains._resolve_txt",
                new_callable=AsyncMock,
                side_effect=lambda name: resolve_map.get(name, []),
            ),
        ):
            result = await get_dns_guide(
                domain_id=FAKE_DOMAIN_ID,
                session=mock_session,
                user=ADMIN_USER,
            )

        mta_sts = next(r for r in result.records if r.host == f"_mta-sts.{FAKE_DOMAIN_NAME}")
        assert mta_sts.status == "misconfigured"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_dns_guide_misconfigured_tls_rpt(self, mock_session: AsyncMock) -> None:
        """TLS-RPT TXT record that exists but is malformed → misconfigured."""
        mock_domain = _make_domain()
        mock_session.get = AsyncMock(return_value=mock_domain)

        call_count = 0

        async def fake_execute(stmt: Any) -> MagicMock:
            nonlocal call_count
            result = MagicMock()
            if call_count == 0:
                result.scalar_one_or_none.return_value = FAKE_HOSTNAME
            else:
                result.scalar_one_or_none.return_value = None
            call_count += 1
            return result

        mock_session.execute = AsyncMock(side_effect=fake_execute)

        resolve_map: dict[str, list[str]] = {
            FAKE_DOMAIN_NAME: [],
            f"default._domainkey.{FAKE_DOMAIN_NAME}": [],
            f"_dmarc.{FAKE_DOMAIN_NAME}": [],
            f"_mta-sts.{FAKE_DOMAIN_NAME}": [],
            # Malformed: has TLSRPTv1 substring but wrong format
            f"_smtp._tls.{FAKE_DOMAIN_NAME}": ["rua=mailto:x@x.com; TLSRPTv1"],
        }

        from admin_api.routes.domains import get_dns_guide

        with (
            patch(
                "admin_api.routes.domains._resolve_a",
                new_callable=AsyncMock,
                return_value=[FAKE_SERVER_IP],
            ),
            patch(
                "admin_api.routes.domains._resolve_mx",
                new_callable=AsyncMock,
                return_value=[],
            ),
            patch(
                "admin_api.routes.domains._resolve_txt",
                new_callable=AsyncMock,
                side_effect=lambda name: resolve_map.get(name, []),
            ),
        ):
            result = await get_dns_guide(
                domain_id=FAKE_DOMAIN_ID,
                session=mock_session,
                user=ADMIN_USER,
            )

        tls_rpt = next(r for r in result.records if r.host == f"_smtp._tls.{FAKE_DOMAIN_NAME}")
        assert tls_rpt.status == "misconfigured"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_dns_guide_nonexistent_domain_returns_404(self, mock_session: AsyncMock) -> None:
        """DNS guide for non-existent domain raises 404."""
        mock_session.get = AsyncMock(return_value=None)

        from fastapi import HTTPException

        from admin_api.routes.domains import get_dns_guide

        with pytest.raises(HTTPException) as exc_info:
            await get_dns_guide(
                domain_id=uuid.uuid4(),
                session=mock_session,
                user=ADMIN_USER,
            )

        assert exc_info.value.status_code == 404
