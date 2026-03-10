"""ARC (Authenticated Received Chain) verification filter — RFC 8617.

Validates ARC header chains on inbound messages.  A valid ARC chain can
offset SPF/DKIM failures caused by legitimate forwarding (score −1.0).

Key implementation details:
- Parses ARC-Authentication-Results (AAR), ARC-Message-Signature (AMS),
  and ARC-Seal (AS) header sets keyed by instance number ``i=N``.
- Chain validation: continuous 1..N instances, correct ``cv`` progression,
  no more than 50 sets, AMS signature verified (DKIM-like), all ARC-Seals
  verified in reverse order.
- Uses ``cryptography`` for RSA-SHA256 verification and
  ``dns.asyncresolver`` for public-key lookups.
"""

import base64
import hashlib
import logging
import re
from dataclasses import dataclass
from typing import Any

import dns.asyncresolver
import dns.exception

from filter_service.pipeline import FilterAction, FilterContext, FilterResult, IncomingMessage

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Score constants
# ---------------------------------------------------------------------------

_SCORE_PASS = -1.0
_SCORE_FAIL = 0.5
_SCORE_NONE = 0.0

# RFC 8617 §5.2 — maximum number of ARC Sets
_MAX_ARC_SETS = 50


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass
class ArcSet:
    """One complete ARC header set (AAR + AMS + AS) for a given instance."""

    instance: int
    aar_value: str  # ARC-Authentication-Results header value
    ams_value: str  # ARC-Message-Signature header value
    as_value: str  # ARC-Seal header value
    ams_tags: dict[str, str]
    as_tags: dict[str, str]


# ---------------------------------------------------------------------------
# ARC Filter class
# ---------------------------------------------------------------------------


class ArcFilter:
    """ARC chain verification filter implementing the SpamFilter protocol."""

    name: str = "arc"
    weight: float = 0.5

    async def initialize(self) -> None:
        """No initialisation required for ARC."""

    async def shutdown(self) -> None:
        """No shutdown required for ARC."""

    async def evaluate(self, message: IncomingMessage, context: FilterContext) -> FilterResult:
        """Evaluate the ARC chain attached to the message.

        Scoring:
        - Valid chain (cv=pass or single set with cv=none): −1.0
        - Invalid chain: +0.5
        - No ARC headers present: 0.0 (neutral)
        """
        arc_sets, parse_error = _parse_arc_sets(message)

        # No ARC headers at all → neutral
        if not arc_sets and parse_error is None:
            return FilterResult(
                score=_SCORE_NONE,
                action=FilterAction.CONTINUE,
                reason="No ARC headers present",
                details={"arc_result": "none"},
            )

        # Structural parse error → invalid
        if parse_error is not None:
            return FilterResult(
                score=_SCORE_FAIL,
                action=FilterAction.CONTINUE,
                reason=f"ARC chain invalid: {parse_error}",
                details={"arc_result": "fail", "reason": parse_error},
            )

        # Validate chain structure (cv values, continuity)
        structure_error = _validate_chain_structure(arc_sets)
        if structure_error is not None:
            return FilterResult(
                score=_SCORE_FAIL,
                action=FilterAction.CONTINUE,
                reason=f"ARC chain invalid: {structure_error}",
                details={"arc_result": "fail", "reason": structure_error},
            )

        # Verify the most recent AMS signature (DKIM-like)
        latest = arc_sets[-1]
        ams_ok = await _verify_ams(latest, message)
        if not ams_ok:
            return FilterResult(
                score=_SCORE_FAIL,
                action=FilterAction.CONTINUE,
                reason="ARC-Message-Signature verification failed",
                details={"arc_result": "fail", "reason": "ams_verification_failed"},
            )

        # Verify all ARC-Seals from N down to 1
        seals_ok = await _verify_arc_seals(arc_sets)
        if not seals_ok:
            return FilterResult(
                score=_SCORE_FAIL,
                action=FilterAction.CONTINUE,
                reason="ARC-Seal verification failed",
                details={"arc_result": "fail", "reason": "seal_verification_failed"},
            )

        return FilterResult(
            score=_SCORE_PASS,
            action=FilterAction.CONTINUE,
            reason="ARC chain valid",
            details={
                "arc_result": "pass",
                "arc_instances": len(arc_sets),
            },
        )


# ---------------------------------------------------------------------------
# Tag-value parsing (shared with DKIM)
# ---------------------------------------------------------------------------


def _parse_tag_value(value: str) -> dict[str, str]:
    """Parse a DKIM/ARC tag-value list (``k=v; k2=v2; ...``) into a dict."""
    tags: dict[str, str] = {}
    # Unfold continuation lines
    unfolded = re.sub(r"\r?\n[ \t]+", " ", value)
    for pair in unfolded.split(";"):
        pair = pair.strip()
        if "=" not in pair:
            continue
        key, _, val = pair.partition("=")
        tags[key.strip()] = val.strip()
    return tags


