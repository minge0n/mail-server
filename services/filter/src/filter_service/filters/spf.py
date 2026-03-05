"""SPF (Sender Policy Framework) filter — RFC 7208.

Evaluates the connecting client's IP against the SPF record published in
DNS for the envelope sender's domain (or HELO identity as fallback).

Key implementation details:
- Mechanisms: ip4, ip6, include, a, mx, ptr (deprecated), exists, all
- Qualifiers: + (pass), - (fail), ~ (softfail), ? (neutral)
- DNS lookup limit: 10 (include, a, mx, ptr, exists, redirect counted)
- Void lookup limit: 2 (NXDOMAIN or empty responses)
- redirect= modifier replaces the entire SPF record when no match
- HELO identity fallback when MAIL FROM is <>
"""

import contextlib
import ipaddress
import logging

import dns.asyncresolver
import dns.exception
import dns.rdatatype
import dns.reversename

from filter_service.pipeline import FilterAction, FilterContext, FilterResult, IncomingMessage

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Score mapping (RFC 7208 result → numeric score)
# ---------------------------------------------------------------------------

_SCORE_MAP: dict[str, float] = {
    "pass": -1.0,
    "fail": 3.0,
    "softfail": 1.5,
    "neutral": 0.0,
    "none": 0.0,
    "temperror": 0.0,
    "permerror": 1.0,
}

# Maximum DNS-querying mechanism lookups per evaluation (RFC 7208 §4.6.4)
_MAX_DNS_LOOKUPS = 10
# Maximum void lookups (NXDOMAIN / empty) before permerror
_MAX_VOID_LOOKUPS = 2


# ---------------------------------------------------------------------------
# SPF Filter class
# ---------------------------------------------------------------------------


class SpfFilter:
    """SPF verification filter implementing the SpamFilter protocol."""

    name: str = "spf"
    weight: float = 1.0

    async def initialize(self) -> None:
        """No initialisation required for SPF."""

    async def shutdown(self) -> None:
        """No shutdown required for SPF."""

    async def evaluate(self, message: IncomingMessage, context: FilterContext) -> FilterResult:
        """Evaluate the sender's IP against the SPF record.

        Uses the envelope sender domain; falls back to HELO identity
        when MAIL FROM is ``<>`` (bounce messages, RFC 7208 §2.4).
        """
        sender_ip = context.sender_ip
        if not sender_ip:
            return FilterResult(
                score=0.0,
                action=FilterAction.CONTINUE,
                reason="No sender IP — SPF skipped",
            )

        # Determine identity domain
        domain = context.sender_domain
        identity = message.sender
        if not domain or message.sender in ("", "<>"):
            # HELO fallback
            domain = context.helo_domain
            identity = context.helo_domain

        if not domain:
            return FilterResult(
                score=_SCORE_MAP["none"],
                action=FilterAction.CONTINUE,
                reason="No domain for SPF check",
                headers={"Received-SPF": "none (no domain)"},
            )

        try:
            ip = ipaddress.ip_address(sender_ip)
        except ValueError:
            return FilterResult(
                score=_SCORE_MAP["permerror"],
                action=FilterAction.CONTINUE,
                reason=f"Invalid sender IP: {sender_ip}",
                headers={"Received-SPF": f"permerror (invalid IP {sender_ip})"},
            )

        # Run the SPF check
        state = _SpfState()
        result = await _check_host(ip, domain, state)
        score = _SCORE_MAP.get(result, 0.0)

        header_value = f"{result} (domain of {identity})"

        return FilterResult(
            score=score,
            action=FilterAction.CONTINUE,
            reason=f"SPF {result} for {domain}",
            details={"spf_result": result, "domain": domain, "ip": sender_ip},
            headers={"Received-SPF": header_value},
        )


# ---------------------------------------------------------------------------
# Internal SPF evaluation engine
# ---------------------------------------------------------------------------


