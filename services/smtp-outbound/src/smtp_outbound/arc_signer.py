"""ARC (Authenticated Received Chain) signing for outbound forwarded mail — RFC 8617.

Adds a complete ARC header set (AAR, AMS, AS) to forwarded messages so
that downstream receivers can evaluate the chain of trust even when
intermediate forwarding breaks SPF / DKIM.

- Algorithm: rsa-sha256
- Canonicalization: relaxed/relaxed (same as DKIM)
- Private key: supplied as PEM at construction (can be the DKIM key)
- Only applied to forwarded messages; if the existing chain has cv=fail
  the message is returned unchanged (RFC 8617 §5.1).
"""

from __future__ import annotations

import base64
import hashlib
import logging
import re
from dataclasses import dataclass

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

logger = logging.getLogger(__name__)

# Headers included in the AMS signature (same recommended set as DKIM,
# excluding ARC-related and Authentication-Results headers).
_AMS_SIGNED_HEADERS = [
    "from",
    "to",
    "subject",
    "date",
    "message-id",
    "mime-version",
    "content-type",
]


# ---------------------------------------------------------------------------
# Parsed ARC set (lightweight, used only during sealing)
# ---------------------------------------------------------------------------


@dataclass
class _ExistingArcSet:
    """Minimal representation of an existing ARC set extracted from a message."""

    instance: int
    aar_value: str  # raw header value
    ams_value: str
    as_value: str


# ---------------------------------------------------------------------------
# ArcSigner
# ---------------------------------------------------------------------------


class ArcSigner:
    """Seals forwarded messages with an ARC header set (RFC 8617).

    Args:
        domain: The signing domain (e.g., ``mail.example.com``).
        selector: The DNS DKIM/ARC selector.
        private_key_pem: PEM-encoded RSA private key.
    """

    def __init__(self, domain: str, selector: str, private_key_pem: str) -> None:
        self._domain = domain
        self._selector = selector
        key = serialization.load_pem_private_key(
            private_key_pem.encode("utf-8")
            if isinstance(private_key_pem, str)
            else private_key_pem,
            password=None,
        )
        if not isinstance(key, rsa.RSAPrivateKey):
            raise TypeError("ARC signing requires an RSA private key")
        self._private_key: rsa.RSAPrivateKey = key

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def seal(
        self,
        message: bytes,
        auth_results: str,
    ) -> bytes:
        """Add an ARC header set to a forwarded message.

        Args:
            message: Raw RFC 5322 message bytes.
            auth_results: Current server's authentication results string
                (e.g. ``"spf=pass; dkim=pass; dmarc=pass"``).

        Returns:
            The message with AAR, AMS, and AS headers prepended.
            If the existing chain has ``cv=fail``, returns the original
            message unchanged.
        """
        existing = _extract_existing_arc_sets(message)

        # Determine chain validation status and new instance number
        if existing:
            latest_cv = _get_cv(existing[-1].as_value)
            if latest_cv == "fail":
                logger.info("Existing ARC chain has cv=fail — skipping seal")
                return message
            new_i = existing[-1].instance + 1
            cv = "pass" if latest_cv in ("none", "pass") else "none"
        else:
            new_i = 1
            cv = "none"

        # --- (a) ARC-Authentication-Results ---
        aar_value = f"i={new_i}; {auth_results}"
        aar_header = f"ARC-Authentication-Results: {aar_value}\r\n"

        # --- (b) ARC-Message-Signature ---
        headers_raw, body_raw = _split_message(message)
        parsed_headers = _parse_headers(headers_raw)

        canon_body = _canonicalize_body_relaxed(body_raw)
        body_hash = base64.b64encode(hashlib.sha256(canon_body).digest()).decode("ascii")

        # Determine which headers to sign (only those present)
        present_names = {k.lower() for k, _v in parsed_headers}
        headers_to_sign = [h for h in _AMS_SIGNED_HEADERS if h in present_names]
        h_field = ":".join(headers_to_sign)

        ams_template = (
            f"i={new_i}; a=rsa-sha256; c=relaxed/relaxed;\r\n"
            f"\td={self._domain}; s={self._selector};\r\n"
            f"\th={h_field};\r\n"
            f"\tbh={body_hash};\r\n"
            f"\tb="
        )

        # Canonicalize headers for AMS signing
        canon_hdrs = _canonicalize_headers_for_signing(parsed_headers, headers_to_sign)
        # Append the AMS header itself with b= empty
        ams_canon = _canonicalize_header_line_relaxed("arc-message-signature", ams_template)
        ams_data_to_sign = canon_hdrs + ams_canon

        ams_sig = self._sign(ams_data_to_sign)
        ams_sig_b64 = base64.b64encode(ams_sig).decode("ascii")

        ams_value = (
            f"i={new_i}; a=rsa-sha256; c=relaxed/relaxed;\r\n"
            f"\td={self._domain}; s={self._selector};\r\n"
            f"\th={h_field};\r\n"
            f"\tbh={body_hash};\r\n"
            f"\tb={ams_sig_b64}"
        )
        ams_header = f"ARC-Message-Signature: {ams_value}\r\n"

        # --- (c) ARC-Seal ---
        # Build the data to seal: all existing AAR, AMS, AS headers in
        # order, plus the new AAR, AMS, and the AS header itself (b= empty).
        as_template = (
            f"i={new_i}; a=rsa-sha256; cv={cv};\r\n\td={self._domain}; s={self._selector};\r\n\tb="
        )

        seal_parts: list[str] = []
        for arc_set in existing:
            seal_parts.append(
                _canonicalize_header_relaxed("arc-authentication-results", arc_set.aar_value)
            )
            seal_parts.append(
                _canonicalize_header_relaxed("arc-message-signature", arc_set.ams_value)
            )
            seal_parts.append(_canonicalize_header_relaxed("arc-seal", arc_set.as_value))

        # New set
        seal_parts.append(_canonicalize_header_relaxed("arc-authentication-results", aar_value))
        seal_parts.append(_canonicalize_header_relaxed("arc-message-signature", ams_value))
        seal_parts.append(_canonicalize_header_relaxed("arc-seal", as_template))

        seal_data = "\r\n".join(seal_parts).encode()
        as_sig = self._sign(seal_data)
        as_sig_b64 = base64.b64encode(as_sig).decode("ascii")

        as_value = (
            f"i={new_i}; a=rsa-sha256; cv={cv};\r\n"
            f"\td={self._domain}; s={self._selector};\r\n"
            f"\tb={as_sig_b64}"
        )
        as_header = f"ARC-Seal: {as_value}\r\n"

        # Prepend headers in order: AAR, AMS, AS
        return (aar_header + ams_header + as_header).encode("utf-8") + message

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _sign(self, data: bytes) -> bytes:
        """RSA-SHA256 sign *data* with the private key."""
        return self._private_key.sign(
            data,
            padding.PKCS1v15(),
            hashes.SHA256(),
        )


