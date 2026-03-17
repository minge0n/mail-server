"""SAML provider management endpoints — CRUD for SAML identity provider configurations.

Allows admins to manage SAML providers used for SSO login.
SP private keys are stored encrypted; they are never returned in API responses.

Includes debug assertion tool (10C-05) for troubleshooting SAML integrations.
"""

import base64
import datetime
import logging
import uuid
import xml.etree.ElementTree as ET
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response as RawResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_dashboard_access
from mail_common.models.saml_provider import SamlProvider
from mail_common.schemas.saml import (
    SamlMetadataImport,
    SamlProviderCreate,
    SamlProviderResponse,
    SamlProviderUpdate,
    SamlSpMetadataResponse,
    SamlTestConfigResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/saml-providers", tags=["saml-providers"])

# SAML metadata XML namespace
_SAML_MD_NS = "urn:oasis:names:tc:SAML:2.0:metadata"
_DS_NS = "http://www.w3.org/2000/09/xmldsig#"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _provider_to_response(provider: SamlProvider) -> dict[str, Any]:
    """Convert a SamlProvider ORM instance to a response dict.

    Adds ``has_sp_private_key`` flag without exposing the actual key.
    Includes 10C fields: multi-cert, group mapping, encrypted assertion flags.
    """
    return {
        "id": provider.id,
        "name": provider.name,
        "slug": provider.slug,
        "idp_entity_id": provider.idp_entity_id,
        "idp_sso_url": provider.idp_sso_url,
        "idp_slo_url": provider.idp_slo_url,
        "idp_x509_cert": provider.idp_x509_cert,
        # 10C-03: Multi-cert
        "idp_x509_cert_multi": provider.idp_x509_cert_multi,
        "sp_entity_id": provider.sp_entity_id,
        "sp_acs_url": provider.sp_acs_url,
        "sp_slo_url": provider.sp_slo_url,
        "sp_x509_cert": provider.sp_x509_cert,
        "has_sp_private_key": provider.sp_private_key_encrypted is not None,
        "attr_email": provider.attr_email,
        "attr_name": provider.attr_name,
        "attr_uid": provider.attr_uid,
        # 10C-04: Group-to-role mapping
        "attr_groups": provider.attr_groups,
        "group_role_mapping": provider.group_role_mapping,
        "sync_roles_on_login": provider.sync_roles_on_login,
        "is_active": provider.is_active,
        "display_order": provider.display_order,
        "want_assertions_signed": provider.want_assertions_signed,
        "authn_requests_signed": provider.authn_requests_signed,
        # 10C-02: Encrypted assertions
        "want_assertions_encrypted": provider.want_assertions_encrypted,
        "want_name_id_encrypted": provider.want_name_id_encrypted,
        "created_at": provider.created_at,
        "updated_at": provider.updated_at,
    }


def _parse_idp_metadata(xml_str: str) -> dict[str, Any]:
    """Parse IdP metadata XML and extract key fields.

    Raises ValueError if the XML is invalid or missing required elements.
    """
    try:
        root = ET.fromstring(xml_str)  # noqa: S314
    except ET.ParseError as exc:
        raise ValueError(f"Invalid XML: {exc}") from exc

    # Find EntityDescriptor
    entity_descriptor = root
    if root.tag != f"{{{_SAML_MD_NS}}}EntityDescriptor":
        # Maybe it's wrapped
        entity_descriptor = root.find(f"{{{_SAML_MD_NS}}}EntityDescriptor")
        if entity_descriptor is None:
            raise ValueError("No EntityDescriptor found in metadata XML")

    entity_id = entity_descriptor.get("entityID")
    if not entity_id:
        raise ValueError("entityID attribute missing from EntityDescriptor")

    # Find IDPSSODescriptor
    idp_desc = entity_descriptor.find(f"{{{_SAML_MD_NS}}}IDPSSODescriptor")
    if idp_desc is None:
        raise ValueError("No IDPSSODescriptor found in metadata XML")

    # SSO URL
    sso_url = None
    for sso_svc in idp_desc.findall(f"{{{_SAML_MD_NS}}}SingleSignOnService"):
        binding = sso_svc.get("Binding", "")
        if "HTTP-Redirect" in binding or "HTTP-POST" in binding:
            sso_url = sso_svc.get("Location")
            break
    if not sso_url:
        raise ValueError("No SingleSignOnService URL found in metadata")

    # SLO URL (optional)
    slo_url = None
    for slo_svc in idp_desc.findall(f"{{{_SAML_MD_NS}}}SingleLogoutService"):
        binding = slo_svc.get("Binding", "")
        if "HTTP-Redirect" in binding or "HTTP-POST" in binding:
            slo_url = slo_svc.get("Location")
            break

    # X509 certificate
    x509_cert = None
    key_desc = idp_desc.find(f"{{{_SAML_MD_NS}}}KeyDescriptor")
    if key_desc is not None:
        key_info = key_desc.find(f"{{{_DS_NS}}}KeyInfo")
        if key_info is not None:
            x509_data = key_info.find(f"{{{_DS_NS}}}X509Data")
            if x509_data is not None:
                cert_elem = x509_data.find(f"{{{_DS_NS}}}X509Certificate")
                if cert_elem is not None and cert_elem.text:
                    x509_cert = cert_elem.text.strip()
    if not x509_cert:
        raise ValueError("No X509Certificate found in IdP metadata")

    return {
        "idp_entity_id": entity_id,
        "idp_sso_url": sso_url,
        "idp_slo_url": slo_url,
        "idp_x509_cert": x509_cert,
    }


def _generate_sp_certificate(slug: str) -> tuple[str, str]:
    """Generate a self-signed X.509 certificate and RSA key pair for SAML SP.

    Args:
        slug: Provider slug, used in the certificate CN.

    Returns:
        Tuple of (cert_pem, private_key_pem) as strings.
    """
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, f"mail-server SAML SP ({slug})"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "mail-server"),
        ]
    )

    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.datetime.now(datetime.UTC))
        .not_valid_after(datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_encipherment=True,
                content_commitment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(key, hashes.SHA256())
    )

    cert_pem = cert.public_bytes(serialization.Encoding.PEM).decode()
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()

    return cert_pem, key_pem