# ---------------------------------------------------------------------------
# ARC header set parsing
# ---------------------------------------------------------------------------


def _parse_arc_sets(
    message: IncomingMessage,
) -> tuple[list[ArcSet], str | None]:
    """Extract and validate ARC header sets from the message.

    Returns:
        A tuple of (sorted arc_sets, error_string | None).
        On structural errors the arc_sets list may be partial/empty.
    """
    aar_map: dict[int, str] = {}
    ams_map: dict[int, str] = {}
    as_map: dict[int, str] = {}

    # Collect all ARC headers
    for hdr_name, header_map in (
        ("ARC-Authentication-Results", aar_map),
        ("ARC-Message-Signature", ams_map),
        ("ARC-Seal", as_map),
    ):
        values = message.headers.get_all(hdr_name) or []
        for val in values:
            instance = _extract_instance(val)
            if instance is None:
                return [], f"Missing or invalid i= in {hdr_name}"
            if instance in header_map:
                return [], f"Duplicate instance i={instance} in {hdr_name}"
            header_map[instance] = val

    # No ARC headers at all
    if not aar_map and not ams_map and not as_map:
        return [], None

    # All three maps must have the same set of instance numbers
    all_instances = set(aar_map.keys()) | set(ams_map.keys()) | set(as_map.keys())

    if not all_instances:
        return [], None

    # Check count limit
    if len(all_instances) > _MAX_ARC_SETS:
        return [], f"Too many ARC sets ({len(all_instances)} > {_MAX_ARC_SETS})"

    # Check continuity: must be exactly 1..N
    max_i = max(all_instances)
    expected = set(range(1, max_i + 1))
    if all_instances != expected:
        return [], "Non-continuous ARC instance numbers"

    # Each instance must have exactly one of each header
    arc_sets: list[ArcSet] = []
    for i in sorted(all_instances):
        if i not in aar_map:
            return [], f"Missing ARC-Authentication-Results for i={i}"
        if i not in ams_map:
            return [], f"Missing ARC-Message-Signature for i={i}"
        if i not in as_map:
            return [], f"Missing ARC-Seal for i={i}"

        ams_tags = _parse_tag_value(ams_map[i])
        as_tags = _parse_tag_value(as_map[i])

        arc_sets.append(
            ArcSet(
                instance=i,
                aar_value=aar_map[i],
                ams_value=ams_map[i],
                as_value=as_map[i],
                ams_tags=ams_tags,
                as_tags=as_tags,
            )
        )

    return arc_sets, None


def _extract_instance(header_value: str) -> int | None:
    """Extract the ``i=N`` instance number from an ARC header value."""
    tags = _parse_tag_value(header_value)
    i_str = tags.get("i", "")
    if not i_str:
        return None
    try:
        i_val = int(i_str)
        if i_val < 1:
            return None
        return i_val
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Chain structure validation (RFC 8617 §5.2)
# ---------------------------------------------------------------------------


def _validate_chain_structure(arc_sets: list[ArcSet]) -> str | None:
    """Validate cv= values across the ARC chain.

    Rules:
    - i=1 must have cv=none
    - i>1 must have cv=pass
    - If ANY set has cv=fail, chain is invalid
    """
    for arc_set in arc_sets:
        cv = arc_set.as_tags.get("cv", "").lower()

        if cv == "fail":
            return f"ARC-Seal i={arc_set.instance} has cv=fail"

        if arc_set.instance == 1:
            if cv != "none":
                return f"ARC-Seal i=1 must have cv=none, got cv={cv}"
        else:
            if cv != "pass":
                return f"ARC-Seal i={arc_set.instance} must have cv=pass, got cv={cv}"

    return None


# ---------------------------------------------------------------------------
# AMS verification (DKIM-like)
# ---------------------------------------------------------------------------