# ---------------------------------------------------------------------------
# Message parsing helpers
# ---------------------------------------------------------------------------


def _split_message(raw: bytes) -> tuple[bytes, bytes]:
    """Split raw message into headers and body."""
    for sep in (b"\r\n\r\n", b"\n\n"):
        idx = raw.find(sep)
        if idx != -1:
            return raw[:idx], raw[idx + len(sep) :]
    return raw, b""


def _parse_headers(headers_raw: bytes) -> list[tuple[str, str]]:
    """Parse raw headers into (name, value) pairs, handling continuations."""
    text = headers_raw.decode("utf-8", errors="replace")
    result: list[tuple[str, str]] = []
    current_name = ""
    current_value = ""

    for line in text.split("\n"):
        line = line.rstrip("\r")
        if line.startswith((" ", "\t")) and current_name:
            current_value += "\r\n" + line
        else:
            if current_name:
                result.append((current_name, current_value))
            colon = line.find(":")
            if colon > 0:
                current_name = line[:colon]
                current_value = line[colon + 1 :]
            else:
                current_name = ""
                current_value = ""

    if current_name:
        result.append((current_name, current_value))

    return result


def _parse_tag_value(value: str) -> dict[str, str]:
    """Parse a tag-value list (``k=v; k2=v2; ...``) into a dict."""
    tags: dict[str, str] = {}
    unfolded = re.sub(r"\r?\n[ \t]+", " ", value)
    for pair in unfolded.split(";"):
        pair = pair.strip()
        if "=" not in pair:
            continue
        key, _, val = pair.partition("=")
        tags[key.strip()] = val.strip()
    return tags


# ---------------------------------------------------------------------------
# Existing ARC set extraction
# ---------------------------------------------------------------------------