class _SpfState:
    """Mutable state shared across recursive SPF evaluations."""

    def __init__(self) -> None:
        self.dns_lookups: int = 0
        self.void_lookups: int = 0

    def count_dns_lookup(self) -> str | None:
        """Increment the DNS lookup counter. Return 'permerror' if exceeded."""
        self.dns_lookups += 1
        if self.dns_lookups > _MAX_DNS_LOOKUPS:
            return "permerror"
        return None

    def count_void_lookup(self) -> str | None:
        """Increment the void lookup counter. Return 'permerror' if exceeded."""
        self.void_lookups += 1
        if self.void_lookups > _MAX_VOID_LOOKUPS:
            return "permerror"
        return None


async def _check_host(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
    domain: str,
    state: _SpfState,
) -> str:
    """Core SPF check_host() implementation (RFC 7208 §4).

    Returns one of: pass, fail, softfail, neutral, none, temperror, permerror.
    """
    # Fetch SPF record
    try:
        record = await _get_spf_record(domain, state)
    except _SpfTempError:
        return "temperror"
    except _SpfPermError:
        return "permerror"

    if record is None:
        return "none"

    # Parse the record
    terms = record.split()
    if not terms or not terms[0].lower().startswith("v=spf1"):
        return "none"

    redirect_domain: str | None = None
    matched = False

    for term in terms[1:]:
        term_lower = term.lower()

        # --- Modifiers ---
        if term_lower.startswith("redirect="):
            redirect_domain = term[len("redirect=") :]
            continue

        if term_lower.startswith("exp="):
            # Explanation modifier — informational only
            continue

        # --- Parse qualifier + mechanism ---
        qualifier, mechanism = _parse_qualifier(term_lower)

        result = await _evaluate_mechanism(ip, domain, mechanism, state)
        if result is None:
            continue  # No match
        if result == "match":
            matched = True
            return _qualifier_result(qualifier)
        if result in ("temperror", "permerror"):
            return result

    # No mechanism matched — check redirect
    if not matched and redirect_domain:
        err = state.count_dns_lookup()
        if err:
            return err
        return await _check_host(ip, redirect_domain, state)

    # Default result when no mechanism matched and no redirect
    return "neutral"


async def _evaluate_mechanism(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
    domain: str,
    mechanism: str,
    state: _SpfState,
) -> str | None:
    """Evaluate a single SPF mechanism.

    Returns:
        "match" if the mechanism matches the IP.
        None if it doesn't match.
        "temperror" or "permerror" on errors.
    """
    # --- all ---
    if mechanism == "all":
        return "match"

    # --- ip4:network ---
    if mechanism.startswith("ip4:"):
        network_str = mechanism[4:]
        try:
            if "/" not in network_str:
                network_str += "/32"
            network = ipaddress.IPv4Network(network_str, strict=False)
            if isinstance(ip, ipaddress.IPv4Address) and ip in network:
                return "match"
        except ValueError:
            pass
        return None

    # --- ip6:network ---
    if mechanism.startswith("ip6:"):
        network_str = mechanism[4:]
        try:
            if "/" not in network_str:
                network_str += "/128"
            network = ipaddress.IPv6Network(network_str, strict=False)
            if isinstance(ip, ipaddress.IPv6Address) and ip in network:
                return "match"
        except ValueError:
            pass
        return None

    # --- a[:domain][/prefix] ---
    if mechanism == "a" or mechanism.startswith("a:") or mechanism.startswith("a/"):
        err = state.count_dns_lookup()
        if err:
            return err
        target_domain, prefix4, prefix6 = _parse_domain_cidr(mechanism[1:], domain)
        return await _check_a(ip, target_domain, prefix4, prefix6, state)

    # --- mx[:domain][/prefix] ---
    if mechanism == "mx" or mechanism.startswith("mx:") or mechanism.startswith("mx/"):
        err = state.count_dns_lookup()
        if err:
            return err
        target_domain, prefix4, prefix6 = _parse_domain_cidr(mechanism[2:], domain)
        return await _check_mx(ip, target_domain, prefix4, prefix6, state)

    # --- include:domain ---
    if mechanism.startswith("include:"):
        err = state.count_dns_lookup()
        if err:
            return err
        include_domain = mechanism[8:]
        include_result = await _check_host(ip, include_domain, state)
        if include_result == "pass":
            return "match"
        if include_result in ("temperror", "permerror"):
            return include_result
        # fail, softfail, neutral, none → no match for include
        return None

    # --- ptr[:domain] (deprecated but must parse) ---
    if mechanism == "ptr" or mechanism.startswith("ptr:"):
        err = state.count_dns_lookup()
        if err:
            return err
        target_domain = mechanism[4:] if mechanism.startswith("ptr:") else domain
        return await _check_ptr(ip, target_domain, state)

    # --- exists:domain ---
    if mechanism.startswith("exists:"):
        err = state.count_dns_lookup()
        if err:
            return err
        exists_domain = mechanism[7:]
        try:
            await dns.asyncresolver.resolve(exists_domain, "A")
            return "match"
        except dns.asyncresolver.NXDOMAIN:
            void_err = state.count_void_lookup()
            if void_err:
                return void_err
            return None
        except dns.asyncresolver.NoAnswer:
            void_err = state.count_void_lookup()
            if void_err:
                return void_err
            return None
        except dns.exception.DNSException:
            return "temperror"

    return None


