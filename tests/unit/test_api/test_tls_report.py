"""Unit tests for admin_api.tls_report_sender — TLS-RPT report generation.

Tests:
- Generate report JSON → correct RFC 8460 format
- TLSRPT DNS lookup → valid record parsed
- TLSRPT DNS lookup → invalid record (no v=TLSRPTv1) → skipped
- TLSRPT DNS lookup → multiple valid records → skipped (ambiguous)
- Aggregate entries by domain and policy type
- Empty entries → no report generated
- Report scheduling lifecycle (start/stop)
- mailto report enqueuing
- _parse_rua helper
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from admin_api.tls_report_sender import (
    TlsReportScheduler,
    _parse_rua,
    build_report_email,
    build_report_json,
    lookup_tlsrpt_record,
)
from mail_common.models.tls_report import TlsReportEntry


# =====================================================================
# Fixtures
# =====================================================================


def _make_entry(
    *,
    recipient_domain: str = "example.com",
    policy_type: str = "sts",
    policy_string: list[str] | None = None,
    policy_domain: str = "example.com",
    mx_host: str = "*.example.com",
    result_type: str = "",
    sending_mta_ip: str = "203.0.113.1",
    receiving_mx: str = "mx.example.com",
    receiving_ip: str | None = "198.51.100.1",
    failure_reason: str | None = None,
    is_success: bool = True,
    created_at: datetime | None = None,
) -> TlsReportEntry:
    """Helper to create a TlsReportEntry for testing."""
    entry = TlsReportEntry(
        id=uuid.uuid4(),
        recipient_domain=recipient_domain,
        policy_type=policy_type,
        policy_string=policy_string or ["version: STSv1", "mode: enforce"],
        policy_domain=policy_domain,
        mx_host=mx_host,
        result_type=result_type,
        sending_mta_ip=sending_mta_ip,
        receiving_mx=receiving_mx,
        receiving_ip=receiving_ip,
        failure_reason=failure_reason,
        is_success=is_success,
        created_at=created_at or datetime(2026, 3, 4, 12, 0, 0, tzinfo=timezone.utc),
    )
    return entry


# =====================================================================
# _parse_rua
# =====================================================================


class TestParseRua:
    """Tests for the _parse_rua() helper."""

    @pytest.mark.unit
    def test_single_mailto(self) -> None:
        result = _parse_rua("v=TLSRPTv1; rua=mailto:reports@example.com")
        assert result == ["mailto:reports@example.com"]

    @pytest.mark.unit
    def test_multiple_uris(self) -> None:
        record = "v=TLSRPTv1; rua=mailto:a@x.com,https://rpt.x.com/submit"
        result = _parse_rua(record)
        assert result == ["mailto:a@x.com", "https://rpt.x.com/submit"]

    @pytest.mark.unit
    def test_no_rua_directive(self) -> None:
        result = _parse_rua("v=TLSRPTv1; other=value")
        assert result is None

    @pytest.mark.unit
    def test_empty_rua(self) -> None:
        result = _parse_rua("v=TLSRPTv1; rua=")
        assert result is None

    @pytest.mark.unit
    def test_rua_with_spaces(self) -> None:
        record = "v=TLSRPTv1; rua= mailto:a@x.com , mailto:b@x.com "
        result = _parse_rua(record)
        assert result == ["mailto:a@x.com", "mailto:b@x.com"]


# =====================================================================
# lookup_tlsrpt_record
# =====================================================================


class TestLookupTlsrptRecord:
    """Tests for lookup_tlsrpt_record() DNS lookup."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_valid_record_parsed(self) -> None:
        """A valid v=TLSRPTv1 record returns parsed rua URIs."""
        rdata = MagicMock()
        rdata.strings = [b"v=TLSRPTv1; rua=mailto:reports@example.com"]
        mock_answers = MagicMock()
        mock_answers.__iter__ = MagicMock(return_value=iter([rdata]))

        with patch(
            "admin_api.tls_report_sender.dns.asyncresolver.Resolver.resolve",
            new_callable=AsyncMock,
            return_value=mock_answers,
        ):
            result = await lookup_tlsrpt_record("example.com")

        assert result == ["mailto:reports@example.com"]

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_invalid_record_no_v_prefix(self) -> None:
        """Record without v=TLSRPTv1 → None."""
        rdata = MagicMock()
        rdata.strings = [b"v=spf1 include:example.com ~all"]
        mock_answers = MagicMock()
        mock_answers.__iter__ = MagicMock(return_value=iter([rdata]))

        with patch(
            "admin_api.tls_report_sender.dns.asyncresolver.Resolver.resolve",
            new_callable=AsyncMock,
            return_value=mock_answers,
        ):
            result = await lookup_tlsrpt_record("example.com")

        assert result is None

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_multiple_valid_records_ambiguous(self) -> None:
        """Multiple v=TLSRPTv1 records → None (ambiguous)."""
        rdata1 = MagicMock()
        rdata1.strings = [b"v=TLSRPTv1; rua=mailto:a@x.com"]
        rdata2 = MagicMock()
        rdata2.strings = [b"v=TLSRPTv1; rua=mailto:b@x.com"]
        mock_answers = MagicMock()
        mock_answers.__iter__ = MagicMock(return_value=iter([rdata1, rdata2]))

        with patch(
            "admin_api.tls_report_sender.dns.asyncresolver.Resolver.resolve",
            new_callable=AsyncMock,
            return_value=mock_answers,
        ):
            result = await lookup_tlsrpt_record("example.com")

        assert result is None

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_dns_failure_returns_none(self) -> None:
        """DNS exception → None."""
        import dns.exception

        with patch(
            "admin_api.tls_report_sender.dns.asyncresolver.Resolver.resolve",
            new_callable=AsyncMock,
            side_effect=dns.exception.DNSException("NXDOMAIN"),
        ):
            result = await lookup_tlsrpt_record("nonexistent.example.com")

        assert result is None

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_multi_string_txt_record(self) -> None:
        """TXT record split across multiple strings is concatenated."""
        rdata = MagicMock()
        rdata.strings = [b"v=TLSRPTv1; rua=", b"mailto:rpt@example.com"]
        mock_answers = MagicMock()
        mock_answers.__iter__ = MagicMock(return_value=iter([rdata]))

        with patch(
            "admin_api.tls_report_sender.dns.asyncresolver.Resolver.resolve",
            new_callable=AsyncMock,
            return_value=mock_answers,
        ):
            result = await lookup_tlsrpt_record("example.com")

        assert result == ["mailto:rpt@example.com"]


