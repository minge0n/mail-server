"""DKIM (DomainKeys Identified Mail) verification filter — RFC 6376.

Verifies DKIM-Signature headers on inbound messages. Only rsa-sha256 is
accepted; rsa-sha1 is rejected per RFC 8301 §3.1.

Handles multiple DKIM-Signature headers independently — the best result
(pass > fail) is used for scoring.
"""

import base64
import hashlib
import logging
import re
from typing import Any

import dns.asyncresolver
import dns.exception

from filter_service.pipeline import FilterAction, FilterContext, FilterResult, IncomingMessage

logger = logging.getLogger(__name__)

# Score mapping
_SCORES: dict[str, float] = {
    "pass": -1.0,
    "fail": 2.0,
    "none": 0.0,
    "temperror": 0.0,
}


class DkimFilter:
    """DKIM signature verification filter implementing the SpamFilter protocol."""

    name: str = "dkim"
    weight: float = 1.0

    async def initialize(self) -> None:
        """No initialisation required."""

    async def shutdown(self) -> None:
        """No shutdown required."""

    async def evaluate(self, message: IncomingMessage, context: FilterContext) -> FilterResult:
        """Verify all DKIM-Signature headers on the message.

        Multiple signatures are verified independently; the best result
        determines the final outcome.
        """
        raw_sigs = message.headers.get_all("DKIM-Signature")
        if not raw_sigs:
            return FilterResult(
                score=_SCORES["none"],
                action=FilterAction.CONTINUE,
                reason="No DKIM signature present",
                details={"dkim_result": "none"},
            )

        best_result = "fail"
        verification_details: list[dict[str, Any]] = []

        for sig_value in raw_sigs:
            result, detail = await _verify_single_signature(sig_value, message)
            verification_details.append(detail)
            if result == "pass":
                best_result = "pass"
                break  # One pass is sufficient

            # Keep track of temperrors
            if result == "temperror":
                best_result = "temperror"

        score = _SCORES.get(best_result, 0.0)

        return FilterResult(
            score=score,
            action=FilterAction.CONTINUE,
            reason=f"DKIM {best_result}",
            details={
                "dkim_result": best_result,
                "signatures_checked": len(verification_details),
                "verifications": verification_details,
            },
        )


# ---------------------------------------------------------------------------
# Single signature verification
# ---------------------------------------------------------------------------


async def _verify_single_signature(
    sig_value: str,
    message: IncomingMessage,
) -> tuple[str, dict[str, Any]]:
    """Verify a single DKIM-Signature header value.

    Returns:
        A tuple of (result_string, details_dict).
    """
    detail: dict[str, Any] = {}

    # --- Parse the signature tags ---
    tags = _parse_dkim_tags(sig_value)
    detail["tags"] = {k: v for k, v in tags.items() if k in ("d", "s", "a", "c")}

    # --- Check algorithm ---
    algorithm = tags.get("a", "")
    if algorithm != "rsa-sha256":
        reason = f"Rejected algorithm: {algorithm}" if algorithm else "Missing algorithm tag"
        if algorithm == "rsa-sha1":
            reason = "rsa-sha1 rejected (RFC 8301)"
        detail["reason"] = reason
        return "fail", detail

    domain = tags.get("d", "")
    selector = tags.get("s", "")
    if not domain or not selector:
        detail["reason"] = "Missing d= or s= tag"
        return "fail", detail

    # --- Fetch public key from DNS ---
    pubkey_pem = await _fetch_dkim_public_key(selector, domain)
    if pubkey_pem is None:
        detail["reason"] = f"DNS lookup failed for {selector}._domainkey.{domain}"
        return "temperror", detail

    if pubkey_pem == "":
        detail["reason"] = f"No public key found at {selector}._domainkey.{domain}"
        return "fail", detail

    # --- Verify body hash (bh=) ---
    body_hash_tag = tags.get("bh", "")
    canonicalization = tags.get("c", "simple/simple")
    canon_parts = canonicalization.split("/")
    body_canon = canon_parts[1] if len(canon_parts) > 1 else "simple"

    body = _extract_body(message.raw)
    canonicalized_body = _canonicalize_body(body, body_canon)
    computed_bh = base64.b64encode(hashlib.sha256(canonicalized_body).digest()).decode()

    if computed_bh != body_hash_tag:
        detail["reason"] = "Body hash mismatch"
        detail["expected_bh"] = body_hash_tag
        detail["computed_bh"] = computed_bh
        return "fail", detail

    # --- Verify header signature (b=) ---
    signed_headers_tag = tags.get("h", "")
    signature_b64 = tags.get("b", "")
    if not signed_headers_tag or not signature_b64:
        detail["reason"] = "Missing h= or b= tag"
        return "fail", detail

    header_canon = canon_parts[0] if canon_parts else "simple"

    try:
        sig_verified = _verify_signature(
            message=message,
            sig_value=sig_value,
            signed_headers_tag=signed_headers_tag,
            header_canon=header_canon,
            signature_b64=signature_b64,
            pubkey_pem=pubkey_pem,
        )
    except Exception as exc:
        detail["reason"] = f"Signature verification error: {exc}"
        return "fail", detail

    if not sig_verified:
        detail["reason"] = "Signature verification failed"
        return "fail", detail

    detail["reason"] = "Signature valid"
    return "pass", detail


# ---------------------------------------------------------------------------
# Tag parsing
# ---------------------------------------------------------------------------


