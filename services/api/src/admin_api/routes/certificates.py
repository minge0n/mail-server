"""Certificate management endpoints — upload, ACME issuance, renewal, listing.

Provides CRUD operations for TLS certificates as well as automated Let's Encrypt
certificate issuance via the ACME v2 protocol (RFC 8555).
"""

import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_dashboard_access
from mail_common.acme import AcmeClient, LETSENCRYPT_PRODUCTION
from mail_common.kafka import publish
from mail_common.models.certificate import AcmeChallengeRecord, Certificate

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/certificates", tags=["certificates"])

CERT_DIR = Path("/certs")


# ---------------------------------------------------------------------------
# Request / response schemas
# ---------------------------------------------------------------------------


class CertificateResponse(BaseModel):
    """Schema for certificate list/detail responses."""

    id: uuid.UUID
    domain: str
    issuer: str
    not_before: datetime
    not_after: datetime
    is_active: bool
    auto_renew: bool
    renewed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CertificateUploadRequest(BaseModel):
    """Schema for manual certificate upload."""

    domain: str = Field(..., min_length=1, max_length=255)
    fullchain_pem: str = Field(..., min_length=1)
    privkey_pem: str = Field(..., min_length=1)


class CertificateIssueRequest(BaseModel):
    """Schema for starting ACME certificate issuance."""

    domains: list[str] = Field(..., min_length=1)
    auto_renew: bool = True


class ChallengeResponse(BaseModel):
    """Schema returned after starting ACME issuance."""

    certificate_id: uuid.UUID
    challenges: list[dict[str, str]]


class CertificateDetailResponse(CertificateResponse):
    """Extended response that includes the fullchain PEM (no private key)."""

    fullchain_pem: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _parse_pem_cert(pem: str) -> x509.Certificate:
    """Parse the first certificate from a PEM bundle.

    Raises:
        ValueError: If the PEM cannot be parsed.
    """
    try:
        return x509.load_pem_x509_certificate(pem.encode("utf-8"))
    except Exception as exc:
        msg = f"Invalid PEM certificate: {exc}"
        raise ValueError(msg) from exc


def _validate_privkey_pem(pem: str) -> None:
    """Validate that the PEM string contains a valid private key.

    Raises:
        ValueError: If the PEM is not a valid private key.
    """
    try:
        serialization.load_pem_private_key(pem.encode("utf-8"), password=None)
    except Exception as exc:
        msg = f"Invalid PEM private key: {exc}"
        raise ValueError(msg) from exc


def _write_cert_files(domain: str, fullchain: str, privkey: str) -> None:
    """Write certificate and key to the /certs directory."""
    CERT_DIR.mkdir(parents=True, exist_ok=True)
    cert_path = CERT_DIR / f"{domain}.pem"
    key_path = CERT_DIR / f"{domain}.key"
    cert_path.write_text(fullchain)
    key_path.write_text(privkey)
    # Restrict key file permissions
    key_path.chmod(0o600)
    logger.info("Certificate files written: %s, %s", cert_path, key_path)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("", response_model=list[CertificateResponse])
