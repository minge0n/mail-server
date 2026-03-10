"""Unit tests for smtp_outbound.direct — pure functions and data classes.

Tests:
- _extract_code(): "250 OK" -> 250, "550 Not found" -> 550, short/empty strings
- _MxRecord ordering by priority
- MTA-STS integration: enforce/testing/none mode behavior
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mail_common.mta_sts import MtaStsPolicy
from smtp_outbound.direct import DirectDelivery, _extract_code, _MxRecord, _TlsResult

# =====================================================================
# _extract_code
# =====================================================================


class TestExtractCode:
    """Tests for _extract_code()."""

    @pytest.mark.unit
    def test_250_ok(self) -> None:
        assert _extract_code("250 OK") == 250

    @pytest.mark.unit
    def test_550_not_found(self) -> None:
        assert _extract_code("550 Not found") == 550

    @pytest.mark.unit
    def test_354_start_data(self) -> None:
        assert _extract_code("354 Start mail input") == 354

    @pytest.mark.unit
    def test_220_banner(self) -> None:
        assert _extract_code("220 mail.example.com ESMTP") == 220

    @pytest.mark.unit
    def test_421_service_not_available(self) -> None:
        assert _extract_code("421 Service not available") == 421

    @pytest.mark.unit
    def test_multiline_response(self) -> None:
        """Extract code from the first line of a multi-line response."""
        assert _extract_code("250-mail.example.com\r\n250 OK") == 250

    @pytest.mark.unit
    def test_short_string_exactly_3_digits(self) -> None:
        assert _extract_code("250") == 250

    @pytest.mark.unit
    def test_short_string_2_chars(self) -> None:
        """String shorter than 3 characters → 0."""
        assert _extract_code("25") == 0

    @pytest.mark.unit
    def test_short_string_1_char(self) -> None:
        assert _extract_code("2") == 0

    @pytest.mark.unit
    def test_empty_string(self) -> None:
        assert _extract_code("") == 0

    @pytest.mark.unit
    def test_non_digit_prefix(self) -> None:
        """Non-digit characters at the start → 0."""
        assert _extract_code("OK 250") == 0

    @pytest.mark.unit
    def test_leading_whitespace(self) -> None:
        """Leading whitespace means first 3 chars aren't digits → 0."""
        assert _extract_code(" 250 OK") == 0

    @pytest.mark.unit
    def test_negative_looking_string(self) -> None:
        assert _extract_code("-550") == 0

    @pytest.mark.unit
    def test_only_digits(self) -> None:
        """Exactly 3 digits, no space after."""
        assert _extract_code("999") == 999


# =====================================================================
# _MxRecord ordering
# =====================================================================


class TestMxRecordOrdering:
    """Tests for _MxRecord dataclass ordering by priority."""

    @pytest.mark.unit
    def test_lower_priority_comes_first(self) -> None:
        mx1 = _MxRecord(priority=10, host="mx1.example.com")
        mx2 = _MxRecord(priority=20, host="mx2.example.com")
        assert mx1 < mx2

    @pytest.mark.unit
    def test_higher_priority_comes_last(self) -> None:
        mx1 = _MxRecord(priority=50, host="mx1.example.com")
        mx2 = _MxRecord(priority=10, host="mx2.example.com")
        assert mx1 > mx2

    @pytest.mark.unit
    def test_equal_priority(self) -> None:
        mx1 = _MxRecord(priority=10, host="mx1.example.com")
        mx2 = _MxRecord(priority=10, host="mx2.example.com")
        # Equal priority → both are "equal" in ordering
        assert not (mx1 < mx2)
        assert not (mx1 > mx2)
        assert mx1 <= mx2
        assert mx1 >= mx2

    @pytest.mark.unit
    def test_sorting(self) -> None:
        records = [
            _MxRecord(priority=30, host="mx3.example.com"),
            _MxRecord(priority=10, host="mx1.example.com"),
            _MxRecord(priority=20, host="mx2.example.com"),
        ]
        sorted_records = sorted(records)
        assert sorted_records[0].priority == 10
        assert sorted_records[1].priority == 20
        assert sorted_records[2].priority == 30

    @pytest.mark.unit
    def test_sorting_preserves_host(self) -> None:
        """Host is a non-comparison field (compare=False)."""
        records = [
            _MxRecord(priority=20, host="backup.example.com"),
            _MxRecord(priority=10, host="primary.example.com"),
        ]
        sorted_records = sorted(records)
        assert sorted_records[0].host == "primary.example.com"
        assert sorted_records[1].host == "backup.example.com"

    @pytest.mark.unit
    def test_priority_zero(self) -> None:
        mx = _MxRecord(priority=0, host="mx.example.com")
        mx_high = _MxRecord(priority=100, host="mx2.example.com")
        assert mx < mx_high

    @pytest.mark.unit
    def test_host_does_not_affect_comparison(self) -> None:
        """Even with different hosts, only priority matters for ordering."""
        mx_a = _MxRecord(priority=10, host="aaa.example.com")
        mx_z = _MxRecord(priority=10, host="zzz.example.com")
        # They should compare as equal since host is compare=False
        assert not (mx_a < mx_z)
        assert not (mx_a > mx_z)