async def _verify_ams(arc_set: ArcSet, message: IncomingMessage) -> bool:
    """Verify the ARC-Message-Signature for the most recent ARC set.

    This is essentially DKIM signature verification: canonicalize the
    signed headers + body, compute the hash, verify against the DNS
    public key.
    """
    tags = arc_set.ams_tags

    algorithm = tags.get("a", "")
    if algorithm != "rsa-sha256":
        logger.debug("AMS i=%d: unsupported algorithm %s", arc_set.instance, algorithm)
        return False

    domain = tags.get("d", "")
    selector = tags.get("s", "")
    if not domain or not selector:
        logger.debug("AMS i=%d: missing d= or s=", arc_set.instance)
        return False

    # Fetch the public key from DNS
    pubkey_b64 = await _fetch_public_key(selector, domain)
    if not pubkey_b64:
        logger.debug(
            "AMS i=%d: no public key for %s._domainkey.%s", arc_set.instance, selector, domain
        )
        return False

    # Determine canonicalization
    canon = tags.get("c", "relaxed/relaxed")
    canon_parts = canon.split("/")
    header_canon = canon_parts[0] if canon_parts else "relaxed"
    body_canon = canon_parts[1] if len(canon_parts) > 1 else "relaxed"

    # Verify body hash (bh=)
    body_hash_tag = tags.get("bh", "")
    body = _extract_body(message.raw)
    canon_body = _canonicalize_body(body, body_canon)
    computed_bh = base64.b64encode(hashlib.sha256(canon_body).digest()).decode()

    if computed_bh != body_hash_tag:
        logger.debug("AMS i=%d: body hash mismatch", arc_set.instance)
        return False

    # Verify header signature (b=)
    signed_headers_tag = tags.get("h", "")
    signature_b64 = tags.get("b", "")
    if not signed_headers_tag or not signature_b64:
        logger.debug("AMS i=%d: missing h= or b=", arc_set.instance)
        return False

    header_data = _build_header_data_for_verification(
        message=message,
        signed_headers_tag=signed_headers_tag,
        header_canon=header_canon,
        sig_header_name="ARC-Message-Signature",
        sig_header_value=arc_set.ams_value,
    )

    return _verify_rsa_signature(header_data, signature_b64, pubkey_b64)


# ---------------------------------------------------------------------------
# ARC-Seal verification
# ---------------------------------------------------------------------------


async def _verify_arc_seals(arc_sets: list[ArcSet]) -> bool:
    """Verify all ARC-Seals from instance N down to 1.

    Each ARC-Seal signs over all AAR, AMS, AS headers from instance
    1 up to (and including) the current set.  Verification proceeds
    in reverse order; any failure invalidates the chain.
    """
    for idx in range(len(arc_sets) - 1, -1, -1):
        current = arc_sets[idx]
        tags = current.as_tags

        algorithm = tags.get("a", "")
        if algorithm != "rsa-sha256":
            logger.debug("AS i=%d: unsupported algorithm %s", current.instance, algorithm)
            return False

        domain = tags.get("d", "")
        selector = tags.get("s", "")
        if not domain or not selector:
            logger.debug("AS i=%d: missing d= or s=", current.instance)
            return False

        pubkey_b64 = await _fetch_public_key(selector, domain)
        if not pubkey_b64:
            logger.debug(
                "AS i=%d: no public key for %s._domainkey.%s", current.instance, selector, domain
            )
            return False

        signature_b64 = tags.get("b", "")
        if not signature_b64:
            logger.debug("AS i=%d: missing b= tag", current.instance)
            return False

        # Build the data that the ARC-Seal signs over:
        # all AAR, AMS, AS headers from instance 1..current.instance
        seal_data = _build_seal_data(arc_sets[: idx + 1])

        if not _verify_rsa_signature(seal_data, signature_b64, pubkey_b64):
            logger.debug("AS i=%d: signature verification failed", current.instance)
            return False

    return True


def _build_seal_data(arc_sets: list[ArcSet]) -> bytes:
    """Build the canonical header data that an ARC-Seal signs over.

    For each instance in order (1..N), include:
    AAR, AMS, AS — with the final AS having ``b=`` emptied (it is the
    header being verified).
    """
    parts: list[str] = []
    for i, arc_set in enumerate(arc_sets):
        is_last = i == len(arc_sets) - 1

        parts.append(_canonicalize_header_relaxed("arc-authentication-results", arc_set.aar_value))
        parts.append(_canonicalize_header_relaxed("arc-message-signature", arc_set.ams_value))

        if is_last:
            # Empty the b= tag for the seal being verified
            cleaned = re.sub(r"b=[^;]*", "b=", arc_set.as_value)
            parts.append(_canonicalize_header_relaxed("arc-seal", cleaned))
        else:
            parts.append(_canonicalize_header_relaxed("arc-seal", arc_set.as_value))

    return "\r\n".join(parts).encode()


# ---------------------------------------------------------------------------
# DNS public key fetch
# ---------------------------------------------------------------------------