def _generate_sp_metadata_xml(provider: SamlProvider) -> str:
    """Generate SP metadata XML for the given SAML provider."""
    entity_id = provider.sp_entity_id or f"urn:mail-server:saml:{provider.slug}"
    acs_url = provider.sp_acs_url or ""

    xml_parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<md:EntityDescriptor xmlns:md="{_SAML_MD_NS}" entityID="{entity_id}">',
        '  <md:SPSSODescriptor protocolSupportEnumeration="urn:oasis:names:tc:SAML:2.0:protocol"'
        f' AuthnRequestsSigned="{str(provider.authn_requests_signed).lower()}"'
        f' WantAssertionsSigned="{str(provider.want_assertions_signed).lower()}">',
    ]

    if provider.sp_x509_cert:
        xml_parts.extend(
            [
                '    <md:KeyDescriptor use="signing">',
                f'      <ds:KeyInfo xmlns:ds="{_DS_NS}">',
                "        <ds:X509Data>",
                f"          <ds:X509Certificate>{provider.sp_x509_cert}</ds:X509Certificate>",
                "        </ds:X509Data>",
                "      </ds:KeyInfo>",
                "    </md:KeyDescriptor>",
            ]
        )

    xml_parts.extend(
        [
            "    <md:NameIDFormat>urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress</md:NameIDFormat>",
            f'    <md:AssertionConsumerService Binding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"'
            f' Location="{acs_url}" index="0" isDefault="true"/>',
        ]
    )

    xml_parts.extend(
        [
            "  </md:SPSSODescriptor>",
            "</md:EntityDescriptor>",
        ]
    )

    return "\n".join(xml_parts)


# ---------------------------------------------------------------------------
# CRUD Routes (10B-01)
# ---------------------------------------------------------------------------