# ---------------------------------------------------------------------------
# DNS helpers
# ---------------------------------------------------------------------------


async def _get_spf_record(domain: str, state: _SpfState) -> str | None:
    """Fetch the SPF TXT record for *domain*.

    Returns the SPF record string, or None if no SPF record exists.
    Raises _SpfTempError on transient DNS failures.
    """
    try:
        answers = await dns.asyncresolver.resolve(domain, "TXT")
    except dns.asyncresolver.NXDOMAIN as err:
        void_err = state.count_void_lookup()
        if void_err:
            raise _SpfPermError("Void lookup limit exceeded") from err
        return None
    except dns.asyncresolver.NoAnswer:
        return None
    except dns.exception.DNSException as err:
        raise _SpfTempError(f"DNS error looking up TXT for {domain}") from err

    spf_records: list[str] = []
    for rdata in answers:
        txt = b"".join(rdata.strings).decode("ascii", errors="replace")
        if txt.lower().startswith("v=spf1"):
            spf_records.append(txt)

    if len(spf_records) == 0:
        return None
    if len(spf_records) > 1:
        # Multiple SPF records → permerror (RFC 7208 §4.5)
        raise _SpfPermError(f"Multiple SPF records for {domain}")

    return spf_records[0]


async def _check_a(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
    domain: str,
    prefix4: int,
    prefix6: int,
    state: _SpfState,
) -> str | None:
    """Check the ``a`` mechanism against *domain*'s A/AAAA records."""
    rdtype = "A" if isinstance(ip, ipaddress.IPv4Address) else "AAAA"
    prefix = prefix4 if isinstance(ip, ipaddress.IPv4Address) else prefix6
    try:
        answers = await dns.asyncresolver.resolve(domain, rdtype)
    except dns.asyncresolver.NXDOMAIN:
        void_err = state.count_void_lookup()
        if void_err:
            return void_err
        return None
    except dns.asyncresolver.NoAnswer:
        return None
    except dns.exception.DNSException:
        return "temperror"

    for rdata in answers:
        addr = ipaddress.ip_address(rdata.to_text())
        if isinstance(addr, ipaddress.IPv4Address):
            net = ipaddress.IPv4Network(f"{addr}/{prefix}", strict=False)
        else:
            net = ipaddress.IPv6Network(f"{addr}/{prefix}", strict=False)
        if ip in net:
            return "match"
    return None