# =====================================================================
# _filter_mx_by_sts
# =====================================================================


class TestFilterMxBySts:
    """Tests for DirectDelivery._filter_mx_by_sts()."""

    @pytest.mark.unit
    def test_filters_non_matching_mx(self) -> None:
        policy = MtaStsPolicy(
            domain="example.com",
            mode="enforce",
            mx_patterns=["*.example.com"],
            max_age=86400,
            policy_id="id1",
        )
        mx_records = [
            _MxRecord(priority=10, host="mx1.example.com"),
            _MxRecord(priority=20, host="mx2.other.com"),
            _MxRecord(priority=30, host="mx3.example.com"),
        ]
        filtered = DirectDelivery._filter_mx_by_sts(mx_records, policy, {})
        assert len(filtered) == 2
        assert filtered[0].host == "mx1.example.com"
        assert filtered[1].host == "mx3.example.com"

    @pytest.mark.unit
    def test_all_matching(self) -> None:
        policy = MtaStsPolicy(
            domain="example.com",
            mode="enforce",
            mx_patterns=["*.example.com"],
            max_age=86400,
            policy_id="id1",
        )
        mx_records = [
            _MxRecord(priority=10, host="mx1.example.com"),
            _MxRecord(priority=20, host="mx2.example.com"),
        ]
        filtered = DirectDelivery._filter_mx_by_sts(mx_records, policy, {})
        assert len(filtered) == 2

    @pytest.mark.unit
    def test_none_matching(self) -> None:
        policy = MtaStsPolicy(
            domain="example.com",
            mode="enforce",
            mx_patterns=["*.example.com"],
            max_age=86400,
            policy_id="id1",
        )
        mx_records = [
            _MxRecord(priority=10, host="mx1.other.com"),
            _MxRecord(priority=20, host="mx2.other.com"),
        ]
        filtered = DirectDelivery._filter_mx_by_sts(mx_records, policy, {})
        assert len(filtered) == 0


# =====================================================================
# MTA-STS integration: deliver() behavior
# =====================================================================


def _make_config() -> MagicMock:
    """Create a mock SmtpOutboundConfig for testing."""
    config = MagicMock()
    config.mail_hostname = "outbound.test.local"
    config.delivery_connect_timeout = 5
    config.delivery_response_timeout = 5
    return config