@router.post("", response_model=SamlProviderResponse, status_code=201)
async def create_saml_provider(
    body: SamlProviderCreate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    """Create a new SAML provider configuration.

    Returns 409 if a provider with the same slug already exists.
    """
    existing = await session.execute(select(SamlProvider).where(SamlProvider.slug == body.slug))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="SAML provider slug already exists")

    provider = SamlProvider(
        name=body.name,
        slug=body.slug,
        idp_entity_id=body.idp_entity_id,
        idp_sso_url=body.idp_sso_url,
        idp_slo_url=body.idp_slo_url,
        idp_x509_cert=body.idp_x509_cert,
        # 10C-03: Multi-cert
        idp_x509_cert_multi=body.idp_x509_cert_multi,
        sp_entity_id=body.sp_entity_id,
        sp_acs_url=body.sp_acs_url,
        sp_slo_url=body.sp_slo_url,
        sp_x509_cert=body.sp_x509_cert,
        attr_email=body.attr_email,
        attr_name=body.attr_name,
        attr_uid=body.attr_uid,
        # 10C-04: Group mapping
        attr_groups=body.attr_groups,
        group_role_mapping=body.group_role_mapping,
        sync_roles_on_login=body.sync_roles_on_login,
        is_active=body.is_active,
        display_order=body.display_order,
        want_assertions_signed=body.want_assertions_signed,
        authn_requests_signed=body.authn_requests_signed,
        # 10C-02: Encrypted assertions
        want_assertions_encrypted=body.want_assertions_encrypted,
        want_name_id_encrypted=body.want_name_id_encrypted,
    )

    if body.sp_private_key:
        provider.set_sp_private_key(body.sp_private_key)

    # Auto-generate SP certificate if not provided
    if not body.sp_x509_cert:
        cert_pem, key_pem = _generate_sp_certificate(body.slug)
        provider.sp_x509_cert = cert_pem
        provider.set_sp_private_key(key_pem)

    session.add(provider)
    await session.flush()
    await session.refresh(provider)

    logger.info("SAML provider created: %s (slug=%s)", body.name, body.slug)
    return _provider_to_response(provider)


