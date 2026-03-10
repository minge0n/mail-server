"""DKIM key management endpoints — generate, rotate, list, and DNS record.

Provides key pair generation (RSA 2048), Fernet-encrypted private key
storage, key rotation with Kafka ``config.changes`` notification, and
DNS TXT record formatting for active keys.
"""

import base64
import logging
import os
import uuid
from datetime import UTC, datetime
from typing import Any

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_dashboard_access
from mail_common.kafka import publish
from mail_common.models import DkimKey, Domain

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/domains/{domain_id}/dkim",
    tags=["dkim"],
)

# ---------------------------------------------------------------------------
# Fernet encryption for private keys
# ---------------------------------------------------------------------------

_fernet: Fernet | None = None


def _get_fernet() -> Fernet:
    """Return a cached Fernet instance using ``DKIM_ENCRYPTION_KEY`` env var.

    If the env var is not set, a key is generated and logged as a warning
    (suitable only for development).
    """
    global _fernet  # noqa: PLW0603
    if _fernet is not None:
        return _fernet

    raw_key = os.environ.get("DKIM_ENCRYPTION_KEY")
    if raw_key:
        _fernet = Fernet(raw_key.encode() if isinstance(raw_key, str) else raw_key)
    else:
        generated = Fernet.generate_key()
        logger.warning(
            "DKIM_ENCRYPTION_KEY not set — generated ephemeral key. "
            "Set this env var in production to persist encrypted keys "
            "across restarts."
        )
        _fernet = Fernet(generated)
    return _fernet


# ---------------------------------------------------------------------------
# Response / request schemas
# ---------------------------------------------------------------------------


class DkimKeyResponse(BaseModel):
    """Public representation of a DKIM key (never exposes private_key_pem)."""

    id: uuid.UUID
    selector: str
    is_active: bool
    created_at: datetime
    rotated_at: datetime | None
    public_key_dns: str

    model_config = {"from_attributes": True}


class DkimGenerateResponse(BaseModel):
    """Response from key generation."""

    id: uuid.UUID
    selector: str
    public_key_dns: str


class DkimDnsRecordResponse(BaseModel):
    """DNS TXT record for the active DKIM key."""

    selector: str
    record_type: str
    host: str
    value: str


class DkimRotateResponse(BaseModel):
    """Response from key rotation."""

    deactivated_key_id: uuid.UUID | None
    activated_key_id: uuid.UUID


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _get_domain_or_404(
    domain_id: uuid.UUID,
    session: AsyncSession,
) -> Domain:
    """Load a domain by ID or raise 404."""
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")
    return domain


def _generate_selector() -> str:
    """Generate a DKIM selector based on the current date.

    Format: ``YYYYMMDD`` (e.g. ``20260305``).  If multiple keys are
    generated on the same day for the same domain the unique constraint
    will reject the duplicate and the caller should retry with a
    timestamp-based selector.
    """
    return datetime.now(UTC).strftime("%Y%m%d")


