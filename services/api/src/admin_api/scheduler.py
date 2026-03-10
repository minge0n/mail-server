"""Background certificate renewal scheduler.

Periodically checks for ACME-issued certificates approaching expiry and
renews them automatically via the ACME v2 protocol.
"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from aiokafka import AIOKafkaProducer
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mail_common.acme import AcmeAccount, AcmeClient, LETSENCRYPT_PRODUCTION
from mail_common.kafka import publish
from mail_common.models.certificate import AcmeChallengeRecord, Certificate

logger = logging.getLogger(__name__)

# Renewal window: renew certificates expiring within this many days
RENEWAL_WINDOW_DAYS = 30

# Check interval: how often to run the renewal check (in seconds)
CHECK_INTERVAL_SECONDS = 12 * 60 * 60  # 12 hours


class CertificateRenewalScheduler:
    """Background task that auto-renews expiring ACME certificates.

    Runs every 12 hours, finds certificates with auto_renew=True that
    expire within 30 days, and renews them via the ACME protocol.
    On successful renewal, updates the DB, writes new cert files, and
    publishes a Kafka config.changes event for TLS hot-reload.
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
        """Start the background renewal checker (runs every 12 hours)."""
        if self._running:
            logger.warning("Renewal scheduler already running")
            return

        self._running = True
        self._task = asyncio.create_task(self._loop(), name="cert-renewal")
        logger.info("Certificate renewal scheduler started")

    async def stop(self) -> None:
        """Stop the background renewal checker."""
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        logger.info("Certificate renewal scheduler stopped")

    async def _loop(self) -> None:
        """Main scheduler loop: check-and-renew, then sleep."""
        while self._running:
            try:
                await self.check_and_renew()
            except Exception:
                logger.exception("Error during certificate renewal check")

            try:
                await asyncio.sleep(CHECK_INTERVAL_SECONDS)
            except asyncio.CancelledError:
                break

    async def check_and_renew(self) -> None:
        """Find certs with auto_renew=True expiring within 30 days and renew them."""
        cutoff = datetime.now(timezone.utc) + timedelta(days=RENEWAL_WINDOW_DAYS)

        async with self._session_factory() as session:
            result = await session.execute(
                select(Certificate).where(
                    and_(
                        Certificate.is_active.is_(True),
                        Certificate.auto_renew.is_(True),
                        Certificate.issuer == "letsencrypt",
                        Certificate.not_after <= cutoff,
                    )
                )
            )
            certs = list(result.scalars().all())

        if not certs:
            logger.debug("No certificates need renewal")
            return

        logger.info("Found %d certificate(s) due for renewal", len(certs))

        for cert in certs:
            try:
                await self._renew_one(cert)
            except Exception:
                logger.exception(
                    "Failed to renew certificate %s (domain=%s)",
                    cert.id,
                    cert.domain,
                )

    async def _renew_one(self, cert: Certificate) -> None:
        """Renew a single certificate via ACME.

        Args:
            cert: The Certificate row to renew.
        """
        if not cert.acme_account_key:
            logger.warning(
                "Certificate %s has no ACME account key, skipping",
                cert.id,
            )
            return

        acme = AcmeClient(directory_url=LETSENCRYPT_PRODUCTION)
        try:
            account = AcmeAccount(key_pem=cert.acme_account_key, kid="")
            domains = [cert.domain]

            # Create new order
            order = await acme.create_order(account, domains)

            async with self._session_factory() as session:
                # Handle challenges
                for authz_url in order.authorizations:
                    challenge = await acme.get_http01_challenge(account, authz_url)
                    record = AcmeChallengeRecord(
                        certificate_id=cert.id,
                        token=challenge.token,
                        key_authorization=challenge.key_authorization,
                        status="pending",
                    )
                    session.add(record)
                    await acme.respond_to_challenge(account, challenge)

                await session.commit()

            # Wait for order to become ready
            for _ in range(15):
                updated = await acme.check_order_status(account, order.url)
                if updated.status in ("ready", "valid"):
                    order = updated
                    break
                await asyncio.sleep(2)

            # Finalize and download certificate
            result = await acme.finalize_order(account, order, domains)
            parts = result.split("\n---PRIVKEY---\n")
            fullchain = parts[0]
            privkey = parts[1] if len(parts) > 1 else ""

            from cryptography import x509 as x509_mod

            cert_obj = x509_mod.load_pem_x509_certificate(fullchain.encode("utf-8"))

            # Update DB
            async with self._session_factory() as session:
                db_cert = await session.get(Certificate, cert.id)
                if db_cert is None:
                    logger.warning("Certificate %s disappeared", cert.id)
                    return

                db_cert.fullchain_pem = fullchain
                db_cert.privkey_pem = privkey
                db_cert.not_before = cert_obj.not_valid_before_utc
                db_cert.not_after = cert_obj.not_valid_after_utc
                db_cert.renewed_at = datetime.now(timezone.utc)

                await session.commit()

            # Write cert files
            from pathlib import Path

            cert_dir = Path("/certs")
            cert_dir.mkdir(parents=True, exist_ok=True)
            cert_path = cert_dir / f"{cert.domain}.pem"
            key_path = cert_dir / f"{cert.domain}.key"
            cert_path.write_text(fullchain)
            key_path.write_text(privkey)
            key_path.chmod(0o600)

            # Publish Kafka event for TLS hot-reload
            await publish(
                self._kafka_producer,
                "config.changes",
                cert.domain,
                {
                    "event": "tls.cert.renewed",
                    "domain": cert.domain,
                    "certificate_id": str(cert.id),
                },
            )

            logger.info(
                "Certificate %s renewed for domain %s (expires %s)",
                cert.id,
                cert.domain,
                cert_obj.not_valid_after_utc.isoformat(),
            )
        finally:
            await acme.close()
