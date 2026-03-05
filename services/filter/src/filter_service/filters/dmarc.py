"""DMARC (Domain-based Message Authentication, Reporting & Conformance) filter — RFC 7489.

Combines SPF and DKIM results with alignment checks to determine whether the
message passes DMARC.  Policy enforcement maps p=none / p=quarantine / p=reject
to scores or pipeline actions.

Key implementation details:
- Organizational Domain algorithm using publicsuffix2 (or fallback inline).
- DMARC record lookup with subdomain fallback.
- SPF and DKIM alignment (relaxed/strict).
- pct= percentage sampling.
- Strips pre-existing Authentication-Results from own domain.
"""

import logging
import random
import re
from typing import Any

import dns.asyncresolver
import dns.exception

from filter_service.pipeline import FilterAction, FilterContext, FilterResult, IncomingMessage

logger = logging.getLogger(__name__)

# Attempt to use publicsuffix2; fall back to a naive splitter.
try:
    import publicsuffix2  # type: ignore[import-untyped]

    _PSL = publicsuffix2.PublicSuffixList()

    def _get_org_domain(domain: str) -> str:
        """Return the Organizational Domain via the Public Suffix List."""
        result = _PSL.get_sld(domain.lower())
        return result if result else domain.lower()

except ImportError:
    logger.warning(
        "publicsuffix2 not installed — using naive Org Domain fallback. "
        "Install publicsuffix2 for correct PSL handling."
    )

    def _get_org_domain(domain: str) -> str:  # type: ignore[misc]
        """Naive fallback: assume the last two labels form the Org Domain."""
        parts = domain.lower().rstrip(".").split(".")
        if len(parts) <= 2:
            return domain.lower()
        return ".".join(parts[-2:])


class DmarcFilter:
    """DMARC verification filter implementing the SpamFilter protocol."""

    name: str = "dmarc"
    weight: float = 1.5

    async def initialize(self) -> None:
        """No initialisation required."""

    async def shutdown(self) -> None:
        """No shutdown required."""

    async def evaluate(self, message: IncomingMessage, context: FilterContext) -> FilterResult:
        """Evaluate DMARC alignment from prior SPF / DKIM results."""
        # --- Extract RFC 5322 From domain ---
        from_header = message.headers.get("From", "")
        from_domain = _extract_from_domain(from_header)
        if not from_domain:
            return FilterResult(
                score=0.0,
                action=FilterAction.CONTINUE,
                reason="No From domain — DMARC skipped",
                details={"dmarc_result": "none"},
            )

        from_org = _get_org_domain(from_domain)

        # --- Fetch DMARC record ---
        dmarc_record, record_domain = await _fetch_dmarc_record(from_domain, from_org)
        if dmarc_record is None:
            return FilterResult(
                score=0.0,
                action=FilterAction.CONTINUE,
                reason="No DMARC record found",
                details={"dmarc_result": "none", "from_domain": from_domain},
            )

        tags = _parse_dmarc_tags(dmarc_record)

        # --- Determine alignment mode ---
        aspf = tags.get("aspf", "r")  # relaxed by default
        adkim = tags.get("adkim", "r")  # relaxed by default

        # --- Check SPF alignment ---
        spf_pass, spf_aligned = _check_spf_alignment(context, from_domain, from_org, aspf)

        # --- Check DKIM alignment ---
        dkim_pass, dkim_aligned = _check_dkim_alignment(context, from_domain, from_org, adkim)

        # --- DMARC passes if EITHER SPF or DKIM passes AND is aligned ---
        dmarc_pass = (spf_pass and spf_aligned) or (dkim_pass and dkim_aligned)

        # --- Determine policy ---
        policy_tag = tags.get("p", "none")
        sp_tag = tags.get("sp")
        pct = _parse_pct(tags.get("pct", "100"))

        # Use subdomain policy (sp=) when From domain is a subdomain of the
        # Org Domain and the DMARC record was found at the Org Domain level
        effective_policy = policy_tag
        if (
            sp_tag is not None
            and from_domain.lower() != record_domain.lower()
            and from_domain.lower().endswith("." + record_domain.lower())
        ):
            effective_policy = sp_tag

        # --- Build Authentication-Results value ---
        auth_result_value = _build_auth_results(context, dmarc_pass, from_domain, effective_policy)

        if dmarc_pass:
            return FilterResult(
                score=-0.5,
                action=FilterAction.CONTINUE,
                reason=f"DMARC pass for {from_domain}",
                details={
                    "dmarc_result": "pass",
                    "from_domain": from_domain,
                    "policy": effective_policy,
                    "spf_aligned": spf_aligned,
                    "dkim_aligned": dkim_aligned,
                },
                headers={"Authentication-Results": auth_result_value},
            )

        # --- DMARC failed — apply policy ---
        score, action = _apply_policy(effective_policy, pct)

        return FilterResult(
            score=score,
            action=action,
            reason=f"DMARC fail for {from_domain} (policy={effective_policy})",
            details={
                "dmarc_result": "fail",
                "from_domain": from_domain,
                "policy": effective_policy,
                "spf_pass": spf_pass,
                "spf_aligned": spf_aligned,
                "dkim_pass": dkim_pass,
                "dkim_aligned": dkim_aligned,
                "pct": pct,
            },
            headers={"Authentication-Results": auth_result_value},
        )