@router.get("", response_model=list[SamlProviderResponse])
async def list_saml_providers(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[dict[str, Any]]:
    """List all SAML providers (paginated, ordered by display_order)."""
    offset = (page - 1) * per_page
    result = await session.execute(
        select(SamlProvider)
        .order_by(SamlProvider.display_order, SamlProvider.name)
        .offset(offset)
        .limit(per_page)
    )
    return [_provider_to_response(p) for p in result.scalars().all()]


@router.get("/{provider_id}", response_model=SamlProviderResponse)
async def get_saml_provider(
    provider_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    """Get SAML provider details by ID."""
    provider = await session.get(SamlProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="SAML provider not found")
    return _provider_to_response(provider)


@router.patch("/{provider_id}", response_model=SamlProviderResponse)
async def update_saml_provider(
    provider_id: uuid.UUID,
    body: SamlProviderUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    """Update a SAML provider. Only provided fields are changed.

    Returns 409 if the new slug conflicts with another provider.
    """
    provider = await session.get(SamlProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="SAML provider not found")

    update_data = body.model_dump(exclude_unset=True)

    # Handle slug uniqueness check
    if "slug" in update_data and update_data["slug"] != provider.slug:
        existing = await session.execute(
            select(SamlProvider).where(SamlProvider.slug == update_data["slug"])
        )
        if existing.scalar_one_or_none() is not None:
            raise HTTPException(status_code=409, detail="SAML provider slug already exists")

    # Handle sp_private_key separately (encrypt it)
    if "sp_private_key" in update_data:
        secret = update_data.pop("sp_private_key")
        if secret is not None:
            provider.set_sp_private_key(secret)
        else:
            # Allow clearing the private key
            provider.sp_private_key_encrypted = None

    # Apply remaining fields
    for field, value in update_data.items():
        setattr(provider, field, value)

    await session.flush()
    await session.refresh(provider)

    logger.info("SAML provider updated: %s (id=%s)", provider.name, provider_id)
    return _provider_to_response(provider)


@router.delete("/{provider_id}", status_code=204)
async def delete_saml_provider(
    provider_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    """Delete a SAML provider configuration."""
    provider = await session.get(SamlProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="SAML provider not found")

    await session.delete(provider)
    await session.flush()

    logger.info("SAML provider deleted: %s (id=%s)", provider.name, provider_id)


# ---------------------------------------------------------------------------
# Import metadata (10B-02)
# ---------------------------------------------------------------------------


@router.post("/import-metadata", response_model=SamlProviderResponse, status_code=201)
async def import_saml_metadata(
    body: SamlMetadataImport,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    """Create a SAML provider by importing IdP metadata XML.

    Parses the XML to extract entity ID, SSO URL, SLO URL, and X509 certificate.
    Returns 409 if a provider with the same slug already exists.
    Returns 422 if the metadata XML is invalid or missing required elements.
    """
    # Check slug uniqueness
    existing = await session.execute(select(SamlProvider).where(SamlProvider.slug == body.slug))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="SAML provider slug already exists")

    # Parse metadata
    try:
        parsed = _parse_idp_metadata(body.metadata_xml)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    provider = SamlProvider(
        name=body.name,
        slug=body.slug,
        idp_entity_id=parsed["idp_entity_id"],
        idp_sso_url=parsed["idp_sso_url"],
        idp_slo_url=parsed["idp_slo_url"],
        idp_x509_cert=parsed["idp_x509_cert"],
        is_active=body.is_active,
        display_order=body.display_order,
    )

    # Auto-generate SP certificate for imported providers
    cert_pem, key_pem = _generate_sp_certificate(body.slug)
    provider.sp_x509_cert = cert_pem
    provider.set_sp_private_key(key_pem)

    session.add(provider)
    await session.flush()
    await session.refresh(provider)

    logger.info("SAML provider created from metadata: %s (slug=%s)", body.name, body.slug)
    return _provider_to_response(provider)


# ---------------------------------------------------------------------------
# SP Metadata & Test Config (10B-03)
# ---------------------------------------------------------------------------


@router.get("/{provider_id}/sp-metadata", response_model=SamlSpMetadataResponse)
async def get_sp_metadata(
    provider_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    """Get the SP metadata XML for a SAML provider.

    Returns the generated SP metadata that can be provided to the IdP.
    """
    provider = await session.get(SamlProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="SAML provider not found")

    entity_id = provider.sp_entity_id or f"urn:mail-server:saml:{provider.slug}"
    metadata_xml = _generate_sp_metadata_xml(provider)

    return {
        "entity_id": entity_id,
        "acs_url": provider.sp_acs_url or "",
        "slo_url": None,
        "x509_cert": provider.sp_x509_cert,
        "metadata_xml": metadata_xml,
    }


@router.post("/{provider_id}/test-config", response_model=SamlTestConfigResponse)
async def test_saml_config(
    provider_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    """Test/validate a SAML provider configuration.

    Checks that required fields are present and valid without actually
    performing a SAML flow. Returns validation results.
    """
    provider = await session.get(SamlProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="SAML provider not found")

    errors: list[str] = []
    warnings: list[str] = []

    # Validate required IdP fields
    if not provider.idp_entity_id:
        errors.append("IdP Entity ID is missing")
    if not provider.idp_sso_url:
        errors.append("IdP SSO URL is missing")
    if not provider.idp_x509_cert:
        errors.append("IdP X509 certificate is missing")

    # Validate IdP SSO URL format
    if provider.idp_sso_url and not provider.idp_sso_url.startswith("http"):
        errors.append("IdP SSO URL must start with http:// or https://")

    # Validate SP configuration
    if not provider.sp_entity_id:
        warnings.append("SP Entity ID is not set; a default will be generated")
    if not provider.sp_acs_url:
        warnings.append("SP ACS URL is not set; SAML responses cannot be received")

    # Check signing configuration
    if provider.authn_requests_signed and provider.sp_private_key_encrypted is None:
        errors.append("AuthnRequest signing is enabled but no SP private key is configured")
    if provider.authn_requests_signed and not provider.sp_x509_cert:
        warnings.append("AuthnRequest signing is enabled but no SP certificate is configured")

    # Check IdP SLO URL
    if not provider.idp_slo_url:
        warnings.append("IdP SLO URL is not configured; single logout will not work")

    # Check if provider is active
    if not provider.is_active:
        warnings.append("Provider is currently disabled")

    # 10C-02: Check encrypted assertion configuration
    if provider.want_assertions_encrypted and provider.sp_private_key_encrypted is None:
        errors.append("Encrypted assertions enabled but no SP private key configured")
    if provider.want_name_id_encrypted and provider.sp_private_key_encrypted is None:
        errors.append("Encrypted NameID enabled but no SP private key configured")

    # 10C-04: Check group-to-role mapping consistency
    if provider.sync_roles_on_login and not provider.group_role_mapping:
        warnings.append("Role sync on login is enabled but no group-to-role mapping configured")
    if provider.group_role_mapping and not provider.attr_groups:
        warnings.append("Group-to-role mapping configured but attr_groups is not set")

    # 10C-03: Check multi-cert
    if provider.idp_x509_cert_multi:
        multi = provider.idp_x509_cert_multi
        if isinstance(multi, dict):
            cert_count = len(multi.get("signing", [])) + len(multi.get("encryption", []))
        elif isinstance(multi, list):
            cert_count = len(multi)
        else:
            cert_count = 0
            warnings.append("idp_x509_cert_multi has unexpected format")
        if cert_count > 0:
            warnings.append(f"Multi-cert configured with {cert_count} additional certificate(s)")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "idp_entity_id": provider.idp_entity_id,
        "sp_entity_id": provider.sp_entity_id or f"urn:mail-server:saml:{provider.slug}",
        "sso_url": provider.idp_sso_url,
    }


# ---------------------------------------------------------------------------
# SP Certificate Management
# ---------------------------------------------------------------------------


@router.get("/{provider_id}/sp-certificate")
async def download_sp_certificate(
    provider_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> RawResponse:
    """Download the SP certificate as a PEM file."""
    provider = await session.get(SamlProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="SAML provider not found")
    if not provider.sp_x509_cert:
        raise HTTPException(status_code=404, detail="No SP certificate configured")

    return RawResponse(
        content=provider.sp_x509_cert,
        media_type="application/x-pem-file",
        headers={"Content-Disposition": f'attachment; filename="sp-{provider.slug}.crt"'},
    )


@router.post(
    "/{provider_id}/sp-certificate/regenerate",
    response_model=SamlProviderResponse,
)
async def regenerate_sp_certificate(
    provider_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    """Regenerate the SP certificate and private key.

    Generates a new self-signed X.509 certificate.  The old certificate
    is replaced — you must re-upload the new SP metadata to your IdP.
    """
    provider = await session.get(SamlProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="SAML provider not found")

    cert_pem, key_pem = _generate_sp_certificate(provider.slug)
    provider.sp_x509_cert = cert_pem
    provider.set_sp_private_key(key_pem)

    await session.flush()
    await session.refresh(provider)

    logger.info("SP certificate regenerated for SAML provider: %s", provider.slug)
    return _provider_to_response(provider)


# ---------------------------------------------------------------------------
# Debug Assertion Tool (10C-05)
# ---------------------------------------------------------------------------


class DebugAssertionRequest(BaseModel):
    """POST /saml-providers/{id}/debug-assertion request body."""

    saml_response: str  # Base64-encoded SAML Response XML


class DebugAssertionResponse(BaseModel):
    """Parsed SAML assertion structure for debugging."""

    raw_xml: str | None = None
    issuer: str | None = None
    name_id: dict[str, Any] | None = None
    attributes: dict[str, list[str]] = {}
    conditions: dict[str, str] | None = None
    is_encrypted: bool = False
    parsed: dict[str, Any] = {}
    error: str | None = None


@router.post(
    "/{provider_id}/debug-assertion",
    response_model=DebugAssertionResponse,
)
async def debug_saml_assertion(
    provider_id: uuid.UUID,
    body: DebugAssertionRequest,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> dict[str, Any]:
    """Parse a base64-encoded SAML response for debugging (10C-05).

    Does NOT validate signatures or time constraints.  Provides a
    human-readable view of the assertion XML including:

    - Issuer
    - NameID (value and format)
    - Attributes and their values
    - Conditions (NotBefore / NotOnOrAfter)
    - SessionIndex
    - Whether the assertion is encrypted
    - If the SP private key is configured, attempts decryption

    This is an admin-only endpoint for troubleshooting SAML integrations.
    """
    provider = await session.get(SamlProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="SAML provider not found")

    result = _parse_saml_response_debug(
        saml_response_b64=body.saml_response,
        provider=provider,
    )

    return result


# ---------------------------------------------------------------------------
# Debug assertion parser (inline, no cross-service imports)
# ---------------------------------------------------------------------------

# SAML 2.0 XML namespaces
_SAML_NS = "urn:oasis:names:tc:SAML:2.0:assertion"
_SAMLP_NS = "urn:oasis:names:tc:SAML:2.0:protocol"
_XENC_NS = "http://www.w3.org/2001/04/xmlenc#"

_DEBUG_NS = {
    "saml": _SAML_NS,
    "samlp": _SAMLP_NS,
    "xenc": _XENC_NS,
}


def _parse_saml_response_debug(
    saml_response_b64: str,
    provider: SamlProvider | None = None,
) -> dict[str, Any]:
    """Parse a base64-encoded SAML response for debugging.

    Does NOT validate signatures or time constraints.
    If a provider with an SP private key is given, encrypted assertion
    decryption is attempted via python3-saml.
    """
    try:
        xml_bytes = base64.b64decode(saml_response_b64)
    except Exception as exc:
        return {"error": f"Failed to base64-decode: {exc}"}

    xml_str = xml_bytes.decode("utf-8", errors="replace")

    result: dict[str, Any] = {
        "raw_xml": xml_str,
        "parsed": {},
        "attributes": {},
        "name_id": None,
        "issuer": None,
        "conditions": None,
        "is_encrypted": False,
    }

    try:
        root = ET.fromstring(xml_str)  # noqa: S314
        result["parsed"]["root_tag"] = root.tag

        # Check for encrypted assertion
        encrypted_assertions = root.findall(f".//{{{_SAML_NS}}}EncryptedAssertion")
        if encrypted_assertions:
            result["is_encrypted"] = True
            result["parsed"]["encrypted_assertion_count"] = len(encrypted_assertions)

            # Attempt decryption if SP private key is available
            if provider is not None:
                sp_key = provider.get_sp_private_key()
                if sp_key:
                    try:
                        from onelogin.saml2.utils import OneLogin_Saml2_Utils

                        enc_data = encrypted_assertions[0].find(f"{{{_XENC_NS}}}EncryptedData")
                        if enc_data is not None:
                            decrypted = OneLogin_Saml2_Utils.decrypt_element(enc_data, sp_key)
                            if decrypted is not None:
                                result["parsed"]["decrypted_assertion"] = ET.tostring(
                                    decrypted, encoding="unicode"
                                )
                    except Exception as dec_exc:
                        result["parsed"]["decryption_error"] = str(dec_exc)

        # Issuer
        issuer = root.find(f".//{{{_SAML_NS}}}Issuer")
        if issuer is not None and issuer.text:
            result["issuer"] = issuer.text

        # Status
        status_code = root.find(f".//{{{_SAMLP_NS}}}Status/{{{_SAMLP_NS}}}StatusCode")
        if status_code is not None:
            result["parsed"]["status_code"] = status_code.get("Value", "")

        # Process unencrypted assertion
        assertion = root.find(f".//{{{_SAML_NS}}}Assertion")
        if assertion is not None:
            # NameID
            name_id_el = assertion.find(f".//{{{_SAML_NS}}}Subject/{{{_SAML_NS}}}NameID")
            if name_id_el is not None:
                result["name_id"] = {
                    "value": name_id_el.text,
                    "format": name_id_el.get("Format", ""),
                }

            # Conditions
            conditions_el = assertion.find(f".//{{{_SAML_NS}}}Conditions")
            if conditions_el is not None:
                result["conditions"] = {
                    "not_before": conditions_el.get("NotBefore", ""),
                    "not_on_or_after": conditions_el.get("NotOnOrAfter", ""),
                }

            # Attributes
            attr_stmts = assertion.findall(
                f".//{{{_SAML_NS}}}AttributeStatement/{{{_SAML_NS}}}Attribute"
            )
            for attr in attr_stmts:
                attr_name = attr.get("Name", "unknown")
                values = [v.text or "" for v in attr.findall(f"{{{_SAML_NS}}}AttributeValue")]
                result["attributes"][attr_name] = values

            # SessionIndex
            authn_stmt = assertion.find(f".//{{{_SAML_NS}}}AuthnStatement")
            if authn_stmt is not None:
                result["parsed"]["session_index"] = authn_stmt.get("SessionIndex", "")
                result["parsed"]["authn_instant"] = authn_stmt.get("AuthnInstant", "")

    except ET.ParseError as parse_exc:
        result["error"] = f"XML parse error: {parse_exc}"

    return result