# =====================================================================
# build_report_json
# =====================================================================


class TestBuildReportJson:
    """Tests for build_report_json() — RFC 8460 JSON report format."""

    @pytest.mark.unit
    def test_correct_rfc8460_structure(self) -> None:
        """Report contains required RFC 8460 top-level fields."""
        start = datetime(2026, 3, 4, 0, 0, 0, tzinfo=timezone.utc)
        end = datetime(2026, 3, 4, 23, 59, 59, tzinfo=timezone.utc)

        entries = [
            _make_entry(is_success=True),
            _make_entry(
                is_success=False,
                result_type="certificate-expired",
                failure_reason="Cert expired",
            ),
        ]

        report = build_report_json(
            organization_name="Test Org",
            contact_info="admin@test.org",
            start_dt=start,
            end_dt=end,
            entries=entries,
        )

        assert report["organization-name"] == "Test Org"
        assert report["contact-info"] == "admin@test.org"
        assert "report-id" in report
        assert report["date-range"]["start-datetime"] == "2026-03-04T00:00:00Z"
        assert report["date-range"]["end-datetime"] == "2026-03-04T23:59:59Z"
        assert isinstance(report["policies"], list)
        assert len(report["policies"]) >= 1

    @pytest.mark.unit
    def test_success_and_failure_counts(self) -> None:
        """Summary counts match the input entries."""
        start = datetime(2026, 3, 4, 0, 0, 0, tzinfo=timezone.utc)
        end = datetime(2026, 3, 4, 23, 59, 59, tzinfo=timezone.utc)

        entries = [
            _make_entry(is_success=True),
            _make_entry(is_success=True),
            _make_entry(is_success=True),
            _make_entry(
                is_success=False,
                result_type="certificate-host-mismatch",
            ),
            _make_entry(
                is_success=False,
                result_type="certificate-expired",
                sending_mta_ip="10.0.0.2",
            ),
        ]

        report = build_report_json(
            organization_name="Org",
            contact_info="a@b.com",
            start_dt=start,
            end_dt=end,
            entries=entries,
        )

        policy = report["policies"][0]
        assert policy["summary"]["total-successful-session-count"] == 3
        assert policy["summary"]["total-failure-session-count"] == 2

    @pytest.mark.unit
    def test_failure_details_aggregated(self) -> None:
        """Failure details are aggregated by result type + IPs."""
        start = datetime(2026, 3, 4, 0, 0, 0, tzinfo=timezone.utc)
        end = datetime(2026, 3, 4, 23, 59, 59, tzinfo=timezone.utc)

        # Two identical failures → single detail with count=2
        entries = [
            _make_entry(
                is_success=False,
                result_type="certificate-expired",
                sending_mta_ip="10.0.0.1",
                receiving_mx="mx.example.com",
                receiving_ip="198.51.100.1",
                failure_reason="Expired cert",
            ),
            _make_entry(
                is_success=False,
                result_type="certificate-expired",
                sending_mta_ip="10.0.0.1",
                receiving_mx="mx.example.com",
                receiving_ip="198.51.100.1",
                failure_reason="Expired cert",
            ),
        ]

        report = build_report_json(
            organization_name="Org",
            contact_info="a@b.com",
            start_dt=start,
            end_dt=end,
            entries=entries,
        )

        details = report["policies"][0]["failure-details"]
        assert len(details) == 1
        assert details[0]["result-type"] == "certificate-expired"
        assert details[0]["failed-session-count"] == 2
        assert details[0]["failure-reason-code"] == "Expired cert"

    @pytest.mark.unit
    def test_multiple_policy_types_grouped(self) -> None:
        """Entries with different policy types become separate policy blocks."""
        start = datetime(2026, 3, 4, 0, 0, 0, tzinfo=timezone.utc)
        end = datetime(2026, 3, 4, 23, 59, 59, tzinfo=timezone.utc)

        entries = [
            _make_entry(policy_type="sts", is_success=True),
            _make_entry(
                policy_type="no-policy-found",
                policy_domain="other.com",
                mx_host="mail.other.com",
                is_success=True,
            ),
        ]

        report = build_report_json(
            organization_name="Org",
            contact_info="a@b.com",
            start_dt=start,
            end_dt=end,
            entries=entries,
        )

        assert len(report["policies"]) == 2
        types = {p["policy"]["policy-type"] for p in report["policies"]}
        assert types == {"sts", "no-policy-found"}

    @pytest.mark.unit
    def test_no_failure_details_when_all_success(self) -> None:
        """All-success entries produce no failure-details key."""
        start = datetime(2026, 3, 4, 0, 0, 0, tzinfo=timezone.utc)
        end = datetime(2026, 3, 4, 23, 59, 59, tzinfo=timezone.utc)

        entries = [_make_entry(is_success=True)]
        report = build_report_json(
            organization_name="Org",
            contact_info="a@b.com",
            start_dt=start,
            end_dt=end,
            entries=entries,
        )

        assert "failure-details" not in report["policies"][0]

    @pytest.mark.unit
    def test_policy_string_included(self) -> None:
        """Policy string from entries appears in the report."""
        start = datetime(2026, 3, 4, 0, 0, 0, tzinfo=timezone.utc)
        end = datetime(2026, 3, 4, 23, 59, 59, tzinfo=timezone.utc)

        ps = ["version: STSv1", "mode: enforce", "mx: *.example.com"]
        entries = [_make_entry(policy_string=ps, is_success=True)]

        report = build_report_json(
            organization_name="Org",
            contact_info="a@b.com",
            start_dt=start,
            end_dt=end,
            entries=entries,
        )

        assert report["policies"][0]["policy"]["policy-string"] == ps