async def _fetch_public_key(selector: str, domain: str) -> str | None:
    """Fetch the DKIM/ARC public key from DNS TXT at selector._domainkey.domain.

    Returns the base64-encoded p= value, or None if unavailable.
    """
    qname = f"{selector}._domainkey.{domain}"
    try:
        answers = await dns.asyncresolver.resolve(qname, "TXT")
    except (dns.asyncresolver.NXDOMAIN, dns.asyncresolver.NoAnswer):
        return None
    except dns.exception.DNSException:
        return None

    for rdata in answers:
        txt = b"".join(rdata.strings).decode("ascii", errors="replace")
        txt_tags: dict[str, str] = {}
        for pair in txt.split(";"):
            pair = pair.strip()
            if "=" not in pair:
                continue
            k, _, v = pair.partition("=")
            txt_tags[k.strip()] = v.strip()

        p_value = txt_tags.get("p", "")
        if p_value:
            return p_value

    return None


# ---------------------------------------------------------------------------
# Canonicalization helpers
# ---------------------------------------------------------------------------


def _extract_body(raw: bytes) -> bytes:
    """Extract the body portion from raw RFC 5322 message bytes."""
    for sep in (b"\r\n\r\n", b"\n\n"):
        idx = raw.find(sep)
        if idx >= 0:
            return raw[idx + len(sep) :]
    return b""


def _canonicalize_body(body: bytes, method: str) -> bytes:
    """Canonicalize message body (simple or relaxed)."""
    if method == "relaxed":
        lines = body.split(b"\n")
        canonical_lines: list[bytes] = []
        for line in lines:
            line = line.rstrip(b" \t\r")
            line = re.sub(rb"[ \t]+", b" ", line)
            canonical_lines.append(line)
        result = b"\n".join(canonical_lines)
        result = result.rstrip(b"\r\n")
        if result:
            result += b"\r\n"
        return result
    else:
        result = body.rstrip(b"\r\n")
        if result:
            result += b"\r\n"
        return result


def _canonicalize_header_relaxed(name: str, value: str) -> str:
    """Relaxed header canonicalization for a single header (RFC 6376 §3.4.2).

    Returns the canonicalized ``name:value`` string (no trailing CRLF).
    """
    canon_name = name.lower().strip()
    canon_value = re.sub(r"\r?\n[ \t]+", " ", value)  # Unfold
    canon_value = re.sub(r"[ \t]+", " ", canon_value).strip()
    return f"{canon_name}:{canon_value}"


# ---------------------------------------------------------------------------
# Header data construction for verification
# ---------------------------------------------------------------------------


def _build_header_data_for_verification(
    *,
    message: IncomingMessage,
    signed_headers_tag: str,
    header_canon: str,
    sig_header_name: str,
    sig_header_value: str,
) -> bytes:
    """Build the canonicalized header data for DKIM/AMS signature verification.

    Processes the headers listed in ``h=`` from the message, then appends
    the signature header itself with ``b=`` emptied.
    """
    header_names = [h.strip().lower() for h in signed_headers_tag.split(":")]
    parts: list[str] = []

    for hdr_name in header_names:
        value = message.headers.get(hdr_name, "")
        if value:
            if header_canon == "relaxed":
                parts.append(_canonicalize_header_relaxed(hdr_name, value))
            else:
                parts.append(f"{hdr_name}:{value}")

    # Append the signature header with b= emptied
    cleaned = re.sub(r"b=[^;]*", "b=", sig_header_value)
    if header_canon == "relaxed":
        parts.append(_canonicalize_header_relaxed(sig_header_name.lower(), cleaned))
    else:
        parts.append(f"{sig_header_name}:{cleaned}")

    return "\r\n".join(parts).encode()


# ---------------------------------------------------------------------------
# RSA signature verification
# ---------------------------------------------------------------------------


def _verify_rsa_signature(data: bytes, signature_b64: str, pubkey_b64: str) -> bool:
    """Verify an RSA-SHA256 signature against a base64 public key.

    Args:
        data: The signed data bytes.
        signature_b64: Base64-encoded RSA signature.
        pubkey_b64: Base64-encoded DER public key (from DNS p= value).

    Returns:
        True if verification succeeds.
    """
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding, rsa
    except ImportError:
        logger.error("cryptography library not available — ARC verification skipped")
        return False

    try:
        signature_bytes = base64.b64decode(re.sub(r"\s+", "", signature_b64))
    except Exception:
        return False

    try:
        key_der = base64.b64decode(re.sub(r"\s+", "", pubkey_b64))
        public_key = serialization.load_der_public_key(key_der)
    except Exception:
        try:
            pem_data = (
                b"-----BEGIN PUBLIC KEY-----\n"
                + base64.b64encode(base64.b64decode(re.sub(r"\s+", "", pubkey_b64)))
                + b"\n-----END PUBLIC KEY-----"
            )
            public_key = serialization.load_pem_public_key(pem_data)
        except Exception:
            logger.warning("Failed to load ARC public key")
            return False

    try:
        if not isinstance(public_key, rsa.RSAPublicKey):
            return False
        public_key.verify(
            signature_bytes,
            data,
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
        return True
    except Exception:
        return False