async def list_certificates(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[Certificate]:
    """List all certificates (paginated)."""
    offset = (page - 1) * per_page
    result = await session.execute(
        select(Certificate)
        .where(Certificate.is_active.is_(True))
        .order_by(Certificate.domain)
        .offset(offset)
        .limit(per_page)
    )
    return list(result.scalars().all())


@router.get("/{cert_id}", response_model=CertificateDetailResponse)
async def get_certificate(
    cert_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Certificate:
    """Get certificate details by ID (includes fullchain PEM, excludes private key)."""
    cert = await session.get(Certificate, cert_id)
    if cert is None or not cert.is_active:
        raise HTTPException(status_code=404, detail="Certificate not found")
    return cert


@router.post("/upload", response_model=CertificateResponse, status_code=201)
async def upload_certificate(
    body: CertificateUploadRequest,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Certificate:
    """Upload a manually obtained TLS certificate.

    Validates the PEM format, extracts validity dates from the certificate,
    saves to DB and writes files to /certs/.
    """
    # Validate PEM
    try:
        cert_obj = _parse_pem_cert(body.fullchain_pem)
        _validate_privkey_pem(body.privkey_pem)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    not_before = cert_obj.not_valid_before_utc
    not_after = cert_obj.not_valid_after_utc

    certificate = Certificate(
        domain=body.domain.strip().lower(),
        fullchain_pem=body.fullchain_pem,
        privkey_pem=body.privkey_pem,
        issuer="manual",
        not_before=not_before,
        not_after=not_after,
        is_active=True,
        auto_renew=False,
    )
    session.add(certificate)
    await session.flush()
    await session.refresh(certificate)

    # Write to filesystem
    _write_cert_files(certificate.domain, body.fullchain_pem, body.privkey_pem)

    logger.info(
        "Manual certificate uploaded for %s (id=%s)",
        certificate.domain,
        certificate.id,
    )
    return certificate


@router.post("/issue", response_model=ChallengeResponse, status_code=201)
async def issue_certificate(
    body: CertificateIssueRequest,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    """Start Let's Encrypt certificate issuance via ACME HTTP-01 challenge.

    Creates an ACME account, order, and HTTP-01 challenges.  Returns the
    challenge tokens so the caller can verify domain control.
    """
    primary_domain = body.domains[0].strip().lower()

    acme = AcmeClient(directory_url=LETSENCRYPT_PRODUCTION)
    try:
        # Create or reuse ACME account
        account = await acme.create_account(f"admin@{primary_domain}")

        # Create order
        order = await acme.create_order(account, body.domains)

        # Create a placeholder certificate row to hold the ACME state
        certificate = Certificate(
            domain=primary_domain,
            fullchain_pem="",  # Populated after finalization
            privkey_pem="",
            issuer="letsencrypt",
            not_before=datetime.now(timezone.utc),
            not_after=datetime.now(timezone.utc),
            is_active=False,  # Not yet valid
            auto_renew=body.auto_renew,
            acme_account_key=account.key_pem,
        )
        session.add(certificate)
        await session.flush()
        await session.refresh(certificate)

        # Store order URL in renewed_at field temporarily (repurposed)
        # We use a dedicated approach: store order URL in a way retrievable
        # For simplicity, we'll look up challenges by certificate_id later

        # Get challenges for each authorization
        challenges_out: list[dict[str, str]] = []
        for authz_url in order.authorizations:
            challenge = await acme.get_http01_challenge(account, authz_url)

            # Store challenge in DB
            record = AcmeChallengeRecord(
                certificate_id=certificate.id,
                token=challenge.token,
                key_authorization=challenge.key_authorization,
                status="pending",
            )
            session.add(record)

            # Notify ACME server that challenge is ready
            await acme.respond_to_challenge(account, challenge)

            challenges_out.append(
                {
                    "token": challenge.token,
                    "key_authorization": challenge.key_authorization,
                    "url": challenge.url,
                }
            )

        await session.flush()

        logger.info(
            "ACME issuance started for %s (cert_id=%s, challenges=%d)",
            primary_domain,
            certificate.id,
            len(challenges_out),
        )

        return {
            "certificate_id": certificate.id,
            "challenges": challenges_out,
        }
    finally:
        await acme.close()


@router.post(
    "/{cert_id}/verify-challenge",
    response_model=CertificateResponse,
)
async def verify_challenge(
    cert_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Certificate:
    """Check if ACME challenges passed and finalize the certificate.

    Polls the ACME server for order status.  If valid, downloads the
    certificate chain and saves it to the DB and filesystem.
    """
    certificate = await session.get(Certificate, cert_id)
    if certificate is None:
        raise HTTPException(status_code=404, detail="Certificate not found")

    if certificate.issuer != "letsencrypt":
        raise HTTPException(status_code=400, detail="Only ACME certificates can be verified")

    if not certificate.acme_account_key:
        raise HTTPException(
            status_code=400,
            detail="No ACME account key found for this certificate",
        )

    from mail_common.acme import AcmeAccount, AcmeClient

    acme = AcmeClient(directory_url=LETSENCRYPT_PRODUCTION)
    try:
        account = AcmeAccount(key_pem=certificate.acme_account_key, kid="")

        # Re-discover the account to get the kid
        # We create a new order for the same domains to find existing order
        domains = [certificate.domain]
        order = await acme.create_order(account, domains)

        if order.status == "valid" and order.certificate_url:
            # Download cert
            result = await acme.finalize_order(account, order, domains)
            parts = result.split("\n---PRIVKEY---\n")
            fullchain = parts[0]
            privkey = parts[1] if len(parts) > 1 else ""

            cert_obj = _parse_pem_cert(fullchain)

            certificate.fullchain_pem = fullchain
            certificate.privkey_pem = privkey
            certificate.not_before = cert_obj.not_valid_before_utc
            certificate.not_after = cert_obj.not_valid_after_utc
            certificate.is_active = True
            certificate.renewed_at = datetime.now(timezone.utc)

            # Update challenge records
            result_q = await session.execute(
                select(AcmeChallengeRecord).where(AcmeChallengeRecord.certificate_id == cert_id)
            )
            for rec in result_q.scalars().all():
                rec.status = "valid"

            await session.flush()

            _write_cert_files(certificate.domain, fullchain, privkey)

            # Publish config change for TLS hot-reload
            kafka_producer = session.info.get("kafka_producer")
            if kafka_producer:
                await publish(
                    kafka_producer,
                    "config.changes",
                    certificate.domain,
                    {
                        "event": "tls.cert.renewed",
                        "domain": certificate.domain,
                        "certificate_id": str(certificate.id),
                    },
                )

        elif order.status == "ready":
            # Finalize the order
            result = await acme.finalize_order(account, order, domains)
            parts = result.split("\n---PRIVKEY---\n")
            fullchain = parts[0]
            privkey = parts[1] if len(parts) > 1 else ""

            cert_obj = _parse_pem_cert(fullchain)

            certificate.fullchain_pem = fullchain
            certificate.privkey_pem = privkey
            certificate.not_before = cert_obj.not_valid_before_utc
            certificate.not_after = cert_obj.not_valid_after_utc
            certificate.is_active = True
            certificate.renewed_at = datetime.now(timezone.utc)

            await session.flush()

            _write_cert_files(certificate.domain, fullchain, privkey)
        elif order.status in ("pending", "processing"):
            raise HTTPException(
                status_code=202,
                detail=f"Order still {order.status}. Try again later.",
            )
        else:
            raise HTTPException(
                status_code=400,
                detail=f"Order in unexpected status: {order.status}",
            )

        await session.refresh(certificate)
        return certificate
    finally:
        await acme.close()


@router.post("/{cert_id}/renew", response_model=CertificateResponse)
async def renew_certificate(
    cert_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Certificate:
    """Manually trigger renewal for an ACME-issued certificate.

    Re-runs the full ACME flow to obtain a new certificate.
    """
    certificate = await session.get(Certificate, cert_id)
    if certificate is None or not certificate.is_active:
        raise HTTPException(status_code=404, detail="Certificate not found")

    if certificate.issuer != "letsencrypt":
        raise HTTPException(
            status_code=400,
            detail="Only ACME-issued certificates can be renewed",
        )

    if not certificate.acme_account_key:
        raise HTTPException(
            status_code=400,
            detail="No ACME account key — cannot renew",
        )

    from mail_common.acme import AcmeAccount

    acme = AcmeClient(directory_url=LETSENCRYPT_PRODUCTION)
    try:
        account = AcmeAccount(key_pem=certificate.acme_account_key, kid="")
        domains = [certificate.domain]

        order = await acme.create_order(account, domains)

        # Handle challenges
        for authz_url in order.authorizations:
            challenge = await acme.get_http01_challenge(account, authz_url)

            record = AcmeChallengeRecord(
                certificate_id=certificate.id,
                token=challenge.token,
                key_authorization=challenge.key_authorization,
                status="pending",
            )
            session.add(record)
            await acme.respond_to_challenge(account, challenge)

        await session.flush()

        # Wait for order to become ready, then finalize
        import asyncio

        for _ in range(15):
            updated_order = await acme.check_order_status(account, order.url)
            if updated_order.status in ("ready", "valid"):
                order = updated_order
                break
            await asyncio.sleep(2)

        result = await acme.finalize_order(account, order, domains)
        parts = result.split("\n---PRIVKEY---\n")
        fullchain = parts[0]
        privkey = parts[1] if len(parts) > 1 else ""

        cert_obj = _parse_pem_cert(fullchain)

        certificate.fullchain_pem = fullchain
        certificate.privkey_pem = privkey
        certificate.not_before = cert_obj.not_valid_before_utc
        certificate.not_after = cert_obj.not_valid_after_utc
        certificate.renewed_at = datetime.now(timezone.utc)

        await session.flush()
        await session.refresh(certificate)

        _write_cert_files(certificate.domain, fullchain, privkey)

        logger.info("Certificate renewed for %s (id=%s)", certificate.domain, cert_id)
        return certificate
    finally:
        await acme.close()


@router.delete("/{cert_id}", status_code=204)
async def delete_certificate(
    cert_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    """Soft-delete a certificate (set is_active=False)."""
    certificate = await session.get(Certificate, cert_id)
    if certificate is None:
        raise HTTPException(status_code=404, detail="Certificate not found")

    certificate.is_active = False
    await session.flush()

    logger.info("Certificate deactivated: %s (id=%s)", certificate.domain, cert_id)