def _generate_keypair() -> tuple[bytes, str]:
    """Generate an RSA 2048-bit key pair.

    Returns:
        Tuple of (private_pem_bytes, public_key_dns_b64).
    """
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_key = private_key.public_key()
    public_der = public_key.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    public_b64 = base64.b64encode(public_der).decode("ascii")
    return private_pem, public_b64


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("/generate", response_model=DkimGenerateResponse, status_code=201)
async def generate_dkim_key(
    domain_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> DkimGenerateResponse:
    """Generate a new DKIM RSA 2048-bit key pair for a domain.

    The private key is encrypted with Fernet before storage.  The new key
    starts as ``is_active=False``; use the ``/rotate`` endpoint to activate.
    """
    domain = await _get_domain_or_404(domain_id, session)

    # Generate selector — fall back to timestamp if date-based collides
    selector = _generate_selector()
    existing = await session.execute(
        select(DkimKey).where(
            DkimKey.domain_id == domain.id,
            DkimKey.selector == selector,
        )
    )
    if existing.scalar_one_or_none() is not None:
        selector = f"sel{int(datetime.now(UTC).timestamp())}"

    # Generate key pair
    private_pem, public_b64 = _generate_keypair()

    # Encrypt private key
    fernet = _get_fernet()
    encrypted_pem = fernet.encrypt(private_pem).decode("utf-8")

    dkim_key = DkimKey(
        domain_id=domain.id,
        selector=selector,
        private_key_pem=encrypted_pem,
        public_key_dns=public_b64,
        is_active=False,
    )
    session.add(dkim_key)
    await session.flush()
    await session.refresh(dkim_key)

    logger.info(
        "Generated DKIM key for domain=%s selector=%s key_id=%s",
        domain.name,
        selector,
        dkim_key.id,
    )

    return DkimGenerateResponse(
        id=dkim_key.id,
        selector=selector,
        public_key_dns=public_b64,
    )


@router.post("/rotate", response_model=DkimRotateResponse)
async def rotate_dkim_key(
    domain_id: uuid.UUID,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> DkimRotateResponse:
    """Activate the newest inactive DKIM key and deactivate the current one.

    Publishes a ``config.changes`` Kafka event with type ``dkim.rotated``
    so that downstream services (e.g. smtp-outbound) can invalidate their
    DKIM key cache.
    """
    domain = await _get_domain_or_404(domain_id, session)

    # Find current active key (if any)
    result = await session.execute(
        select(DkimKey).where(
            DkimKey.domain_id == domain.id,
            DkimKey.is_active.is_(True),
        )
    )
    current_active = result.scalar_one_or_none()

    # Find newest inactive key
    result = await session.execute(
        select(DkimKey)
        .where(
            DkimKey.domain_id == domain.id,
            DkimKey.is_active.is_(False),
            DkimKey.rotated_at.is_(None),
        )
        .order_by(DkimKey.created_at.desc())
        .limit(1)
    )
    new_key = result.scalar_one_or_none()

    if new_key is None:
        raise HTTPException(
            status_code=409,
            detail="No inactive key available for rotation. Generate a new key first.",
        )

    # Deactivate old key
    deactivated_id: uuid.UUID | None = None
    if current_active is not None:
        current_active.is_active = False
        current_active.rotated_at = datetime.now(UTC)
        deactivated_id = current_active.id

    # Activate new key
    new_key.is_active = True
    await session.flush()

    logger.info(
        "Rotated DKIM key for domain=%s: deactivated=%s activated=%s",
        domain.name,
        deactivated_id,
        new_key.id,
    )

    # Publish Kafka event for cache invalidation
    try:
        kafka_producer = request.app.state.kafka_producer
        await publish(
            producer=kafka_producer,
            topic="config.changes",
            key=domain.name,
            data={
                "type": "dkim.rotated",
                "domain": domain.name,
                "domain_id": str(domain.id),
                "new_selector": new_key.selector,
                "new_key_id": str(new_key.id),
                "deactivated_key_id": (str(deactivated_id) if deactivated_id else None),
                "timestamp": datetime.now(UTC).isoformat(),
            },
        )
    except Exception as exc:
        # Kafka publish is best-effort; log but don't fail the rotation
        logger.warning("Failed to publish dkim.rotated event: %s", exc)

    return DkimRotateResponse(
        deactivated_key_id=deactivated_id,
        activated_key_id=new_key.id,
    )


@router.get("/keys", response_model=list[DkimKeyResponse])
async def list_dkim_keys(
    domain_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[DkimKey]:
    """List all DKIM keys (active and inactive) for a domain.

    Private key material is never returned.
    """
    await _get_domain_or_404(domain_id, session)

    result = await session.execute(
        select(DkimKey).where(DkimKey.domain_id == domain_id).order_by(DkimKey.created_at.desc())
    )
    return list(result.scalars().all())


@router.get("/dns-record", response_model=DkimDnsRecordResponse)
async def get_dns_record(
    domain_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> DkimDnsRecordResponse:
    """Get the DNS TXT record for the current active DKIM key.

    Returns the record in a format ready to be added to DNS.
    """
    domain = await _get_domain_or_404(domain_id, session)

    result = await session.execute(
        select(DkimKey).where(
            DkimKey.domain_id == domain.id,
            DkimKey.is_active.is_(True),
        )
    )
    active_key = result.scalar_one_or_none()

    if active_key is None:
        raise HTTPException(
            status_code=404,
            detail="No active DKIM key for this domain",
        )

    return DkimDnsRecordResponse(
        selector=active_key.selector,
        record_type="TXT",
        host=f"{active_key.selector}._domainkey.{domain.name}",
        value=f"v=DKIM1; k=rsa; p={active_key.public_key_dns}",
    )
