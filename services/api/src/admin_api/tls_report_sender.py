"""TLS-RPT report generation and scheduled sending (RFC 8460).

Generates daily aggregate TLSRPT JSON reports per recipient domain,
looks up ``_smtp._tls.{domain}`` DNS records for delivery instructions,
and enqueues report emails via the Kafka ``mail.outbound`` topic.

The scheduler runs once per day (UTC) with a random jitter of 0–2 hours
to spread load across reporting senders.
"""

import asyncio
import json
import logging
import random
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from itertools import groupby
from operator import attrgetter
from typing import Any

import dns.asyncresolver
import dns.exception

from aiokafka import AIOKafkaProducer
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mail_common.kafka import publish
from mail_common.models.config import ServerConfig
from mail_common.models.tls_report import TlsReportEntry

logger = logging.getLogger(__name__)

# Run every 24 hours (seconds).
_INTERVAL_SECONDS = 24 * 60 * 60

# Random jitter added before first run and each subsequent run (seconds).
_MAX_JITTER_SECONDS = 2 * 60 * 60  # 0–2 hours


# ------------------------------------------------------------------
# DNS helpers
# ------------------------------------------------------------------


async def lookup_tlsrpt_record(domain: str) -> list[str] | None:
    """Look up ``_smtp._tls.{domain}`` TXT records (RFC 8460 §3).

    Returns a list of ``rua=`` URIs on success, or ``None`` when:
    - No TXT record exists at the TLSRPT name.
    - The record does not start with ``v=TLSRPTv1``.
    - More than one valid TLSRPT record exists (ambiguous).

    Args:
        domain: Recipient domain to query.

    Returns:
        Parsed ``rua`` URIs, or ``None`` if no valid record found.
    """
    qname = f"_smtp._tls.{domain}"
    resolver = dns.asyncresolver.Resolver()
    resolver.lifetime = 10.0

    try:
        answers = await resolver.resolve(qname, "TXT")
    except (dns.exception.DNSException, Exception):
        logger.debug("No TLSRPT TXT record for %s", qname)
        return None

    # Collect records starting with v=TLSRPTv1
    valid_records: list[str] = []
    for rdata in answers:
        txt = b"".join(rdata.strings).decode("utf-8", errors="replace")
        if txt.strip().startswith("v=TLSRPTv1"):
            valid_records.append(txt.strip())

    if len(valid_records) != 1:
        if len(valid_records) > 1:
            logger.warning("Multiple TLSRPT records for %s — ambiguous, skipping", qname)
        return None

    record = valid_records[0]
    return _parse_rua(record)


def _parse_rua(record: str) -> list[str] | None:
    """Extract ``rua=`` URIs from a TLSRPT TXT record.

    The record format is ``v=TLSRPTv1; rua=mailto:a@b,https://...``.

    Args:
        record: The raw TXT record content.

    Returns:
        A list of URI strings, or ``None`` if no ``rua`` directive.
    """
    # Split on semicolons, find rua= directive
    parts = [p.strip() for p in record.split(";")]
    for part in parts:
        if part.lower().startswith("rua="):
            raw = part[4:].strip()
            if not raw:
                return None
            return [uri.strip() for uri in raw.split(",") if uri.strip()]
    return None


# ------------------------------------------------------------------
# Report generation
# ------------------------------------------------------------------


