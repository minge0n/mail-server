"""TLS event collection for TLSRPT (RFC 8460) reporting.

Provides :class:`TlsEventCollector` which records TLS connection
successes and failures to the ``tls_report_entries`` table.  These
entries are later aggregated by the daily report scheduler to produce
RFC 8460 JSON reports.

Typical usage from ``smtp-outbound``::

    collector = TlsEventCollector(session_factory)
    await collector.record_success(
        recipient_domain="example.com",
        policy_type="sts",
        sending_mta_ip="203.0.113.1",
        receiving_mx="mx.example.com",
    )
"""

import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mail_common.models.tls_report import TlsReportEntry

logger = logging.getLogger(__name__)

# Valid RFC 8460 §4.3 result types for failures.
VALID_RESULT_TYPES = frozenset(
    {
        "starttls-not-supported",
        "certificate-host-mismatch",
        "certificate-expired",
        "certificate-not-trusted",
        "validation-failure",
        "sts-policy-fetch-error",
        "sts-policy-invalid",
        "sts-webpki-invalid",
    }
)


class TlsEventCollector:
    """Collects TLS-related events for TLSRPT reporting.

    Args:
        session_factory: SQLAlchemy async session factory.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self._session_factory = session_factory

    async def record_success(
        self,
        recipient_domain: str,
        policy_type: str,
        sending_mta_ip: str,
        receiving_mx: str,
        receiving_ip: str | None = None,
        policy_string: list[str] | None = None,
        policy_domain: str | None = None,
        mx_host: str | None = None,
    ) -> None:
        """Record a successful TLS connection.

        Args:
            recipient_domain: Domain of the mail recipient.
            policy_type: Policy type ("sts" or "no-policy-found").
            sending_mta_ip: Our sending MTA's IP address.
            receiving_mx: Hostname of the receiving MX server.
            receiving_ip: IP of the receiving MX (if resolved).
            policy_string: MTA-STS policy lines (optional).
            policy_domain: Domain the policy applies to.
            mx_host: MX host pattern from the policy.
        """
        entry = TlsReportEntry(
            recipient_domain=recipient_domain,
            policy_type=policy_type,
            policy_string=policy_string or [],
            policy_domain=policy_domain or recipient_domain,
            mx_host=mx_host or receiving_mx,
            result_type="",
            sending_mta_ip=sending_mta_ip,
            receiving_mx=receiving_mx,
            receiving_ip=receiving_ip,
            failure_reason=None,
            is_success=True,
        )
        async with self._session_factory() as session:
            session.add(entry)
            await session.commit()

        logger.debug(
            "Recorded TLS success for %s via %s",
            recipient_domain,
            receiving_mx,
        )

    async def record_failure(
        self,
        recipient_domain: str,
        policy_type: str,
        result_type: str,
        sending_mta_ip: str,
        receiving_mx: str,
        receiving_ip: str | None = None,
        failure_reason: str | None = None,
        policy_string: list[str] | None = None,
        policy_domain: str | None = None,
        mx_host: str | None = None,
    ) -> None:
        """Record a TLS failure event.

        Args:
            recipient_domain: Domain of the mail recipient.
            policy_type: Policy type ("sts" or "no-policy-found").
            result_type: RFC 8460 failure result type (e.g.
                "certificate-expired", "starttls-not-supported").
            sending_mta_ip: Our sending MTA's IP address.
            receiving_mx: Hostname of the receiving MX server.
            receiving_ip: IP of the receiving MX (if resolved).
            failure_reason: Human-readable failure description.
            policy_string: MTA-STS policy lines (optional).
            policy_domain: Domain the policy applies to.
            mx_host: MX host pattern from the policy.

        Raises:
            ValueError: If *result_type* is not a valid RFC 8460 type.
        """
        if result_type not in VALID_RESULT_TYPES:
            raise ValueError(
                f"Invalid result_type {result_type!r}; must be one of {sorted(VALID_RESULT_TYPES)}"
            )

        entry = TlsReportEntry(
            recipient_domain=recipient_domain,
            policy_type=policy_type,
            policy_string=policy_string or [],
            policy_domain=policy_domain or recipient_domain,
            mx_host=mx_host or receiving_mx,
            result_type=result_type,
            sending_mta_ip=sending_mta_ip,
            receiving_mx=receiving_mx,
            receiving_ip=receiving_ip,
            failure_reason=failure_reason,
            is_success=False,
        )
        async with self._session_factory() as session:
            session.add(entry)
            await session.commit()

        logger.warning(
            "Recorded TLS failure for %s via %s: %s (%s)",
            recipient_domain,
            receiving_mx,
            result_type,
            failure_reason or "no details",
        )
