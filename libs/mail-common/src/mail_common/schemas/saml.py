"""Pydantic schemas for SAML provider CRUD operations.

The sp_private_key is accepted on create/update but NEVER exposed in responses.
Includes 10C enterprise fields: multi-cert, group mapping, encrypted assertions.
"""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class SamlProviderCreate(BaseModel):
    """Schema for creating a SAML provider."""

    name: str = Field(..., min_length=1, max_length=255)
    slug: str = Field(..., min_length=1, max_length=255, pattern=r"^[a-z0-9_-]+$")

    # IdP metadata
    idp_entity_id: str = Field(..., min_length=1)
    idp_sso_url: str = Field(..., min_length=1)
    idp_slo_url: str | None = None
    idp_x509_cert: str = Field(..., min_length=1)
    # 10C-03: Additional IdP signing/encryption certificates for cert rotation
    idp_x509_cert_multi: dict[str, Any] | None = None

    # SP configuration
    sp_entity_id: str | None = None
    sp_acs_url: str | None = None
    sp_slo_url: str | None = None
    sp_x509_cert: str | None = None
    sp_private_key: str | None = None

    # Attribute mapping
    attr_email: str = "urn:oid:0.9.2342.19200300.100.1.3"
    attr_name: str = "urn:oid:2.5.4.42"
    attr_uid: str = "urn:oid:0.9.2342.19200300.100.1.1"
    # 10C-04: Group attribute name
    attr_groups: str | None = "groups"

    # 10C-04: Group-to-role mapping
    group_role_mapping: dict[str, str] | None = None
    sync_roles_on_login: bool = False

    # Flags
    is_active: bool = True
    display_order: int = 0
    want_assertions_signed: bool = True
    authn_requests_signed: bool = False
    # 10C-02: Encrypted assertion flags
    want_assertions_encrypted: bool = False
    want_name_id_encrypted: bool = False


class SamlProviderUpdate(BaseModel):
    """Schema for updating a SAML provider. All fields optional."""

    name: str | None = Field(None, min_length=1, max_length=255)
    slug: str | None = Field(None, min_length=1, max_length=255, pattern=r"^[a-z0-9_-]+$")

    # IdP metadata
    idp_entity_id: str | None = Field(None, min_length=1)
    idp_sso_url: str | None = Field(None, min_length=1)
    idp_slo_url: str | None = None
    idp_x509_cert: str | None = Field(None, min_length=1)
    # 10C-03: Multi-cert
    idp_x509_cert_multi: dict[str, Any] | None = None

    # SP configuration
    sp_entity_id: str | None = None
    sp_acs_url: str | None = None
    sp_slo_url: str | None = None
    sp_x509_cert: str | None = None
    sp_private_key: str | None = None

    # Attribute mapping
    attr_email: str | None = None
    attr_name: str | None = None
    attr_uid: str | None = None
    # 10C-04: Group attribute
    attr_groups: str | None = None

    # 10C-04: Group-to-role mapping
    group_role_mapping: dict[str, str] | None = None
    sync_roles_on_login: bool | None = None

    # Flags
    is_active: bool | None = None
    display_order: int | None = None
    want_assertions_signed: bool | None = None
    authn_requests_signed: bool | None = None
    # 10C-02: Encrypted assertion flags
    want_assertions_encrypted: bool | None = None
    want_name_id_encrypted: bool | None = None


class SamlProviderResponse(BaseModel):
    """Schema for SAML provider response. Never exposes sp_private_key."""

    id: uuid.UUID
    name: str
    slug: str

    # IdP metadata
    idp_entity_id: str
    idp_sso_url: str
    idp_slo_url: str | None = None
    idp_x509_cert: str
    # 10C-03: Multi-cert
    idp_x509_cert_multi: dict[str, Any] | None = None

    # SP configuration
    sp_entity_id: str | None = None
    sp_acs_url: str | None = None
    sp_slo_url: str | None = None
    sp_x509_cert: str | None = None
    has_sp_private_key: bool = False

    # Attribute mapping
    attr_email: str
    attr_name: str
    attr_uid: str
    # 10C-04: Group attribute
    attr_groups: str | None = None

    # 10C-04: Group-to-role mapping
    group_role_mapping: dict[str, str] | None = None
    sync_roles_on_login: bool = False

    # Flags
    is_active: bool
    display_order: int
    want_assertions_signed: bool
    authn_requests_signed: bool
    # 10C-02: Encrypted assertions
    want_assertions_encrypted: bool = False
    want_name_id_encrypted: bool = False

    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SamlMetadataImport(BaseModel):
    """Schema for importing SAML provider from IdP metadata XML."""

    name: str = Field(..., min_length=1, max_length=255)
    slug: str = Field(..., min_length=1, max_length=255, pattern=r"^[a-z0-9_-]+$")
    metadata_xml: str = Field(..., min_length=1, description="IdP metadata XML content")
    is_active: bool = True
    display_order: int = 0


class SamlSpMetadataResponse(BaseModel):
    """Schema for SP metadata response."""

    entity_id: str
    acs_url: str
    slo_url: str | None = None
    x509_cert: str | None = None
    metadata_xml: str


class SamlTestConfigResponse(BaseModel):
    """Schema for test-config response."""

    valid: bool
    errors: list[str] = []
    warnings: list[str] = []
    idp_entity_id: str | None = None
    sp_entity_id: str | None = None
    sso_url: str | None = None
