"""Pydantic schemas for Domain CRUD operations."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator


class DomainCreate(BaseModel):
    """Schema for creating a domain."""

    name: str = Field(..., min_length=1, max_length=255)


class DomainResponse(BaseModel):
    """Schema for domain response."""

    id: uuid.UUID
    name: str
    is_active: bool
    catch_all_mailbox_id: uuid.UUID | None = None
    postmaster_mailbox_id: uuid.UUID | None = None
    abuse_mailbox_id: uuid.UUID | None = None
    mx_verified: bool
    spf_verified: bool
    dkim_verified: bool
    dmarc_verified: bool
    ptr_verified: bool
    mta_sts_verified: bool
    tls_rpt_verified: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DnsVerificationResult(BaseModel):
    """Result of a DNS verification check."""

    domain: str
    mx_verified: bool
    spf_verified: bool
    dkim_verified: bool
    dmarc_verified: bool
    ptr_verified: bool
    mta_sts_verified: bool
    tls_rpt_verified: bool


class DnsRecordStatus(StrEnum):
    """Status of a DNS record compared to its expected value."""

    OK = "ok"
    MISSING = "missing"
    MISMATCH = "mismatch"
    MISCONFIGURED = "misconfigured"


class DnsRecordEntry(BaseModel):
    """A single DNS record in the guide response."""

    type: str
    host: str
    expected: str
    current: str | None = None
    status: DnsRecordStatus
    informational: bool = False
    optional: bool = False
    raw_override: bool = False


class DnsGuideResponse(BaseModel):
    """DNS record guide for a domain — shows expected vs current records."""

    records: list[DnsRecordEntry]


# ---------------------------------------------------------------------------
# Domain routing schemas
# ---------------------------------------------------------------------------


class DomainRoutingUpdate(BaseModel):
    """Request body for setting domain routing targets."""

    postmaster_mailbox_id: uuid.UUID | None = None
    abuse_mailbox_id: uuid.UUID | None = None
    catch_all_mailbox_id: uuid.UUID | None = None


class DomainRoutingResponse(BaseModel):
    """Response with routing configuration and resolved addresses."""

    postmaster_mailbox_id: uuid.UUID | None = None
    postmaster_address: str | None = None
    abuse_mailbox_id: uuid.UUID | None = None
    abuse_address: str | None = None
    catch_all_mailbox_id: uuid.UUID | None = None
    catch_all_address: str | None = None


# ---------------------------------------------------------------------------
# Per-domain DNS override schemas
# ---------------------------------------------------------------------------


class DomainDnsOverrideCreate(BaseModel):
    """Schema for creating / updating per-domain DNS overrides.

    All fields are optional.  A ``None`` value means "use global default".
    """

    dkim_record_type: str | None = Field(None, pattern=r"^(cname|txt)$")
    dkim_cname_target: str | None = Field(None, max_length=255)
    spf_extra_includes: str | None = Field(None, max_length=1000)
    dmarc_policy: str | None = Field(None, pattern=r"^(none|quarantine|reject)$")
    dmarc_sp: str | None = Field(None, pattern=r"^(none|quarantine|reject)$")
    dmarc_pct: int | None = Field(None, ge=0, le=100)
    dmarc_rua: str | None = Field(None, max_length=255)
    dmarc_ruf: str | None = Field(None, max_length=255)
    # DMARC advanced fields
    dmarc_adkim: str | None = Field(None, pattern=r"^[rs]$")
    dmarc_aspf: str | None = Field(None, pattern=r"^[rs]$")
    dmarc_fo: str | None = Field(None, pattern=r"^[01ds](,[01ds])*$")
    dmarc_rf: str | None = Field(None, pattern=r"^afrf$")
    dmarc_ri: int | None = Field(None, ge=0)
    mta_sts_mode: str | None = Field(None, pattern=r"^(testing|enforce|none)$")
    tls_rpt_rua: str | None = Field(None, max_length=255)
    # Raw overrides
    raw_spf: str | None = Field(None, max_length=2000)
    raw_dkim: str | None = Field(None, max_length=2000)
    raw_dmarc: str | None = Field(None, max_length=2000)
    raw_mta_sts: str | None = Field(None, max_length=2000)
    raw_tls_rpt: str | None = Field(None, max_length=2000)
    use_global_defaults: bool = False

    @field_validator("raw_spf")
    @classmethod
    def validate_raw_spf(cls, v: str | None) -> str | None:
        if v is not None and not v.startswith("v=spf1"):
            raise ValueError("raw_spf must start with 'v=spf1'")
        return v

    @field_validator("raw_dmarc")
    @classmethod
    def validate_raw_dmarc(cls, v: str | None) -> str | None:
        if v is not None and not v.startswith("v=DMARC1"):
            raise ValueError("raw_dmarc must start with 'v=DMARC1'")
        return v

    @field_validator("raw_tls_rpt")
    @classmethod
    def validate_raw_tls_rpt(cls, v: str | None) -> str | None:
        if v is not None and not v.startswith("v=TLSRPTv1"):
            raise ValueError("raw_tls_rpt must start with 'v=TLSRPTv1'")
        return v

    @field_validator("raw_dkim")
    @classmethod
    def validate_raw_dkim(cls, v: str | None) -> str | None:
        if v is not None and "v=DKIM1" not in v:
            raise ValueError("raw_dkim must contain 'v=DKIM1'")
        return v

    @field_validator("raw_mta_sts")
    @classmethod
    def validate_raw_mta_sts(cls, v: str | None) -> str | None:
        if v is not None and not v.startswith("v=STSv1"):
            raise ValueError("raw_mta_sts must start with 'v=STSv1'")
        return v


class DomainDnsOverrideResponse(BaseModel):
    """Response schema for per-domain DNS overrides."""

    id: uuid.UUID
    domain_id: uuid.UUID
    dkim_record_type: str | None = None
    dkim_cname_target: str | None = None
    spf_extra_includes: str | None = None
    dmarc_policy: str | None = None
    dmarc_sp: str | None = None
    dmarc_pct: int | None = None
    dmarc_rua: str | None = None
    dmarc_ruf: str | None = None
    dmarc_adkim: str | None = None
    dmarc_aspf: str | None = None
    dmarc_fo: str | None = None
    dmarc_rf: str | None = None
    dmarc_ri: int | None = None
    mta_sts_mode: str | None = None
    tls_rpt_rua: str | None = None
    raw_spf: str | None = None
    raw_dkim: str | None = None
    raw_dmarc: str | None = None
    raw_mta_sts: str | None = None
    raw_tls_rpt: str | None = None
    use_global_defaults: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