# ---------------------------------------------------------------------------
# DMARC record fetching
# ---------------------------------------------------------------------------


async def _fetch_dmarc_record(from_domain: str, org_domain: str) -> tuple[str | None, str]:
    """Fetch the DMARC TXT record with subdomain fallback.

    Lookup order:
    1. ``_dmarc.<from_domain>``
    2. ``_dmarc.<org_domain>`` (if from_domain != org_domain)

    Returns:
        A tuple of (record_text, domain_where_found) or (None, "").
    """
    record = await _query_dmarc_txt(f"_dmarc.{from_domain}")
    if record is not None:
        return record, from_domain

    if from_domain.lower() != org_domain.lower():
        record = await _query_dmarc_txt(f"_dmarc.{org_domain}")
        if record is not None:
            return record, org_domain

    return None, ""


async def _query_dmarc_txt(qname: str) -> str | None:
    """Query a single DMARC TXT record."""
    try:
        answers = await dns.asyncresolver.resolve(qname, "TXT")
    except (dns.asyncresolver.NXDOMAIN, dns.asyncresolver.NoAnswer):
        return None
    except dns.exception.DNSException:
        return None

    for rdata in answers:
        txt = b"".join(rdata.strings).decode("ascii", errors="replace")
        if txt.lower().startswith("v=dmarc1"):
            return txt

    return None


# ---------------------------------------------------------------------------
# Tag parsing
# ---------------------------------------------------------------------------


def _parse_dmarc_tags(record: str) -> dict[str, str]:
    """Parse a DMARC record into tag→value dict."""
    tags: dict[str, str] = {}
    for pair in record.split(";"):
        pair = pair.strip()
        if "=" not in pair:
            continue
        key, _, value = pair.partition("=")
        tags[key.strip().lower()] = value.strip().lower()
    return tags


def _parse_pct(pct_str: str) -> int:
    """Parse the ``pct=`` tag value (0-100)."""
    try:
        pct = int(pct_str)
        return max(0, min(100, pct))
    except ValueError:
        return 100


# ---------------------------------------------------------------------------
# Alignment checks
# ---------------------------------------------------------------------------


def _check_spf_alignment(
    context: FilterContext,
    from_domain: str,
    from_org: str,
    aspf: str,
) -> tuple[bool, bool]:
    """Check SPF pass and alignment against the From domain.

    Returns (spf_passed, spf_aligned).
    """
    spf_result = _find_previous_result(context, "spf")
    if spf_result is None:
        return False, False

    spf_passed = spf_result.get("spf_result") == "pass"
    envelope_domain = context.sender_domain

    if not spf_passed or not envelope_domain:
        return spf_passed, False

    if aspf == "s":
        # Strict: exact domain match
        aligned = envelope_domain.lower() == from_domain.lower()
    else:
        # Relaxed: Org Domain match
        envelope_org = _get_org_domain(envelope_domain)
        aligned = envelope_org == from_org

    return spf_passed, aligned