class TestMtaStsEnforceMode:
    """MTA-STS enforce mode: MX filtering and TLS verification."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_enforce_filters_mx_by_policy(self) -> None:
        """In enforce mode, only MXes matching the policy are tried."""
        config = _make_config()
        delivery = DirectDelivery(config, redis=None)

        sts_policy = MtaStsPolicy(
            domain="example.com",
            mode="enforce",
            mx_patterns=["*.example.com"],
            max_age=86400,
            policy_id="enforce1",
        )

        # Two MXes: one matches policy, one doesn't
        mx_records = [
            _MxRecord(priority=10, host="mx1.example.com"),
            _MxRecord(priority=20, host="mx2.other.com"),
        ]

        with (
            patch.object(
                delivery,
                "_resolve_mx",
                new_callable=AsyncMock,
                return_value=mx_records,
            ),
            patch.object(
                delivery,
                "_lookup_mta_sts",
                new_callable=AsyncMock,
                return_value=sts_policy,
            ),
            patch.object(
                delivery,
                "_deliver_to_mx",
                new_callable=AsyncMock,
            ) as mock_deliver,
        ):
            from smtp_outbound.direct import DirectDeliveryResult

            mock_deliver.return_value = DirectDeliveryResult(
                success=True,
                response_code=250,
                response_message="250 OK",
                mx_host="mx1.example.com",
            )

            result = await delivery.deliver(
                sender="sender@test.com",
                recipient="user@example.com",
                raw_message=b"Subject: test\r\n\r\nBody",
            )

            assert result.success is True
            # _deliver_to_mx should only be called with the matching MX
            assert mock_deliver.await_count == 1
            call_kwargs = mock_deliver.call_args
            assert call_kwargs.kwargs.get("mx_host") == "mx1.example.com"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_enforce_no_matching_mx_returns_error(self) -> None:
        """In enforce mode, if no MXes match policy → error."""
        config = _make_config()
        delivery = DirectDelivery(config, redis=None)

        sts_policy = MtaStsPolicy(
            domain="example.com",
            mode="enforce",
            mx_patterns=["*.example.com"],
            max_age=86400,
            policy_id="enforce2",
        )

        # No matching MXes
        mx_records = [
            _MxRecord(priority=10, host="mx1.other.com"),
        ]

        with (
            patch.object(
                delivery,
                "_resolve_mx",
                new_callable=AsyncMock,
                return_value=mx_records,
            ),
            patch.object(
                delivery,
                "_lookup_mta_sts",
                new_callable=AsyncMock,
                return_value=sts_policy,
            ),
        ):
            result = await delivery.deliver(
                sender="sender@test.com",
                recipient="user@example.com",
                raw_message=b"Subject: test\r\n\r\nBody",
            )

            assert result.success is False
            assert "MTA-STS enforce" in (result.error or "")

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_enforce_tls_failure_skips_mx(self) -> None:
        """In enforce mode, TLS failure on one MX → try next MX."""
        config = _make_config()
        delivery = DirectDelivery(config, redis=None)

        sts_policy = MtaStsPolicy(
            domain="example.com",
            mode="enforce",
            mx_patterns=["*.example.com"],
            max_age=86400,
            policy_id="enforce3",
        )

        mx_records = [
            _MxRecord(priority=10, host="mx1.example.com"),
            _MxRecord(priority=20, host="mx2.example.com"),
        ]

        from smtp_outbound.direct import DirectDeliveryResult

        # First MX fails TLS, second succeeds
        deliver_results = [
            DirectDeliveryResult(
                success=False,
                error="MTA-STS enforce: TLS verification failed for MX mx1.example.com",
                mx_host="mx1.example.com",
            ),
            DirectDeliveryResult(
                success=True,
                response_code=250,
                response_message="250 OK",
                mx_host="mx2.example.com",
            ),
        ]

        with (
            patch.object(
                delivery,
                "_resolve_mx",
                new_callable=AsyncMock,
                return_value=mx_records,
            ),
            patch.object(
                delivery,
                "_lookup_mta_sts",
                new_callable=AsyncMock,
                return_value=sts_policy,
            ),
            patch.object(
                delivery,
                "_deliver_to_mx",
                new_callable=AsyncMock,
                side_effect=deliver_results,
            ),
        ):
            result = await delivery.deliver(
                sender="sender@test.com",
                recipient="user@example.com",
                raw_message=b"Subject: test\r\n\r\nBody",
            )

            assert result.success is True
            assert result.mx_host == "mx2.example.com"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_enforce_all_mx_fail_returns_temp_failure(self) -> None:
        """In enforce mode, all MX TLS failures → temporary failure (defer)."""
        config = _make_config()
        delivery = DirectDelivery(config, redis=None)

        sts_policy = MtaStsPolicy(
            domain="example.com",
            mode="enforce",
            mx_patterns=["*.example.com"],
            max_age=86400,
            policy_id="enforce4",
        )

        mx_records = [
            _MxRecord(priority=10, host="mx1.example.com"),
        ]

        from smtp_outbound.direct import DirectDeliveryResult

        with (
            patch.object(
                delivery,
                "_resolve_mx",
                new_callable=AsyncMock,
                return_value=mx_records,
            ),
            patch.object(
                delivery,
                "_lookup_mta_sts",
                new_callable=AsyncMock,
                return_value=sts_policy,
            ),
            patch.object(
                delivery,
                "_deliver_to_mx",
                new_callable=AsyncMock,
                return_value=DirectDeliveryResult(
                    success=False,
                    error="MTA-STS enforce: TLS verification failed",
                    mx_host="mx1.example.com",
                ),
            ),
        ):
            result = await delivery.deliver(
                sender="sender@test.com",
                recipient="user@example.com",
                raw_message=b"Subject: test\r\n\r\nBody",
            )

            assert result.success is False
            assert "MTA-STS enforce" in (result.error or "")
            # Should be temp failure (450), not permanent
            assert result.response_code == 450


class TestMtaStsTestingMode:
    """MTA-STS testing mode: attempt verified TLS, fall back on failure."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_testing_tls_failure_proceeds(self) -> None:
        """In testing mode, TLS failure → proceed with delivery (warning)."""
        config = _make_config()
        delivery = DirectDelivery(config, redis=None)

        sts_policy = MtaStsPolicy(
            domain="example.com",
            mode="testing",
            mx_patterns=["*.example.com"],
            max_age=86400,
            policy_id="testing1",
        )

        mx_records = [
            _MxRecord(priority=10, host="mx1.example.com"),
        ]

        from smtp_outbound.direct import DirectDeliveryResult

        # In testing mode, _deliver_to_mx falls back to opportunistic TLS
        # and delivery succeeds
        with (
            patch.object(
                delivery,
                "_resolve_mx",
                new_callable=AsyncMock,
                return_value=mx_records,
            ),
            patch.object(
                delivery,
                "_lookup_mta_sts",
                new_callable=AsyncMock,
                return_value=sts_policy,
            ),
            patch.object(
                delivery,
                "_deliver_to_mx",
                new_callable=AsyncMock,
                return_value=DirectDeliveryResult(
                    success=True,
                    response_code=250,
                    response_message="250 OK",
                    mx_host="mx1.example.com",
                ),
            ),
        ):
            result = await delivery.deliver(
                sender="sender@test.com",
                recipient="user@example.com",
                raw_message=b"Subject: test\r\n\r\nBody",
            )

            assert result.success is True