def build_report_json(
    organization_name: str,
    contact_info: str,
    start_dt: datetime,
    end_dt: datetime,
    entries: list[TlsReportEntry],
) -> dict[str, Any]:
    """Build an RFC 8460 §4.4 JSON report from aggregated entries.

    Entries are grouped by ``(policy_type, policy_domain, mx_host)``
    to form per-policy blocks.

    Args:
        organization_name: Reporting organization name.
        contact_info: Admin contact email.
        start_dt: Report window start (UTC).
        end_dt: Report window end (UTC).
        entries: All TLS report entries for a single recipient domain.

    Returns:
        A dictionary matching the RFC 8460 JSON report schema.
    """
    report_id = str(uuid.uuid4())

    def _policy_key(e: TlsReportEntry) -> tuple[str, str, str]:
        return (e.policy_type, e.policy_domain, e.mx_host)

    sorted_entries = sorted(entries, key=_policy_key)
    policies: list[dict[str, Any]] = []

    for key, group_iter in groupby(sorted_entries, key=_policy_key):
        group = list(group_iter)
        policy_type, policy_domain, mx_host = key

        successes = sum(1 for e in group if e.is_success)
        failures = sum(1 for e in group if not e.is_success)

        # Collect the policy_string from the first entry that has one
        policy_string: list[str] = []
        for e in group:
            if e.policy_string:
                policy_string = e.policy_string
                break

        # Aggregate failure details by (result_type, sending_mta_ip,
        # receiving_mx, receiving_ip)
        failure_details: list[dict[str, Any]] = []
        failure_entries = [e for e in group if not e.is_success]
        if failure_entries:

            def _failure_key(
                e: TlsReportEntry,
            ) -> tuple[str, str, str, str]:
                return (
                    e.result_type,
                    e.sending_mta_ip,
                    e.receiving_mx,
                    e.receiving_ip or "",
                )

            failure_entries.sort(key=_failure_key)
            for fkey, fgroup_iter in groupby(failure_entries, key=_failure_key):
                fgroup = list(fgroup_iter)
                result_type, sip, rmx, rip = fkey

                detail: dict[str, Any] = {
                    "result-type": result_type,
                    "sending-mta-ip": sip,
                    "receiving-mx-hostname": rmx,
                    "failed-session-count": len(fgroup),
                }
                if rip:
                    detail["receiving-ip"] = rip

                # Use first non-empty failure reason
                for fe in fgroup:
                    if fe.failure_reason:
                        detail["failure-reason-code"] = fe.failure_reason
                        break

                failure_details.append(detail)

        policy_block: dict[str, Any] = {
            "policy": {
                "policy-type": policy_type,
                "policy-string": policy_string,
                "policy-domain": policy_domain,
                "mx-host": mx_host,
            },
            "summary": {
                "total-successful-session-count": successes,
                "total-failure-session-count": failures,
            },
        }
        if failure_details:
            policy_block["failure-details"] = failure_details

        policies.append(policy_block)

    return {
        "organization-name": organization_name,
        "date-range": {
            "start-datetime": start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "end-datetime": end_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        "contact-info": contact_info,
        "report-id": report_id,
        "policies": policies,
    }


def build_report_email(
    report_json: dict[str, Any],
    recipient_domain: str,
    mailto_uri: str,
    our_domain: str,
    sender_address: str,
) -> EmailMessage:
    """Build an RFC 8460 report email with JSON attachment.

    Args:
        report_json: The report payload.
        recipient_domain: Domain reported on.
        mailto_uri: Target ``mailto:`` address (without the scheme).
        our_domain: Our sending domain (for Subject line).
        sender_address: Envelope sender address.

    Returns:
        An :class:`~email.message.EmailMessage` ready for enqueuing.
    """
    report_id = report_json["report-id"]

    msg = EmailMessage()
    msg["From"] = sender_address
    msg["To"] = mailto_uri
    msg["Subject"] = (
        f"Report Domain: {recipient_domain} Submitter: {our_domain} Report-ID: {report_id}"
    )
    msg["Auto-Submitted"] = "auto-generated"
    msg["MIME-Version"] = "1.0"

    # Set text body
    msg.set_content(
        f"This is a TLS-RPT report for domain {recipient_domain}.\nSee attached JSON for details.\n"
    )

    # Attach JSON report
    json_bytes = json.dumps(report_json, indent=2).encode("utf-8")
    filename = (
        f"{our_domain}!{recipient_domain}!"
        f"{report_json['date-range']['start-datetime'][:10]}!"
        f"{report_json['date-range']['end-datetime'][:10]}.json"
    )
    msg.add_attachment(
        json_bytes,
        maintype="application",
        subtype="tlsrpt+json",
        filename=filename,
    )

    return msg


# ------------------------------------------------------------------
# Config helpers
# ------------------------------------------------------------------


async def _get_config_value(
    session: AsyncSession,
    namespace: str,
    key: str,
    default: str = "",
) -> str:
    """Read a value from the ``server_config`` table.

    Args:
        session: Active DB session.
        namespace: Config namespace (e.g. "general").
        key: Config key (e.g. "organization_name").
        default: Fallback if not found.

    Returns:
        The config value as a string, or *default*.
    """
    result = await session.execute(
        select(ServerConfig.value).where(
            and_(
                ServerConfig.namespace == namespace,
                ServerConfig.key == key,
            )
        )
    )
    row = result.scalar_one_or_none()
    if row is None:
        return default
    return str(row) if row else default


# ------------------------------------------------------------------
# Scheduler
# ------------------------------------------------------------------


class TlsReportScheduler:
    """Background scheduler that generates and sends TLSRPT reports daily.

    Mirrors the pattern of :class:`admin_api.scheduler.CertificateRenewalScheduler`.

    Args:
        session_factory: SQLAlchemy async session factory.
        kafka_producer: Active Kafka producer for ``mail.outbound``.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        kafka_producer: AIOKafkaProducer,
    ) -> None:
        self._session_factory = session_factory
        self._kafka_producer = kafka_producer
        self._task: asyncio.Task[None] | None = None
        self._running = False

    async def start(self) -> None:
        """Start the daily report generation loop with initial jitter."""
        if self._running:
            logger.warning("TLS report scheduler already running")
            return

        self._running = True
        self._task = asyncio.create_task(self._loop(), name="tls-report-sender")
        logger.info("TLS report scheduler started")

    async def stop(self) -> None:
        """Stop the background scheduler."""
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        logger.info("TLS report scheduler stopped")

    async def _loop(self) -> None:
        """Main scheduler loop: jitter → generate → sleep → repeat."""
        # Initial jitter to avoid all instances reporting simultaneously
        jitter = random.uniform(0, _MAX_JITTER_SECONDS)
        logger.debug("TLS report initial jitter: %.0f seconds", jitter)
        try:
            await asyncio.sleep(jitter)
        except asyncio.CancelledError:
            return

        while self._running:
            try:
                await self.generate_and_send_reports()
            except Exception:
                logger.exception("Error during TLS report generation")

            try:
                # Sleep until next run, with small jitter
                sleep_time = _INTERVAL_SECONDS + random.uniform(0, _MAX_JITTER_SECONDS)
                await asyncio.sleep(sleep_time)
            except asyncio.CancelledError:
                break

    async def generate_and_send_reports(self) -> None:
        """Generate TLSRPT reports for the previous UTC day.

        Steps:
        1. Query entries from 00:00:00 to 23:59:59 UTC of yesterday.
        2. Group by recipient domain.
        3. For each domain, look up ``_smtp._tls.{domain}`` for ``rua=``.
        4. Build RFC 8460 JSON report.
        5. For ``mailto:`` URIs, enqueue report email via Kafka.
        """
        now = datetime.now(timezone.utc)
        yesterday = now - timedelta(days=1)
        start_dt = yesterday.replace(hour=0, minute=0, second=0, microsecond=0)
        end_dt = yesterday.replace(hour=23, minute=59, second=59, microsecond=0)

        # 1. Fetch entries
        async with self._session_factory() as session:
            result = await session.execute(
                select(TlsReportEntry).where(
                    and_(
                        TlsReportEntry.created_at >= start_dt,
                        TlsReportEntry.created_at <= end_dt,
                    )
                )
            )
            entries = list(result.scalars().all())

        if not entries:
            logger.debug("No TLS report entries for %s", start_dt.date())
            return

        logger.info(
            "Processing %d TLS report entries for %s",
            len(entries),
            start_dt.date(),
        )

        # 2. Load config values
        async with self._session_factory() as session:
            org_name = await _get_config_value(
                session, "general", "organization_name", "Mail Server"
            )
            contact_info = await _get_config_value(
                session, "general", "admin_email", "postmaster@localhost"
            )
            our_domain = await _get_config_value(session, "general", "hostname", "localhost")

        sender_address = f"tlsrpt@{our_domain}"

        # 3. Group by domain
        entries.sort(key=attrgetter("recipient_domain"))
        for domain, domain_entries_iter in groupby(entries, key=attrgetter("recipient_domain")):
            domain_entries = list(domain_entries_iter)
            await self._process_domain(
                domain=domain,
                entries=domain_entries,
                org_name=org_name,
                contact_info=contact_info,
                our_domain=our_domain,
                sender_address=sender_address,
                start_dt=start_dt,
                end_dt=end_dt,
            )

    async def _process_domain(
        self,
        domain: str,
        entries: list[TlsReportEntry],
        org_name: str,
        contact_info: str,
        our_domain: str,
        sender_address: str,
        start_dt: datetime,
        end_dt: datetime,
    ) -> None:
        """Process a single domain: DNS lookup, build report, send.

        Args:
            domain: Recipient domain.
            entries: All TLS entries for this domain in the report window.
            org_name: Organization name for the report.
            contact_info: Admin contact email.
            our_domain: Our domain for the Subject line.
            sender_address: Envelope sender.
            start_dt: Report window start.
            end_dt: Report window end.
        """
        # DNS lookup for TLSRPT record
        rua_uris = await lookup_tlsrpt_record(domain)
        if rua_uris is None:
            logger.debug("No valid TLSRPT record for %s, skipping report", domain)
            return

        # Build report JSON
        report = build_report_json(
            organization_name=org_name,
            contact_info=contact_info,
            start_dt=start_dt,
            end_dt=end_dt,
            entries=entries,
        )

        # Send to each rua URI
        for uri in rua_uris:
            if uri.startswith("mailto:"):
                mailto_addr = uri[7:]  # strip "mailto:"
                await self._send_mailto_report(
                    report=report,
                    recipient_domain=domain,
                    mailto_addr=mailto_addr,
                    our_domain=our_domain,
                    sender_address=sender_address,
                )
            elif uri.startswith("https:"):
                # HTTPS delivery is specified by RFC 8460 but not yet
                # implemented.  Log and skip.
                logger.info("HTTPS TLSRPT delivery not yet supported: %s", uri)
            else:
                logger.warning("Unknown TLSRPT rua URI scheme: %s", uri)

    async def _send_mailto_report(
        self,
        report: dict[str, Any],
        recipient_domain: str,
        mailto_addr: str,
        our_domain: str,
        sender_address: str,
    ) -> None:
        """Enqueue a TLSRPT email via Kafka ``mail.outbound``.

        Args:
            report: The RFC 8460 JSON report.
            recipient_domain: Domain being reported on.
            mailto_addr: Destination email address.
            our_domain: Our sending domain.
            sender_address: Envelope sender.
        """
        msg = build_report_email(
            report_json=report,
            recipient_domain=recipient_domain,
            mailto_uri=mailto_addr,
            our_domain=our_domain,
            sender_address=sender_address,
        )

        await publish(
            self._kafka_producer,
            "mail.outbound",
            recipient_domain,
            {
                "type": "tls-report",
                "sender": sender_address,
                "recipient": mailto_addr,
                "raw_message": msg.as_string(),
                "report_id": report["report-id"],
                "require_dkim": True,
                "dkim_no_l_tag": True,
            },
        )

        logger.info(
            "Enqueued TLSRPT report %s for %s → %s",
            report["report-id"],
            recipient_domain,
            mailto_addr,
        )
