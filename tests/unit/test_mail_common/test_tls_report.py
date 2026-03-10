"""Unit tests for mail_common.tls_report — TLS event collection.

Tests:
- Record success event → saved to DB
- Record failure event → saved with correct fields
- Record failure with invalid result_type → ValueError
- Multiple events for same domain → all recorded
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, call

import pytest

from mail_common.tls_report import VALID_RESULT_TYPES, TlsEventCollector


# =====================================================================
# Fixtures
# =====================================================================


@pytest.fixture
def mock_session():
    """Create a mocked AsyncSession with context-manager support."""
    session = AsyncMock()
    session.add = MagicMock()
    session.commit = AsyncMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    return session


@pytest.fixture
def mock_session_factory(mock_session):
    """Create a mock session factory that returns our mock session."""
    factory = MagicMock(return_value=mock_session)
    return factory


@pytest.fixture
def collector(mock_session_factory):
    """Create a TlsEventCollector with mocked session factory."""
    return TlsEventCollector(mock_session_factory)


# =====================================================================
# record_success
# =====================================================================


class TestRecordSuccess:
    """Tests for TlsEventCollector.record_success()."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_success_saved_to_db(
        self, collector: TlsEventCollector, mock_session: AsyncMock
    ) -> None:
        """Successful TLS event is persisted via session.add + commit."""
        await collector.record_success(
            recipient_domain="example.com",
            policy_type="sts",
            sending_mta_ip="203.0.113.1",
            receiving_mx="mx.example.com",
            receiving_ip="198.51.100.1",
        )

        mock_session.add.assert_called_once()
        entry = mock_session.add.call_args[0][0]

        assert entry.recipient_domain == "example.com"
        assert entry.policy_type == "sts"
        assert entry.sending_mta_ip == "203.0.113.1"
        assert entry.receiving_mx == "mx.example.com"
        assert entry.receiving_ip == "198.51.100.1"
        assert entry.is_success is True
        assert entry.result_type == ""
        assert entry.failure_reason is None
        mock_session.commit.assert_awaited_once()

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_success_defaults(
        self, collector: TlsEventCollector, mock_session: AsyncMock
    ) -> None:
        """Optional fields default correctly on success."""
        await collector.record_success(
            recipient_domain="test.org",
            policy_type="no-policy-found",
            sending_mta_ip="10.0.0.1",
            receiving_mx="mail.test.org",
        )

        entry = mock_session.add.call_args[0][0]
        assert entry.policy_string == []
        assert entry.policy_domain == "test.org"  # defaults to recipient
        assert entry.mx_host == "mail.test.org"  # defaults to receiving_mx
        assert entry.receiving_ip is None

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_success_with_policy_string(
        self, collector: TlsEventCollector, mock_session: AsyncMock
    ) -> None:
        """Policy string is stored when provided."""
        policy = ["version: STSv1", "mode: enforce", "mx: *.example.com"]
        await collector.record_success(
            recipient_domain="example.com",
            policy_type="sts",
            sending_mta_ip="10.0.0.1",
            receiving_mx="mx.example.com",
            policy_string=policy,
            policy_domain="example.com",
            mx_host="*.example.com",
        )

        entry = mock_session.add.call_args[0][0]
        assert entry.policy_string == policy
        assert entry.policy_domain == "example.com"
        assert entry.mx_host == "*.example.com"


# =====================================================================
# record_failure
# =====================================================================


class TestRecordFailure:
    """Tests for TlsEventCollector.record_failure()."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_failure_saved_with_correct_fields(
        self, collector: TlsEventCollector, mock_session: AsyncMock
    ) -> None:
        """Failure event is persisted with all fields set correctly."""
        await collector.record_failure(
            recipient_domain="example.com",
            policy_type="sts",
            result_type="certificate-expired",
            sending_mta_ip="203.0.113.1",
            receiving_mx="mx.example.com",
            receiving_ip="198.51.100.1",
            failure_reason="Certificate expired on 2026-01-01",
        )

        mock_session.add.assert_called_once()
        entry = mock_session.add.call_args[0][0]

        assert entry.recipient_domain == "example.com"
        assert entry.policy_type == "sts"
        assert entry.result_type == "certificate-expired"
        assert entry.sending_mta_ip == "203.0.113.1"
        assert entry.receiving_mx == "mx.example.com"
        assert entry.receiving_ip == "198.51.100.1"
        assert entry.failure_reason == "Certificate expired on 2026-01-01"
        assert entry.is_success is False
        mock_session.commit.assert_awaited_once()

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_failure_invalid_result_type_raises(
        self, collector: TlsEventCollector, mock_session: AsyncMock
    ) -> None:
        """Invalid result_type raises ValueError."""
        with pytest.raises(ValueError, match="Invalid result_type"):
            await collector.record_failure(
                recipient_domain="example.com",
                policy_type="sts",
                result_type="not-a-real-type",
                sending_mta_ip="10.0.0.1",
                receiving_mx="mx.example.com",
            )

        mock_session.add.assert_not_called()

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_all_valid_result_types_accepted(
        self, mock_session_factory, mock_session: AsyncMock
    ) -> None:
        """Every RFC 8460 result type is accepted without error."""
        collector = TlsEventCollector(mock_session_factory)

        for result_type in VALID_RESULT_TYPES:
            mock_session.add.reset_mock()
            mock_session.commit.reset_mock()

            await collector.record_failure(
                recipient_domain="example.com",
                policy_type="sts",
                result_type=result_type,
                sending_mta_ip="10.0.0.1",
                receiving_mx="mx.example.com",
            )

            mock_session.add.assert_called_once()
            entry = mock_session.add.call_args[0][0]
            assert entry.result_type == result_type

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_failure_defaults(
        self, collector: TlsEventCollector, mock_session: AsyncMock
    ) -> None:
        """Optional fields default correctly on failure."""
        await collector.record_failure(
            recipient_domain="test.org",
            policy_type="no-policy-found",
            result_type="starttls-not-supported",
            sending_mta_ip="10.0.0.1",
            receiving_mx="mail.test.org",
        )

        entry = mock_session.add.call_args[0][0]
        assert entry.receiving_ip is None
        assert entry.failure_reason is None
        assert entry.policy_string == []
        assert entry.policy_domain == "test.org"
        assert entry.mx_host == "mail.test.org"


# =====================================================================
# Multiple events
# =====================================================================


class TestMultipleEvents:
    """Tests for recording multiple events."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_multiple_events_same_domain(
        self, collector: TlsEventCollector, mock_session: AsyncMock
    ) -> None:
        """Multiple events for the same domain are all recorded."""
        await collector.record_success(
            recipient_domain="example.com",
            policy_type="sts",
            sending_mta_ip="10.0.0.1",
            receiving_mx="mx1.example.com",
        )
        await collector.record_success(
            recipient_domain="example.com",
            policy_type="sts",
            sending_mta_ip="10.0.0.1",
            receiving_mx="mx2.example.com",
        )
        await collector.record_failure(
            recipient_domain="example.com",
            policy_type="sts",
            result_type="certificate-expired",
            sending_mta_ip="10.0.0.1",
            receiving_mx="mx3.example.com",
        )

        assert mock_session.add.call_count == 3
        assert mock_session.commit.await_count == 3

        # Verify each entry was for the same domain
        for c in mock_session.add.call_args_list:
            entry = c[0][0]
            assert entry.recipient_domain == "example.com"
