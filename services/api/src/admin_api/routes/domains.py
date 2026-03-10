"""Domain management endpoints — CRUD + DNS verification + DNS record guide.

Domains are managed entities that define which email addresses the server handles.
DNS verification uses dnspython to check MX, SPF, DKIM, DMARC, PTR, MTA-STS,
and TLS-RPT records.
"""

import logging
from inspect import isawaitable
import uuid
from typing import Any

import dns.asyncresolver
import dns.exception
import dns.rdatatype
import dns.reversename
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_dashboard_access
from mail_common.models import DkimKey, Domain, DomainDnsOverride, Mailbox, ServerConfig
from mail_common.schemas.domain import (
    DnsGuideResponse,
    DnsRecordEntry,
    DnsRecordStatus,
    DnsVerificationResult,
    DomainCreate,
    DomainDnsOverrideCreate,
    DomainDnsOverrideResponse,
    DomainResponse,
    DomainRoutingResponse,
    DomainRoutingUpdate,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/domains", tags=["domains"])

# Default DKIM selector — configurable via dashboard in production.
DEFAULT_DKIM_SELECTOR = "default"

# DNS resolver timeout in seconds.
_DNS_TIMEOUT = 10.0

# HTTPS fetch timeout for MTA-STS policy file.
_HTTPS_TIMEOUT = 10.0


# ---------------------------------------------------------------------------
# Request / response models local to this module
# ---------------------------------------------------------------------------


class CatchAllRequest(BaseModel):
    """Body for setting a catch-all mailbox."""

    mailbox_id: uuid.UUID


# ---------------------------------------------------------------------------
# Server config helpers
# ---------------------------------------------------------------------------


async def _get_server_config(
    session: AsyncSession,
    namespace: str,
    key: str,
) -> str | None:
    """Look up a value from the server_config table.

    Args:
        session: Async DB session.
        namespace: Config namespace (e.g. ``server``).
        key: Config key (e.g. ``hostname``).

    Returns:
        The string value or None if not found.
    """
    result = await session.execute(
        select(ServerConfig.value).where(
            ServerConfig.namespace == namespace,
            ServerConfig.key == key,
        )
    )
    row = result.scalar_one_or_none()
    if row is None:
        return None
    return str(row) if not isinstance(row, str) else row


async def _get_hostname(session: AsyncSession) -> str:
    """Return the server hostname from DB config, falling back to 'localhost'."""
    hostname = await _get_server_config(session, "server", "hostname")
    return hostname or "localhost"


async def _get_public_ip_config(session: AsyncSession) -> tuple[str | None, str | None]:
    """Return configured public IPv4 and IPv6 values for DNS guidance."""
    public_ipv4 = await _get_server_config(session, "server", "public_ipv4")
    public_ipv6 = await _get_server_config(session, "server", "public_ipv6")

    ipv4 = public_ipv4.strip() if isinstance(public_ipv4, str) else ""
    ipv6 = public_ipv6.strip() if isinstance(public_ipv6, str) else ""

    return ipv4 or None, ipv6 or None


async def _get_global_dns_config(session: AsyncSession) -> dict[str, Any]:
    """Load all ``dns.*`` config entries into a dict with defaults."""
    defaults: dict[str, Any] = {
        "dkim_record_type": "cname",
        "dkim_cname_target": "",
        "spf_extra_includes": [],
        "dmarc_policy": "none",
        "dmarc_sp": "none",
        "dmarc_pct": 100,
        "dmarc_rua": "",
        "dmarc_ruf": "",
        "mta_sts_mode": "testing",
        "tls_rpt_rua": "",
    }
    result = await session.execute(
        select(ServerConfig.key, ServerConfig.value).where(
            ServerConfig.namespace == "dns",
        )
    )
    for key, value in result.all():
        defaults[key] = value
    return defaults


async def _get_domain_dns_override(
    session: AsyncSession, domain_id: uuid.UUID
) -> DomainDnsOverride | None:
    """Fetch per-domain DNS override row (if any)."""
    result = await session.execute(
        select(DomainDnsOverride).where(DomainDnsOverride.domain_id == domain_id)
    )
    return result.scalar_one_or_none()


async def _get_dns_config(
    session: AsyncSession,
    domain_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Load DNS config — per-domain override merged with global defaults.

    Per-domain override fields that are non-NULL take precedence.
    If the override row has ``use_global_defaults=True`` or doesn't exist,
    global defaults are returned as-is.
    """
    cfg = await _get_global_dns_config(session)

    if domain_id is None:
        return cfg

    override = await _get_domain_dns_override(session, domain_id)
    if override is None or override.use_global_defaults:
        return cfg

    # Merge non-NULL fields from override
    _OVERRIDE_FIELDS = [
        "dkim_record_type",
        "dkim_cname_target",
        "dmarc_policy",
        "dmarc_sp",
        "dmarc_pct",
        "dmarc_rua",
        "dmarc_ruf",
        "dmarc_adkim",
        "dmarc_aspf",
        "dmarc_fo",
        "dmarc_rf",
        "dmarc_ri",
        "mta_sts_mode",
        "tls_rpt_rua",
        "raw_spf",
        "raw_dkim",
        "raw_dmarc",
        "raw_mta_sts",
        "raw_tls_rpt",
    ]
    for field in _OVERRIDE_FIELDS:
        val = getattr(override, field, None)
        if val is not None:
            cfg[field] = val

    # spf_extra_includes is stored as comma-separated string in override
    if override.spf_extra_includes is not None:
        raw = override.spf_extra_includes.strip()
        cfg["spf_extra_includes"] = [s.strip() for s in raw.split(",") if s.strip()] if raw else []

    return cfg


# ---------------------------------------------------------------------------
# Async DNS helpers
# ---------------------------------------------------------------------------


def _make_resolver() -> dns.asyncresolver.Resolver:
    """Create a DNS async resolver with a sensible timeout."""
    resolver = dns.asyncresolver.Resolver()
    resolver.lifetime = _DNS_TIMEOUT
    return resolver


async def _resolve_txt(name: str) -> list[str]:
    """Resolve TXT records for a name. Returns list of concatenated strings."""
    resolver = _make_resolver()
    try:
        answers = await resolver.resolve(name, "TXT")
    except dns.exception.DNSException:
        return []

    results: list[str] = []
    for rdata in answers:
        txt = "".join(
            s.decode("utf-8", errors="replace") if isinstance(s, bytes) else s
            for s in rdata.strings
        )
        results.append(txt)
    return results


async def _resolve_mx(domain: str) -> list[str]:
    """Resolve MX records for a domain. Returns e.g. ['10 mail.example.com.']."""
    resolver = _make_resolver()
    try:
        answers = await resolver.resolve(domain, "MX")
        return [rdata.to_text() for rdata in answers]
    except dns.exception.DNSException:
        return []


async def _resolve_a(name: str) -> list[str]:
    """Resolve A records. Returns list of IPv4 address strings."""
    resolver = _make_resolver()
    try:
        answers = await resolver.resolve(name, "A")
        return [rdata.address for rdata in answers]
    except dns.exception.DNSException:
        return []


async def _resolve_aaaa(name: str) -> list[str]:
    """Resolve AAAA records. Returns list of IPv6 address strings."""
    resolver = _make_resolver()
    try:
        answers = await resolver.resolve(name, "AAAA")
        return [rdata.address for rdata in answers]
    except dns.exception.DNSException:
        return []


async def _resolve_ptr(ip: str) -> list[str]:
    """Resolve PTR records for an IP address. Returns list of hostnames."""
    resolver = _make_resolver()
    try:
        rev_name = dns.reversename.from_address(ip)
        answers = await resolver.resolve(rev_name, "PTR")
        return [rdata.target.to_text().rstrip(".") for rdata in answers]
    except dns.exception.DNSException:
        return []


async def _resolve_cname(name: str) -> str | None:
    """Resolve CNAME record for a name. Returns target or None."""
    resolver = _make_resolver()
    try:
        answers = await resolver.resolve(name, "CNAME")
        for rdata in answers:
            return rdata.target.to_text().rstrip(".")
    except dns.exception.DNSException:
        pass
    return None


# ---------------------------------------------------------------------------
# DNS verification checks
# ---------------------------------------------------------------------------


async def _check_mx(domain: str) -> bool:
    """Check if the domain has MX records."""
    records = await _resolve_mx(domain)
    return len(records) > 0


async def _check_spf(domain: str) -> bool:
    """Check if the domain has a valid SPF record (v=spf1 in TXT)."""
    records = await _resolve_txt(domain)
    return any(r.startswith("v=spf1") for r in records)


async def _check_dkim(domain: str, selector: str = DEFAULT_DKIM_SELECTOR) -> bool:
    """Check if the domain has a DKIM record at <selector>._domainkey.<domain>.

    Accepts both direct TXT and CNAME delegation (CNAME that ultimately
    resolves to a TXT with v=DKIM1).
    """
    dkim_domain = f"{selector}._domainkey.{domain}"
    # Try TXT first (covers both direct TXT and CNAME → TXT resolution)
    records = await _resolve_txt(dkim_domain)
    if any("v=DKIM1" in r or "p=" in r for r in records):
        return True
    # Also accept CNAME existence (delegation in place, TXT not yet resolved)
    cname = await _resolve_cname(dkim_domain)
    return cname is not None


async def _check_dmarc(domain: str) -> bool:
    """Check if the domain has a DMARC record at _dmarc.<domain>."""
    dmarc_domain = f"_dmarc.{domain}"
    records = await _resolve_txt(dmarc_domain)
    return any(r.startswith("v=DMARC1") for r in records)


async def _check_ptr(hostname: str) -> bool:
    """Check PTR/rDNS for the server's IPs.

    Looks up A/AAAA records for the hostname, then for each IP
    verifies that the PTR record resolves back to the hostname.

    Args:
        hostname: The server hostname from DB config.

    Returns:
        True if at least one IP has a matching PTR record.
    """
    if hostname == "localhost":
        return False

    ipv4s = await _resolve_a(hostname)
    ipv6s = await _resolve_aaaa(hostname)
    all_ips = ipv4s + ipv6s

    if not all_ips:
        return False

    hostname_lower = hostname.lower()
    for ip in all_ips:
        ptr_names = await _resolve_ptr(ip)
        if any(name.lower() == hostname_lower for name in ptr_names):
            return True

    return False


async def _check_mta_sts(domain: str) -> bool:
    """Check MTA-STS for a domain (RFC 8461).

    Validates:
    1. ``_mta-sts.{domain}`` TXT record with ``v=STSv1``
    2. Policy file at ``https://mta-sts.{domain}/.well-known/mta-sts.txt``
    3. Policy has required fields: version, mode, mx, max_age

    Returns:
        True if both the DNS record and policy file are valid.
    """
    # Step 1: Check DNS TXT record
    records = await _resolve_txt(f"_mta-sts.{domain}")
    valid_records = [r for r in records if r.startswith("v=STSv1")]
    if len(valid_records) != 1:
        return False

    # Step 2: Fetch policy file
    url = f"https://mta-sts.{domain}/.well-known/mta-sts.txt"
    try:
        async with httpx.AsyncClient(timeout=_HTTPS_TIMEOUT, follow_redirects=False) as client:
            response = await client.get(url)
        if response.status_code != 200:
            return False
        raw = response.text
    except (httpx.HTTPError, Exception):
        return False

    # Step 3: Parse policy
    fields: dict[str, str] = {}
    has_mx = False
    for line in raw.splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        k, _, v = line.partition(":")
        k = k.strip().lower()
        v = v.strip()
        if k == "mx":
            has_mx = True
        else:
            fields[k] = v

    if fields.get("version") != "STSv1":
        return False
    if fields.get("mode") not in {"enforce", "testing", "none"}:
        return False
    if "max_age" not in fields:
        return False
    try:
        int(fields["max_age"])
    except ValueError:
        return False
    if not has_mx and fields.get("mode") != "none":
        return False

    return True


async def _check_tls_rpt(domain: str) -> bool:
    """Check TLS-RPT for a domain (RFC 8460).

    Validates ``_smtp._tls.{domain}`` TXT record starts with
    ``v=TLSRPTv1`` and contains ``rua=``.

    Returns:
        True if exactly one valid TLS-RPT record exists.
    """
    records = await _resolve_txt(f"_smtp._tls.{domain}")
    valid = [r for r in records if r.startswith("v=TLSRPTv1") and "rua=" in r]
    return len(valid) == 1


async def verify_domain_dns(
    domain: str,
    hostname: str,
    dkim_selector: str = DEFAULT_DKIM_SELECTOR,
) -> DnsVerificationResult:
    """Run all DNS checks for a domain and return the results.

    Args:
        domain: The domain name to verify.
        hostname: Server hostname for PTR checks.
        dkim_selector: DKIM selector to check.

    Returns:
        Verification result with all 7 checks.
    """
    return DnsVerificationResult(
        domain=domain,
        mx_verified=await _check_mx(domain),
        spf_verified=await _check_spf(domain),
        dkim_verified=await _check_dkim(domain, selector=dkim_selector),
        dmarc_verified=await _check_dmarc(domain),
        ptr_verified=await _check_ptr(hostname),
        mta_sts_verified=await _check_mta_sts(domain),
        tls_rpt_verified=await _check_tls_rpt(domain),
    )


# ---------------------------------------------------------------------------
# DNS guide helpers
# ---------------------------------------------------------------------------


def _determine_status(
    expected: str, current: str | None, *, prefix_check: str | None = None
) -> DnsRecordStatus:
    """Determine the status of a DNS record compared to its expected value.

    Args:
        expected: The expected record value.
        current: The current record value (None if missing).
        prefix_check: If set, a record that exists but doesn't start with
            this prefix is ``misconfigured`` instead of ``mismatch``.

    Returns:
        The appropriate status enum value.
    """
    if current is None:
        return DnsRecordStatus.MISSING
    if current == expected:
        return DnsRecordStatus.OK
    if prefix_check and not current.startswith(prefix_check):
        return DnsRecordStatus.MISCONFIGURED
    return DnsRecordStatus.MISMATCH


async def _get_active_dkim_key(session: AsyncSession, domain_id: uuid.UUID) -> DkimKey | None:
    """Get the active DKIM key for a domain."""
    result = await session.execute(
        select(DkimKey).where(
            DkimKey.domain_id == domain_id,
            DkimKey.is_active.is_(True),
        )
    )
    maybe_key = result.scalar_one_or_none()

    if isawaitable(maybe_key):
        maybe_key = await maybe_key

    return maybe_key


async def _build_dns_guide(
    domain: Domain,
    session: AsyncSession,
) -> list[DnsRecordEntry]:
    """Build the DNS record guide entries for a domain.

    Generates expected values based on DB-stored DNS config, queries current
    DNS state, and computes status for each record type.  Supports both
    **CNAME delegation** (commercial-style) and **direct TXT** for DKIM.

    Args:
        domain: The Domain model instance.
        session: Async DB session for config/DKIM lookups.

    Returns:
        List of DnsRecordEntry items.
    """
    hostname = await _get_hostname(session)
    public_ipv4, public_ipv6 = await _get_public_ip_config(session)
    dns_cfg = await _get_dns_config(session, domain_id=domain.id)
    domain_name = domain.name
    entries: list[DnsRecordEntry] = []

    server_ips = await _resolve_a(hostname)
    current_a = server_ips[0] if server_ips else None

    # --- MX record ---
    expected_mx = f"10 {hostname}"
    mx_records = await _resolve_mx(domain_name)
    current_mx: str | None = None
    mx_status = DnsRecordStatus.MISSING
    if mx_records:
        current_mx = mx_records[0].rstrip(".")
        if hostname.lower() in current_mx.lower():
            mx_status = DnsRecordStatus.OK
        else:
            mx_status = DnsRecordStatus.MISMATCH
    entries.append(
        DnsRecordEntry(
            type="MX",
            host=domain_name,
            expected=expected_mx,
            current=current_mx,
            status=mx_status,
        )
    )

    # --- SPF record (with configurable extra includes) ---
    raw_spf = dns_cfg.get("raw_spf")
    if raw_spf:
        spf_expected = str(raw_spf)
        spf_is_raw = True
    else:
        spf_parts = ["v=spf1"]
        if public_ipv4:
            spf_parts.append(f"ip4:{public_ipv4}")
        elif current_a:
            spf_parts.append(f"ip4:{current_a}")
        if public_ipv6:
            spf_parts.append(f"ip6:{public_ipv6}")
        extra_includes = dns_cfg.get("spf_extra_includes") or []
        if isinstance(extra_includes, list):
            for inc in extra_includes:
                spf_parts.append(f"include:{inc}")
        spf_parts.append("-all")
        spf_expected = " ".join(spf_parts)
        spf_is_raw = False

    txt_records = await _resolve_txt(domain_name)
    spf_current: str | None = None
    for r in txt_records:
        if r.startswith("v=spf1"):
            spf_current = r
            break
    spf_status = _determine_status(spf_expected, spf_current, prefix_check="v=spf1")
    entries.append(
        DnsRecordEntry(
            type="TXT",
            host=domain_name,
            expected=spf_expected,
            current=spf_current,
            status=spf_status,
            raw_override=spf_is_raw,
        )
    )

    # --- DKIM record (CNAME delegation or direct TXT) ---
    raw_dkim = dns_cfg.get("raw_dkim")
    dkim_key = await _get_active_dkim_key(session, domain.id)
    selector = dkim_key.selector if dkim_key else DEFAULT_DKIM_SELECTOR
    dkim_host = f"{selector}._domainkey.{domain_name}"
    dkim_record_type = str(dns_cfg.get("dkim_record_type", "cname")).lower()

    if raw_dkim:
        # Raw override forces TXT mode
        dkim_expected = str(raw_dkim)
        dkim_records = await _resolve_txt(dkim_host)
        dkim_current: str | None = None
        for r in dkim_records:
            if "v=DKIM1" in r or "p=" in r:
                dkim_current = r
                break
        dkim_status = _determine_status(dkim_expected, dkim_current, prefix_check="v=DKIM1")
        entries.append(
            DnsRecordEntry(
                type="TXT",
                host=dkim_host,
                expected=dkim_expected,
                current=dkim_current,
                status=dkim_status,
                raw_override=True,
            )
        )
    elif dkim_record_type == "cname":
        # Commercial-style: customer sets CNAME → server hostname (or custom target)
        custom_cname = str(dns_cfg.get("dkim_cname_target") or "").strip()
        if custom_cname:
            dkim_target = custom_cname
        else:
            dkim_target = f"{selector}._domainkey.{hostname}"
        dkim_expected = dkim_target

        cname_current = await _resolve_cname(dkim_host)
        if cname_current and cname_current.lower() == dkim_target.lower():
            dkim_status = DnsRecordStatus.OK
        elif cname_current:
            dkim_status = DnsRecordStatus.MISMATCH
        else:
            # Maybe they set a TXT directly? Accept that too.
            dkim_txt = await _resolve_txt(dkim_host)
            if dkim_key and any("v=DKIM1" in r for r in dkim_txt):
                dkim_status = DnsRecordStatus.OK
            else:
                dkim_status = DnsRecordStatus.MISSING
        current_val = cname_current
        entries.append(
            DnsRecordEntry(
                type="CNAME",
                host=dkim_host,
                expected=dkim_expected,
                current=current_val,
                status=dkim_status,
            )
        )
    else:
        # Direct TXT mode
        if dkim_key:
            dkim_expected = f"v=DKIM1; k=rsa; p={dkim_key.public_key_dns}"
        else:
            dkim_expected = "v=DKIM1; k=rsa; p=<public-key>"

        dkim_records = await _resolve_txt(dkim_host)
        dkim_current: str | None = None
        for r in dkim_records:
            if "v=DKIM1" in r or "p=" in r:
                dkim_current = r
                break
        if dkim_key is None and dkim_current is None:
            dkim_status = DnsRecordStatus.MISSING
        elif dkim_key is None:
            dkim_status = DnsRecordStatus.MISMATCH
        else:
            dkim_status = _determine_status(dkim_expected, dkim_current, prefix_check="v=DKIM1")
        entries.append(
            DnsRecordEntry(
                type="TXT",
                host=dkim_host,
                expected=dkim_expected,
                current=dkim_current,
                status=dkim_status,
            )
        )

    # --- DMARC record (configurable policy/rua/ruf/pct + advanced fields) ---
    dmarc_host = f"_dmarc.{domain_name}"
    raw_dmarc = dns_cfg.get("raw_dmarc")

    if raw_dmarc:
        dmarc_expected = str(raw_dmarc)
        dmarc_is_raw = True
    else:
        dmarc_policy = dns_cfg.get("dmarc_policy", "none")
        dmarc_sp = dns_cfg.get("dmarc_sp", "none")
        dmarc_pct = dns_cfg.get("dmarc_pct", 100)
        dmarc_rua = dns_cfg.get("dmarc_rua") or f"postmaster@{domain_name}"
        dmarc_ruf = dns_cfg.get("dmarc_ruf") or ""
        dmarc_adkim = dns_cfg.get("dmarc_adkim")
        dmarc_aspf = dns_cfg.get("dmarc_aspf")
        dmarc_fo = dns_cfg.get("dmarc_fo")
        dmarc_rf = dns_cfg.get("dmarc_rf")
        dmarc_ri = dns_cfg.get("dmarc_ri")

        # Derive rua from postmaster routing if configured
        if domain.postmaster_mailbox_id is not None and domain.postmaster_mailbox:
            pm_addr = domain.postmaster_mailbox.address
            if pm_addr:
                dmarc_rua = pm_addr

        dmarc_parts = [f"v=DMARC1; p={dmarc_policy}"]
        if str(dmarc_sp) != str(dmarc_policy):
            dmarc_parts.append(f"sp={dmarc_sp}")
        # Only include adkim/aspf when they differ from RFC default (relaxed)
        if dmarc_adkim and dmarc_adkim != "r":
            dmarc_parts.append(f"adkim={dmarc_adkim}")
        if dmarc_aspf and dmarc_aspf != "r":
            dmarc_parts.append(f"aspf={dmarc_aspf}")
        if int(dmarc_pct) != 100:
            dmarc_parts.append(f"pct={dmarc_pct}")
        if dmarc_fo:
            dmarc_parts.append(f"fo={dmarc_fo}")
        if dmarc_rf and dmarc_rf != "afrf":
            dmarc_parts.append(f"rf={dmarc_rf}")
        if dmarc_ri and int(dmarc_ri) != 86400:
            dmarc_parts.append(f"ri={dmarc_ri}")
        dmarc_parts.append(f"rua=mailto:{dmarc_rua}")
        if dmarc_ruf:
            dmarc_parts.append(f"ruf=mailto:{dmarc_ruf}")
        dmarc_expected = "; ".join(dmarc_parts)
        dmarc_is_raw = False

    dmarc_records = await _resolve_txt(dmarc_host)
    dmarc_current: str | None = None
    for r in dmarc_records:
        if r.startswith("v=DMARC1"):
            dmarc_current = r
            break
    dmarc_status = _determine_status(dmarc_expected, dmarc_current, prefix_check="v=DMARC1")
    entries.append(
        DnsRecordEntry(
            type="TXT",
            host=dmarc_host,
            expected=dmarc_expected,
            current=dmarc_current,
            status=dmarc_status,
            raw_override=dmarc_is_raw,
        )
    )

    # --- MTA-STS record (mode from config) ---
    mta_sts_host = f"_mta-sts.{domain_name}"
    raw_mta_sts = dns_cfg.get("raw_mta_sts")
    if raw_mta_sts:
        mta_sts_expected = str(raw_mta_sts)
        mta_sts_is_raw = True
    else:
        mta_sts_expected = "v=STSv1; id=<timestamp>"
        mta_sts_is_raw = False
    mta_sts_records = await _resolve_txt(mta_sts_host)
    mta_sts_current: str | None = None
    for r in mta_sts_records:
        if "STSv1" in r:
            mta_sts_current = r
            break
    if mta_sts_current is None:
        mta_sts_status = DnsRecordStatus.MISSING
    elif mta_sts_current.startswith("v=STSv1"):
        mta_sts_status = DnsRecordStatus.OK
    else:
        mta_sts_status = DnsRecordStatus.MISCONFIGURED
    entries.append(
        DnsRecordEntry(
            type="TXT",
            host=mta_sts_host,
            expected=mta_sts_expected,
            current=mta_sts_current,
            status=mta_sts_status,
            raw_override=mta_sts_is_raw,
        )
    )

    # --- TLS-RPT record (configurable rua) ---
    tls_rpt_host = f"_smtp._tls.{domain_name}"
    raw_tls_rpt = dns_cfg.get("raw_tls_rpt")
    if raw_tls_rpt:
        tls_rpt_expected = str(raw_tls_rpt)
        tls_rpt_is_raw = True
    else:
        tls_rpt_rua = dns_cfg.get("tls_rpt_rua") or f"postmaster@{domain_name}"
        # Derive from postmaster routing if configured
        if domain.postmaster_mailbox_id is not None and domain.postmaster_mailbox:
            pm_addr = domain.postmaster_mailbox.address
            if pm_addr and not dns_cfg.get("tls_rpt_rua"):
                tls_rpt_rua = pm_addr
        tls_rpt_expected = f"v=TLSRPTv1; rua=mailto:{tls_rpt_rua}"
        tls_rpt_is_raw = False
    tls_rpt_records = await _resolve_txt(tls_rpt_host)
    tls_rpt_current: str | None = None
    for r in tls_rpt_records:
        if "TLSRPTv1" in r:
            tls_rpt_current = r
            break
    if tls_rpt_current is None:
        tls_rpt_status = DnsRecordStatus.MISSING
    elif tls_rpt_current.startswith("v=TLSRPTv1") and "rua=" in tls_rpt_current:
        tls_rpt_status = DnsRecordStatus.OK
    elif tls_rpt_current.startswith("v=TLSRPTv1"):
        tls_rpt_status = DnsRecordStatus.MISMATCH
    else:
        tls_rpt_status = DnsRecordStatus.MISCONFIGURED
    entries.append(
        DnsRecordEntry(
            type="TXT",
            host=tls_rpt_host,
            expected=tls_rpt_expected,
            current=tls_rpt_current,
            status=tls_rpt_status,
            raw_override=tls_rpt_is_raw,
        )
    )

    return entries


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("", response_model=DomainResponse, status_code=201)
async def register_domain(
    body: DomainCreate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Domain:
    """Register a new managed domain.

    Returns 409 if the domain already exists.
    """
    name = body.name.strip().lower()

    existing = await session.execute(select(Domain).where(Domain.name == name))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="Domain already registered")

    domain = Domain(name=name)
    session.add(domain)
    await session.flush()
    await session.refresh(domain)

    logger.info("Domain registered: %s", name)
    return domain


@router.get("", response_model=list[DomainResponse])
async def list_domains(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> list[Domain]:
    """List all domains (paginated)."""
    offset = (page - 1) * per_page
    result = await session.execute(
        select(Domain).order_by(Domain.name).offset(offset).limit(per_page)
    )
    return list(result.scalars().all())


@router.get("/{domain_id}", response_model=DomainResponse)
async def get_domain(
    domain_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Domain:
    """Get domain details by ID."""
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")
    return domain


@router.post("/{domain_id}/verify", response_model=DnsVerificationResult)
async def verify_dns(
    domain_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> DnsVerificationResult:
    """Run DNS verification for a domain.

    Checks MX, SPF, DKIM, DMARC, PTR, MTA-STS, and TLS-RPT records.
    Updates the domain's verification flags in the database and returns
    the check results.
    """
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")

    hostname = await _get_hostname(session)
    dkim_key = await _get_active_dkim_key(session, domain_id)
    active_selector = dkim_key.selector if dkim_key else DEFAULT_DKIM_SELECTOR
    result = await verify_domain_dns(domain.name, hostname, dkim_selector=active_selector)

    # Persist verification status
    domain.mx_verified = result.mx_verified
    domain.spf_verified = result.spf_verified
    domain.dkim_verified = result.dkim_verified
    domain.dmarc_verified = result.dmarc_verified
    domain.ptr_verified = result.ptr_verified
    domain.mta_sts_verified = result.mta_sts_verified
    domain.tls_rpt_verified = result.tls_rpt_verified
    await session.flush()

    logger.info(
        "DNS verification for %s: MX=%s SPF=%s DKIM=%s DMARC=%s PTR=%s MTA-STS=%s TLS-RPT=%s",
        domain.name,
        result.mx_verified,
        result.spf_verified,
        result.dkim_verified,
        result.dmarc_verified,
        result.ptr_verified,
        result.mta_sts_verified,
        result.tls_rpt_verified,
    )
    return result


@router.get("/{domain_id}/dns-guide", response_model=DnsGuideResponse)
async def get_dns_guide(
    domain_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> DnsGuideResponse:
    """Return a DNS record guide for a domain.

    Shows expected vs current records for MX, SPF, DKIM, DMARC,
    MTA-STS, and TLS-RPT with status indicators.
    """
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")

    records = await _build_dns_guide(domain, session)
    return DnsGuideResponse(records=records)


@router.put("/{domain_id}/catch-all", response_model=DomainResponse)
async def set_catch_all(
    domain_id: uuid.UUID,
    body: CatchAllRequest,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Domain:
    """Set the catch-all mailbox for a domain.

    The mailbox must belong to this domain and be active.
    """
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")

    mailbox = await session.get(Mailbox, body.mailbox_id)
    if mailbox is None or not mailbox.is_active:
        raise HTTPException(status_code=404, detail="Mailbox not found or inactive")

    if mailbox.domain_id != domain_id:
        raise HTTPException(
            status_code=400,
            detail="Catch-all mailbox must belong to this domain",
        )

    domain.catch_all_mailbox_id = body.mailbox_id
    await session.flush()
    await session.refresh(domain)

    logger.info("Catch-all set for %s -> %s", domain.name, mailbox.address)
    return domain


@router.delete("/{domain_id}/catch-all", response_model=DomainResponse)
async def remove_catch_all(
    domain_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> Domain:
    """Remove the catch-all mailbox from a domain."""
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")

    domain.catch_all_mailbox_id = None
    await session.flush()
    await session.refresh(domain)

    logger.info("Catch-all removed for %s", domain.name)
    return domain


@router.delete("/{domain_id}", status_code=204)
async def delete_domain(
    domain_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    """Delete a domain (soft delete: is_active=False).

    Fails with 400 if the domain still has active mailboxes.
    """
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")

    # Prevent deletion if active mailboxes exist
    result = await session.execute(
        select(Mailbox)
        .where(
            Mailbox.domain_id == domain_id,
            Mailbox.is_active.is_(True),
        )
        .limit(1)
    )
    if result.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=400,
            detail="Cannot delete domain with active mailboxes. Deactivate them first.",
        )

    domain.is_active = False
    await session.flush()

    logger.info("Domain deactivated: %s", domain.name)


# ---------------------------------------------------------------------------
# Domain routing routes
# ---------------------------------------------------------------------------


@router.get("/{domain_id}/routing", response_model=DomainRoutingResponse)
async def get_routing(
    domain_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> DomainRoutingResponse:
    """Get domain routing configuration with resolved mailbox addresses."""
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")

    async def _resolve_address(mailbox_id: uuid.UUID | None) -> str | None:
        if mailbox_id is None:
            return None
        mb = await session.get(Mailbox, mailbox_id)
        return mb.address if mb is not None else None

    return DomainRoutingResponse(
        postmaster_mailbox_id=domain.postmaster_mailbox_id,
        postmaster_address=await _resolve_address(domain.postmaster_mailbox_id),
        abuse_mailbox_id=domain.abuse_mailbox_id,
        abuse_address=await _resolve_address(domain.abuse_mailbox_id),
        catch_all_mailbox_id=domain.catch_all_mailbox_id,
        catch_all_address=await _resolve_address(domain.catch_all_mailbox_id),
    )


@router.put("/{domain_id}/routing", response_model=DomainRoutingResponse)
async def update_routing(
    domain_id: uuid.UUID,
    body: DomainRoutingUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> DomainRoutingResponse:
    """Set postmaster, abuse, and catch-all routing targets atomically.

    Each mailbox must belong to this domain and be active.
    """
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")

    async def _validate_mailbox(mailbox_id: uuid.UUID | None, label: str) -> str | None:
        if mailbox_id is None:
            return None
        mb = await session.get(Mailbox, mailbox_id)
        if mb is None or not mb.is_active:
            raise HTTPException(
                status_code=400,
                detail=f"{label} mailbox not found or inactive",
            )
        if mb.domain_id != domain_id:
            raise HTTPException(
                status_code=400,
                detail=f"{label} mailbox must belong to this domain",
            )
        return mb.address

    pm_addr = await _validate_mailbox(body.postmaster_mailbox_id, "Postmaster")
    abuse_addr = await _validate_mailbox(body.abuse_mailbox_id, "Abuse")
    ca_addr = await _validate_mailbox(body.catch_all_mailbox_id, "Catch-all")

    domain.postmaster_mailbox_id = body.postmaster_mailbox_id
    domain.abuse_mailbox_id = body.abuse_mailbox_id
    domain.catch_all_mailbox_id = body.catch_all_mailbox_id
    await session.flush()

    logger.info(
        "Routing updated for %s: postmaster=%s abuse=%s catch_all=%s",
        domain.name,
        pm_addr,
        abuse_addr,
        ca_addr,
    )

    return DomainRoutingResponse(
        postmaster_mailbox_id=body.postmaster_mailbox_id,
        postmaster_address=pm_addr,
        abuse_mailbox_id=body.abuse_mailbox_id,
        abuse_address=abuse_addr,
        catch_all_mailbox_id=body.catch_all_mailbox_id,
        catch_all_address=ca_addr,
    )


# ---------------------------------------------------------------------------
# Per-domain DNS override routes
# ---------------------------------------------------------------------------


@router.get("/{domain_id}/dns-overrides", response_model=DomainDnsOverrideResponse)
async def get_dns_overrides(
    domain_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> DomainDnsOverride:
    """Get per-domain DNS configuration overrides.

    Returns 404 if no overrides have been configured for this domain.
    """
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")

    override = await _get_domain_dns_override(session, domain_id)
    if override is None:
        raise HTTPException(status_code=404, detail="No DNS overrides for this domain")

    return override


@router.put("/{domain_id}/dns-overrides", response_model=DomainDnsOverrideResponse)
async def upsert_dns_overrides(
    domain_id: uuid.UUID,
    body: DomainDnsOverrideCreate,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> DomainDnsOverride:
    """Create or update per-domain DNS configuration overrides.

    Uses PUT semantics: the entire override row is replaced.
    Fields set to ``null`` will fall back to global defaults.
    """
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")

    override = await _get_domain_dns_override(session, domain_id)
    if override is None:
        override = DomainDnsOverride(domain_id=domain_id)
        session.add(override)

    # Apply all fields from the request body
    override.dkim_record_type = body.dkim_record_type
    override.dkim_cname_target = body.dkim_cname_target
    override.spf_extra_includes = body.spf_extra_includes
    override.dmarc_policy = body.dmarc_policy
    override.dmarc_sp = body.dmarc_sp
    override.dmarc_pct = body.dmarc_pct
    override.dmarc_rua = body.dmarc_rua
    override.dmarc_ruf = body.dmarc_ruf
    override.dmarc_adkim = body.dmarc_adkim
    override.dmarc_aspf = body.dmarc_aspf
    override.dmarc_fo = body.dmarc_fo
    override.dmarc_rf = body.dmarc_rf
    override.dmarc_ri = body.dmarc_ri
    override.mta_sts_mode = body.mta_sts_mode
    override.tls_rpt_rua = body.tls_rpt_rua
    override.raw_spf = body.raw_spf
    override.raw_dkim = body.raw_dkim
    override.raw_dmarc = body.raw_dmarc
    override.raw_mta_sts = body.raw_mta_sts
    override.raw_tls_rpt = body.raw_tls_rpt
    override.use_global_defaults = body.use_global_defaults

    await session.flush()
    await session.refresh(override)

    logger.info("DNS overrides updated for domain %s", domain.name)
    return override


@router.delete("/{domain_id}/dns-overrides", status_code=204)
async def delete_dns_overrides(
    domain_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: dict[str, Any] = Depends(require_dashboard_access),
) -> None:
    """Delete per-domain DNS overrides, reverting to global defaults."""
    domain = await session.get(Domain, domain_id)
    if domain is None:
        raise HTTPException(status_code=404, detail="Domain not found")

    override = await _get_domain_dns_override(session, domain_id)
    if override is None:
        raise HTTPException(status_code=404, detail="No DNS overrides for this domain")

    await session.delete(override)
    await session.flush()

    logger.info("DNS overrides deleted for domain %s", domain.name)