def _check_dkim_alignment(
    context: FilterContext,
    from_domain: str,
    from_org: str,
    adkim: str,
) -> tuple[bool, bool]:
    """Check DKIM pass and alignment against the From domain.

    Returns (dkim_passed, dkim_aligned).
    """
    dkim_result = _find_previous_result(context, "dkim")
    if dkim_result is None:
        return False, False

    dkim_passed = dkim_result.get("dkim_result") == "pass"
    if not dkim_passed:
        return False, False

    # Extract DKIM d= domain from the details
    verifications = dkim_result.get("verifications", [])
    for v in verifications:
        tags = v.get("tags", {})
        dkim_domain = tags.get("d", "")
        if not dkim_domain:
            continue

        if adkim == "s":
            if dkim_domain.lower() == from_domain.lower():
                return True, True
        else:
            dkim_org = _get_org_domain(dkim_domain)
            if dkim_org == from_org:
                return True, True

    return True, False


def _find_previous_result(context: FilterContext, filter_name: str) -> dict[str, Any] | None:
    """Find a previous filter's details by name."""
    for name, result in context.previous_results:
        if name == filter_name:
            return result.details
    return None


# ---------------------------------------------------------------------------
# Policy application
# ---------------------------------------------------------------------------


def _apply_policy(policy: str, pct: int) -> tuple[float, FilterAction]:
    """Map a DMARC policy to a score and action, respecting pct=.

    Args:
        policy: The effective policy (none, quarantine, reject).
        pct: Percentage of failing messages the policy applies to.

    Returns:
        (score, FilterAction).
    """
    # pct= sampling: roll a random number to decide if policy applies
    apply_full_policy = random.randint(1, 100) <= pct

    match policy:
        case "reject":
            if apply_full_policy:
                return 0.0, FilterAction.REJECT
            else:
                # pct% not met → treat as quarantine
                return 2.0, FilterAction.CONTINUE
        case "quarantine":
            if apply_full_policy:
                return 2.0, FilterAction.CONTINUE
            else:
                # pct% not met → treat as none
                return 0.5, FilterAction.CONTINUE
        case _:
            # p=none (monitoring)
            return 0.5, FilterAction.CONTINUE


# ---------------------------------------------------------------------------
# Authentication-Results header
# ---------------------------------------------------------------------------


def _build_auth_results(
    context: FilterContext,
    dmarc_pass: bool,
    from_domain: str,
    policy: str,
) -> str:
    """Build the DMARC portion of the Authentication-Results header."""
    hostname = context.config.get("hostname", "localhost")
    result_str = "pass" if dmarc_pass else "fail"
    return f"{hostname}; dmarc={result_str} (p={policy}) header.from={from_domain}"


# ---------------------------------------------------------------------------
# Header stripping
# ---------------------------------------------------------------------------


def strip_own_auth_results(raw: bytes, own_domain: str) -> bytes:
    """Remove pre-existing Authentication-Results headers claiming our domain.

    This prevents external senders from spoofing auth results.  Called
    before the filter pipeline adds its own header.
    """
    # Simple line-based approach: remove lines that start with
    # Authentication-Results: <our_domain>
    lines = raw.split(b"\n")
    filtered: list[bytes] = []
    skip = False

    for line in lines:
        decoded = line.decode("ascii", errors="replace")
        if re.match(
            rf"^Authentication-Results:\s*{re.escape(own_domain)}",
            decoded,
            re.IGNORECASE,
        ):
            skip = True
            continue
        if skip:
            # Continuation lines start with whitespace
            if decoded.startswith((" ", "\t")):
                continue
            else:
                skip = False
        filtered.append(line)

    return b"\n".join(filtered)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _extract_from_domain(from_header: str) -> str:
    """Extract the domain from the RFC 5322 From header.

    Handles formats like ``"Name <user@domain>"`` and ``"user@domain"``.
    """
    # Try angle bracket format first
    match = re.search(r"<([^>]+)>", from_header)
    addr = match.group(1) if match else from_header.strip()

    if "@" in addr:
        return addr.rsplit("@", 1)[1].strip().lower()
    return ""