def _extract_existing_arc_sets(message: bytes) -> list[_ExistingArcSet]:
    """Extract existing ARC header sets from the raw message bytes.

    Returns a list sorted by instance number, or empty if no ARC headers.
    """
    headers_raw, _ = _split_message(message)
    parsed = _parse_headers(headers_raw)

    aar_map: dict[int, str] = {}
    ams_map: dict[int, str] = {}
    as_map: dict[int, str] = {}

    for name, value in parsed:
        lower = name.lower()
        if lower == "arc-authentication-results":
            tags = _parse_tag_value(value)
            i = _safe_int(tags.get("i", ""))
            if i is not None:
                aar_map[i] = value
        elif lower == "arc-message-signature":
            tags = _parse_tag_value(value)
            i = _safe_int(tags.get("i", ""))
            if i is not None:
                ams_map[i] = value
        elif lower == "arc-seal":
            tags = _parse_tag_value(value)
            i = _safe_int(tags.get("i", ""))
            if i is not None:
                as_map[i] = value

    # Only include complete sets
    all_instances = set(aar_map.keys()) & set(ams_map.keys()) & set(as_map.keys())
    result: list[_ExistingArcSet] = []
    for i in sorted(all_instances):
        result.append(
            _ExistingArcSet(
                instance=i,
                aar_value=aar_map[i],
                ams_value=ams_map[i],
                as_value=as_map[i],
            )
        )
    return result


def _safe_int(value: str) -> int | None:
    """Convert a string to int, returning None on failure."""
    try:
        n = int(value)
        return n if n >= 1 else None
    except (ValueError, TypeError):
        return None


def _get_cv(as_value: str) -> str:
    """Extract the ``cv=`` value from an ARC-Seal header value."""
    tags = _parse_tag_value(as_value)
    return tags.get("cv", "").lower()


# ---------------------------------------------------------------------------
# Canonicalization helpers (relaxed, same as DKIM)
# ---------------------------------------------------------------------------


def _canonicalize_body_relaxed(body: bytes) -> bytes:
    """Relaxed body canonicalization (RFC 6376 §3.4.4)."""
    text = body.decode("utf-8", errors="replace")
    lines = text.split("\n")
    result_lines: list[str] = []
    for line in lines:
        line = line.rstrip("\r")
        line = re.sub(r"[ \t]+", " ", line)
        line = line.rstrip(" \t")
        result_lines.append(line)

    while result_lines and result_lines[-1] == "":
        result_lines.pop()

    canon = "\r\n".join(result_lines)
    if canon:
        canon += "\r\n"
    return canon.encode("utf-8")


def _canonicalize_header_relaxed(name: str, value: str) -> str:
    """Relaxed header canonicalization — returns ``name:value`` (no trailing CRLF)."""
    canon_name = name.lower().strip()
    canon_value = re.sub(r"\r?\n[ \t]+", " ", value)
    canon_value = re.sub(r"[ \t]+", " ", canon_value).strip()
    return f"{canon_name}:{canon_value}"


def _canonicalize_header_line_relaxed(name: str, value: str) -> bytes:
    """Relaxed header canonicalization returning bytes (no trailing CRLF).

    Used for the AMS header during signing — the last entry in the data
    to sign does NOT get a trailing CRLF per DKIM convention.
    """
    return _canonicalize_header_relaxed(name, value).encode()


def _canonicalize_headers_for_signing(
    parsed_headers: list[tuple[str, str]],
    headers_to_sign: list[str],
) -> bytes:
    """Canonicalize headers for AMS signing (relaxed).

    Processes headers in the order specified by *headers_to_sign*,
    matching from bottom of the header block (per RFC 6376 §5.4.2).
    Each entry gets a trailing CRLF except the last (which is handled
    by the caller when appending the AMS header).
    """
    header_stacks: dict[str, list[tuple[str, str]]] = {}
    for name, value in parsed_headers:
        lower = name.lower()
        if lower not in header_stacks:
            header_stacks[lower] = []
        header_stacks[lower].append((name, value))

    parts: list[bytes] = []
    for h in headers_to_sign:
        h_lower = h.lower()
        if h_lower in header_stacks and header_stacks[h_lower]:
            _name, value = header_stacks[h_lower].pop(0)
            canon = _canonicalize_header_relaxed(h_lower, value)
            parts.append(canon.encode())

    if parts:
        return b"\r\n".join(parts) + b"\r\n"
    return b""