# =====================================================================
# build_report_email
# =====================================================================


class TestBuildReportEmail:
    """Tests for build_report_email()."""

    @pytest.mark.unit
    def test_email_structure(self) -> None:
        """Report email has correct headers and JSON attachment."""
        report = {
            "organization-name": "Org",
            "date-range": {
                "start-datetime": "2026-03-04T00:00:00Z",
                "end-datetime": "2026-03-04T23:59:59Z",
            },
            "contact-info": "admin@org.com",
            "report-id": "test-id-123",
            "policies": [],
        }

        msg = build_report_email(
            report_json=report,
            recipient_domain="example.com",
            mailto_uri="reports@example.com",
            our_domain="org.com",
            sender_address="tlsrpt@org.com",
        )

        assert msg["From"] == "tlsrpt@org.com"
        assert msg["To"] == "reports@example.com"
        assert "Report Domain: example.com" in msg["Subject"]
        assert "Submitter: org.com" in msg["Subject"]
        assert "Report-ID: test-id-123" in msg["Subject"]
        assert msg["Auto-Submitted"] == "auto-generated"

        # Check attachment exists
        parts = list(msg.iter_attachments())
        assert len(parts) == 1
        assert parts[0].get_content_type() == "application/tlsrpt+json"


# =====================================================================
# TlsReportScheduler
# =====================================================================