async def _check_mx(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
    domain: str,
    prefix4: int,
    prefix6: int,
    state: _SpfState,
) -> str | None:
    """Check the ``mx`` mechanism against *domain*'s MX records' addresses."""
    try:
        mx_answers = await dns.asyncresolver.resolve(domain, "MX")
    except dns.asyncresolver.NXDOMAIN:
        void_err = state.count_void_lookup()
        if void_err:
            return void_err
        return None
    except dns.asyncresolver.NoAnswer:
        return None
    except dns.exception.DNSException:
        return "temperror"

    for mx_rdata in mx_answers:
        mx_host = str(mx_rdata.exchange).rstrip(".")
        result = await _check_a(ip, mx_host, prefix4, prefix6, state)
        if result == "match":
            return "match"
        if result in ("temperror", "permerror"):
            return result
    return None


async def _check_ptr(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
    domain: str,
    state: _SpfState,
) -> str | None:
    """Check the ``ptr`` mechanism (deprecated, RFC 7208 §5.5)."""
    try:
        rev_name = dns.reversename.from_address(str(ip))
        answers = await dns.asyncresolver.resolve(rev_name, "PTR")
    except dns.exception.DNSException:
        return None  # Treat failures as no match

    for rdata in answers:
        ptr_name = str(rdata.target).rstrip(".").lower()
        # Validated domain name: must end with the target domain
        if ptr_name == domain.lower() or ptr_name.endswith("." + domain.lower()):
            # Confirm forward lookup
            rdtype = "A" if isinstance(ip, ipaddress.IPv4Address) else "AAAA"
            try:
                fwd = await dns.asyncresolver.resolve(ptr_name, rdtype)
                for fwd_rdata in fwd:
                    if ipaddress.ip_address(fwd_rdata.to_text()) == ip:
                        return "match"
            except dns.exception.DNSException:
                continue
    return None


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _parse_qualifier(term: str) -> tuple[str, str]:
    """Split a qualifier prefix from a mechanism term.

    Returns (qualifier, mechanism) where qualifier is one of +, -, ~, ?.
    Default qualifier is '+' (pass).
    """
    if term and term[0] in ("+", "-", "~", "?"):
        return term[0], term[1:]
    return "+", term


def _qualifier_result(qualifier: str) -> str:
    """Map a qualifier character to its SPF result string."""
    match qualifier:
        case "+":
            return "pass"
        case "-":
            return "fail"
        case "~":
            return "softfail"
        case "?":
            return "neutral"
        case _:
            return "neutral"


def _parse_domain_cidr(suffix: str, default_domain: str) -> tuple[str, int, int]:
    """Parse the optional ``[:domain][/prefix4[//prefix6]]`` from a/mx mechanisms.

    Returns (domain, ipv4_prefix_len, ipv6_prefix_len).
    """
    domain = default_domain
    prefix4 = 32
    prefix6 = 128

    if not suffix:
        return domain, prefix4, prefix6

    # Remove leading ':' if present
    if suffix.startswith(":"):
        suffix = suffix[1:]

    # Handle //prefix6
    if "//" in suffix:
        parts = suffix.split("//", 1)
        suffix = parts[0]
        with contextlib.suppress(ValueError, IndexError):
            prefix6 = int(parts[1])

    # Handle /prefix4
    if "/" in suffix:
        parts = suffix.split("/", 1)
        suffix = parts[0]
        with contextlib.suppress(ValueError, IndexError):
            prefix4 = int(parts[1])

    if suffix:
        domain = suffix

    return domain, prefix4, prefix6


# ---------------------------------------------------------------------------
# Exception types (internal)
# ---------------------------------------------------------------------------


class _SpfTempError(Exception):
    """Transient DNS error during SPF evaluation."""


class _SpfPermError(Exception):
    """Permanent SPF evaluation error (syntax, multiple records, etc.)."""