class TestMtaStsNoPolicy:
    """No MTA-STS policy: existing opportunistic behavior."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_no_policy_opportunistic_delivery(self) -> None:
        """Without MTA-STS policy, delivery proceeds normally."""
        config = _make_config()
        delivery = DirectDelivery(config, redis=None)

        mx_records = [
            _MxRecord(priority=10, host="mx1.example.com"),
        ]

        from smtp_outbound.direct import DirectDeliveryResult

        with (
            patch.object(
                delivery,
                "_resolve_mx",
                new_callable=AsyncMock,
                return_value=mx_records,
            ),
            patch.object(
                delivery,
                "_lookup_mta_sts",
                new_callable=AsyncMock,
                return_value=None,
            ),
            patch.object(
                delivery,
                "_deliver_to_mx",
                new_callable=AsyncMock,
                return_value=DirectDeliveryResult(
                    success=True,
                    response_code=250,
                    response_message="250 OK",
                    mx_host="mx1.example.com",
                ),
            ) as mock_deliver,
        ):
            result = await delivery.deliver(
                sender="sender@test.com",
                recipient="user@example.com",
                raw_message=b"Subject: test\r\n\r\nBody",
            )

            assert result.success is True
            # Verify sts_policy=None was passed to _deliver_to_mx
            call_kwargs = mock_deliver.call_args
            assert call_kwargs.kwargs.get("sts_policy") is None


class TestAttemptStarttls:
    """Tests for DirectDelivery._attempt_starttls()."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_starttls_not_advertised(self) -> None:
        """If STARTTLS not in EHLO response → FAILED."""
        config = _make_config()
        delivery = DirectDelivery(config, redis=None)

        reader = AsyncMock()
        writer = AsyncMock()

        result = await delivery._attempt_starttls(
            reader=reader,
            writer=writer,
            mx_host="mx.example.com",
            ehlo_resp="250 mx.example.com\r\n250 SIZE 10240000",
            response_timeout=5,
            verified=True,
            extra={},
        )

        assert result == _TlsResult.FAILED