class TestTlsReportScheduler:
    """Tests for TlsReportScheduler lifecycle and report generation."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_start_stop_lifecycle(self) -> None:
        """Scheduler starts and stops cleanly."""
        mock_factory = MagicMock()
        mock_kafka = AsyncMock()

        scheduler = TlsReportScheduler(mock_factory, mock_kafka)

        # Patch _loop to exit immediately
        with patch.object(scheduler, "_loop", new_callable=AsyncMock):
            await scheduler.start()
            assert scheduler._running is True
            assert scheduler._task is not None

            await scheduler.stop()
            assert scheduler._running is False
            assert scheduler._task is None

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_start_twice_warns(self) -> None:
        """Starting an already-running scheduler logs a warning."""
        mock_factory = MagicMock()
        mock_kafka = AsyncMock()
        scheduler = TlsReportScheduler(mock_factory, mock_kafka)

        with patch.object(scheduler, "_loop", new_callable=AsyncMock):
            await scheduler.start()
            # Second start should be a no-op
            await scheduler.start()
            assert scheduler._running is True

            await scheduler.stop()

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_empty_entries_no_report(self) -> None:
        """No entries → no report generated, no Kafka publish."""
        mock_session = AsyncMock()
        result_mock = MagicMock()
        scalars_mock = MagicMock()
        scalars_mock.all.return_value = []
        result_mock.scalars.return_value = scalars_mock
        mock_session.execute.return_value = result_mock
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        mock_factory = MagicMock(return_value=mock_session)
        mock_kafka = AsyncMock()

        scheduler = TlsReportScheduler(mock_factory, mock_kafka)
        await scheduler.generate_and_send_reports()

        # Should not have published anything to Kafka
        mock_kafka.send_and_wait.assert_not_called()

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_generate_report_with_mailto_delivery(self) -> None:
        """Entries with a valid TLSRPT record trigger Kafka enqueue."""
        entry = _make_entry(
            recipient_domain="target.com",
            policy_domain="target.com",
            is_success=True,
        )

        # Mock DB session: first call returns entries, second/third for config
        mock_session = AsyncMock()
        call_count = 0

        async def mock_execute(stmt):
            nonlocal call_count
            call_count += 1
            result_mock = MagicMock()

            if call_count == 1:
                # First query: entries
                scalars_mock = MagicMock()
                scalars_mock.all.return_value = [entry]
                result_mock.scalars.return_value = scalars_mock
            else:
                # Config queries return defaults
                result_mock.scalar_one_or_none.return_value = None

            return result_mock

        mock_session.execute = AsyncMock(side_effect=mock_execute)
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        mock_factory = MagicMock(return_value=mock_session)
        mock_kafka = AsyncMock()

        scheduler = TlsReportScheduler(mock_factory, mock_kafka)

        with (
            patch(
                "admin_api.tls_report_sender.lookup_tlsrpt_record",
                new_callable=AsyncMock,
                return_value=["mailto:reports@target.com"],
            ),
            patch(
                "admin_api.tls_report_sender.publish",
                new_callable=AsyncMock,
            ) as mock_publish,
        ):
            await scheduler.generate_and_send_reports()

            # Report should have been enqueued
            mock_publish.assert_awaited_once()
            call_args = mock_publish.call_args
            assert call_args[0][1] == "mail.outbound"  # topic
            data = call_args[0][3]  # data dict
            assert data["type"] == "tls-report"
            assert data["recipient"] == "reports@target.com"
            assert data["require_dkim"] is True
            assert data["dkim_no_l_tag"] is True

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_no_tlsrpt_record_skips_domain(self) -> None:
        """Domain without TLSRPT DNS record is skipped."""
        entry = _make_entry(recipient_domain="no-record.com")

        mock_session = AsyncMock()
        call_count = 0

        async def mock_execute(stmt):
            nonlocal call_count
            call_count += 1
            result_mock = MagicMock()
            if call_count == 1:
                scalars_mock = MagicMock()
                scalars_mock.all.return_value = [entry]
                result_mock.scalars.return_value = scalars_mock
            else:
                result_mock.scalar_one_or_none.return_value = None
            return result_mock

        mock_session.execute = AsyncMock(side_effect=mock_execute)
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        mock_factory = MagicMock(return_value=mock_session)
        mock_kafka = AsyncMock()

        scheduler = TlsReportScheduler(mock_factory, mock_kafka)

        with (
            patch(
                "admin_api.tls_report_sender.lookup_tlsrpt_record",
                new_callable=AsyncMock,
                return_value=None,
            ),
            patch(
                "admin_api.tls_report_sender.publish",
                new_callable=AsyncMock,
            ) as mock_publish,
        ):
            await scheduler.generate_and_send_reports()

            # No report should have been sent
            mock_publish.assert_not_awaited()