def _parse_dkim_tags(sig_value: str) -> dict[str, str]:
    """Parse a DKIM-Signature tag-value list into a dict.

    Example input: ``v=1; a=rsa-sha256; d=example.com; s=default; ...``
    """
    tags: dict[str, str] = {}
    # Unfold continuation lines
    unfolded = re.sub(r"\r?\n[ \t]+", " ", sig_value)
    for pair in unfolded.split(";"):
        pair = pair.strip()
        if "=" not in pair:
            continue
        key, _, value = pair.partition("=")
        tags[key.strip()] = value.strip()
    return tags


# ---------------------------------------------------------------------------
# DNS key fetch
# ---------------------------------------------------------------------------


async def _fetch_dkim_public_key(selector: str, domain: str) -> str | None:
    """Fetch the DKIM public key from DNS TXT ``selector._domainkey.domain``.

    Returns:
        The base64-encoded public key string (p= value), empty string if
        the record exists but has no key, or None on DNS errors.
    """
    qname = f"{selector}._domainkey.{domain}"
    try:
        answers = await dns.asyncresolver.resolve(qname, "TXT")
    except dns.asyncresolver.NXDOMAIN:
        return ""
    except dns.asyncresolver.NoAnswer:
        return ""
    except dns.exception.DNSException:
        return None

    for rdata in answers:
        txt = b"".join(rdata.strings).decode("ascii", errors="replace")
        # Parse tags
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

    return ""


# ---------------------------------------------------------------------------
# Body extraction & canonicalization
# ---------------------------------------------------------------------------


def _extract_body(raw: bytes) -> bytes:
    """Extract the body portion from raw RFC 5322 message bytes.

    The body starts after the first blank line (CRLFCRLF or LFLF).
    """
    for sep in (b"\r\n\r\n", b"\n\n"):
        idx = raw.find(sep)
        if idx >= 0:
            return raw[idx + len(sep) :]
    return b""


def _canonicalize_body(body: bytes, method: str) -> bytes:
    """Canonicalize the message body per DKIM canonicalization rules.

    Args:
        body: Raw body bytes.
        method: ``"simple"`` or ``"relaxed"``.
    """
    if method == "relaxed":
        # RFC 6376 §3.4.4 — Relaxed body canonicalization
        lines = body.split(b"\n")
        canonical_lines: list[bytes] = []
        for line in lines:
            # Remove trailing whitespace
            line = line.rstrip(b" \t\r")
            # Collapse internal whitespace to single space
            line = re.sub(rb"[ \t]+", b" ", line)
            canonical_lines.append(line)
        result = b"\n".join(canonical_lines)
        # Remove trailing empty lines then add a single CRLF
        result = result.rstrip(b"\r\n")
        if result:
            result += b"\r\n"
        return result
    else:
        # Simple canonicalization (RFC 6376 §3.4.3)
        # Remove trailing empty lines
        result = body.rstrip(b"\r\n")
        if result:
            result += b"\r\n"
        return result


def _canonicalize_header(name: str, value: str, method: str) -> str:
    """Canonicalize a single header for DKIM signing/verification.

    Args:
        name: Header field name.
        value: Header field value.
        method: ``"simple"`` or ``"relaxed"``.
    """
    if method == "relaxed":
        # RFC 6376 §3.4.2
        name = name.lower().strip()
        value = re.sub(r"\r?\n[ \t]+", " ", value)  # Unfold
        value = re.sub(r"[ \t]+", " ", value).strip()
        return f"{name}:{value}"
    else:
        return f"{name}:{value}"


# ---------------------------------------------------------------------------
# Signature verification
# ---------------------------------------------------------------------------


def _verify_signature(
    *,
    message: IncomingMessage,
    sig_value: str,
    signed_headers_tag: str,
    header_canon: str,
    signature_b64: str,
    pubkey_pem: str,
) -> bool:
    """Verify the DKIM signature over the headers.

    This uses the ``cryptography`` library for RSA verification.
    Returns True if the signature is valid.
    """
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding, rsa
    except ImportError:
        logger.error("cryptography library not available — DKIM verification skipped")
        return False

    # Build the header hash input
    header_names = [h.strip().lower() for h in signed_headers_tag.split(":")]
    header_data_parts: list[str] = []

    for hdr_name in header_names:
        # Get the header value from the parsed message
        value = message.headers.get(hdr_name, "")
        if value:
            header_data_parts.append(_canonicalize_header(hdr_name, value, header_canon))

    # Add the DKIM-Signature header itself with b= emptied
    dkim_header_clean = re.sub(r"b=[^;]*", "b=", sig_value)
    dkim_canon = _canonicalize_header("dkim-signature", dkim_header_clean, header_canon)
    header_data_parts.append(dkim_canon)

    header_data = "\r\n".join(header_data_parts).encode()

    # Decode the signature
    try:
        signature_bytes = base64.b64decode(re.sub(r"\s+", "", signature_b64))
    except Exception:
        return False

    # Build the public key
    try:
        key_der = base64.b64decode(re.sub(r"\s+", "", pubkey_pem))
        public_key = serialization.load_der_public_key(key_der)
    except Exception:
        # Try PEM format
        try:
            pem_data = (
                b"-----BEGIN PUBLIC KEY-----\n"
                + base64.b64encode(base64.b64decode(re.sub(r"\s+", "", pubkey_pem)))
                + b"\n-----END PUBLIC KEY-----"
            )
            public_key = serialization.load_pem_public_key(pem_data)
        except Exception:
            logger.warning("Failed to load DKIM public key")
            return False

    # Verify
    try:
        if not isinstance(public_key, rsa.RSAPublicKey):
            return False
        public_key.verify(
            signature_bytes,
            header_data,
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
        return True
    except Exception:
        return False
