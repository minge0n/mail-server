"""MTA-STS (RFC 8461) policy lookup, parsing, and caching.

Implements Strict Transport Security for SMTP: looks up the
``_mta-sts.{domain}`` TXT record, fetches the policy file from
``https://mta-sts.{domain}/.well-known/mta-sts.txt``, and caches
the parsed policy in Redis keyed by policy ID.

References:
    - RFC 8461 — SMTP MTA Strict Transport Security (MTA-STS)
    - RFC 6125 — Representation and Verification of Domain-Based
      Application Service Identity (certificate matching)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import dns.asyncresolver
import dns.exception
import dns.rdatatype
import httpx
import redis.asyncio as aioredis

from mail_common.redis import cache_get, cache_set

logger = logging.getLogger(__name__)

# HTTPS fetch timeout (seconds)
_HTTPS_TIMEOUT = 10.0

# Valid MTA-STS modes
_VALID_MODES = frozenset({"enforce", "testing", "none"})


@dataclass
class MtaStsPolicy:
    """Parsed MTA-STS policy for a domain.

    Attributes:
        domain: The domain this policy applies to.
        mode: Policy mode — ``enforce``, ``testing``, or ``none``.
        mx_patterns: List of MX host patterns (may include wildcards
            like ``*.example.com``).
        max_age: Maximum cache lifetime in seconds.
        policy_id: Unique policy identifier from the DNS TXT record.
    """

    domain: str
    mode: str
    mx_patterns: list[str]
    max_age: int
    policy_id: str


def mx_matches_policy(mx_hostname: str, policy: MtaStsPolicy) -> bool:
    """Check if an MX hostname matches any pattern in the policy.

    Wildcard rules (RFC 8461 §4.1, RFC 6125 §6.4.3):
        - ``*.example.com`` matches ``mail.example.com``
        - ``*.example.com`` does NOT match ``example.com``
        - ``*.example.com`` does NOT match ``sub.mail.example.com``
        - Exact matches are case-insensitive.

    Args:
        mx_hostname: The MX hostname to check (e.g. ``mail.example.com``).
        policy: The MTA-STS policy containing mx_patterns.

    Returns:
        True if the hostname matches at least one pattern.
    """
    mx_lower = mx_hostname.lower().rstrip(".")
    for pattern in policy.mx_patterns:
        pat = pattern.lower().rstrip(".")
        if pat.startswith("*."):
            # Wildcard: match exactly one label on the left
            suffix = pat[1:]  # e.g. ".example.com"
            # mx_lower must end with suffix AND the part before suffix
            # must be a single label (no dots)
            if mx_lower.endswith(suffix):
                prefix = mx_lower[: -len(suffix)]
                if prefix and "." not in prefix:
                    return True
        else:
            # Exact match
            if mx_lower == pat:
                return True
    return False


async def get_mta_sts_policy(
    domain: str,
    redis: aioredis.Redis | None = None,
) -> MtaStsPolicy | None:
    """Fetch and parse the MTA-STS policy for a domain.

    Performs the following steps:
    1. Query ``_mta-sts.{domain}`` TXT record for the policy ID.
    2. Check Redis cache for a previously-fetched policy with that ID.
    3. If not cached, fetch ``https://mta-sts.{domain}/.well-known/mta-sts.txt``.
    4. Parse and validate the policy file.
    5. Cache the result in Redis with TTL = ``max_age``.

    Args:
        domain: The recipient domain (e.g. ``example.com``).
        redis: Optional Redis connection for caching.

    Returns:
        The parsed policy, or ``None`` if no valid policy exists
        (DNS failure, HTTP failure, parse error, etc.).
    """
    domain = domain.lower().strip()

    # Step 1: DNS TXT lookup for _mta-sts.{domain}
    policy_id = await _lookup_sts_txt_record(domain)
    if policy_id is None:
        return None

    # Step 2: Check Redis cache
    if redis is not None:
        cached = await _cache_get_policy(redis, domain, policy_id)
        if cached is not None:
            logger.debug("MTA-STS cache hit for %s (id=%s)", domain, policy_id)
            return cached

    # Step 3: Fetch policy over HTTPS
    raw_policy = await _fetch_policy_file(domain)
    if raw_policy is None:
        return None

    # Step 4: Parse and validate
    policy = _parse_policy(domain, policy_id, raw_policy)
    if policy is None:
        return None

    # Step 5: Cache in Redis
    if redis is not None and policy.max_age > 0:
        await _cache_set_policy(redis, policy)

    logger.info(
        "MTA-STS policy fetched for %s: mode=%s, mx=%s, max_age=%d",
        domain,
        policy.mode,
        policy.mx_patterns,
        policy.max_age,
    )
    return policy


# ------------------------------------------------------------------
# Internal helpers
# ------------------------------------------------------------------


async def _lookup_sts_txt_record(domain: str) -> str | None:
    """Query ``_mta-sts.{domain}`` TXT and extract the policy ID.

    Per RFC 8461 §3.1 the TXT record must start with ``v=STSv1``.
    Multi-string TXT records are concatenated without spaces.
    Exactly one valid record is required; otherwise return None.

    Returns:
        The ``id`` value, or None if no valid record exists.
    """
    try:
        resolver = dns.asyncresolver.Resolver()
        resolver.lifetime = 10.0
        answers = await resolver.resolve(f"_mta-sts.{domain}", "TXT")
    except dns.exception.DNSException as exc:
        logger.debug("MTA-STS DNS lookup failed for %s: %s", domain, exc)
        return None

    valid_records: list[str] = []
    for rdata in answers:
        # Concatenate multi-string TXT data without spaces
        txt = "".join(
            s.decode("utf-8", errors="replace") if isinstance(s, bytes) else s
            for s in rdata.strings
        )
        if txt.startswith("v=STSv1"):
            valid_records.append(txt)

    if len(valid_records) != 1:
        if valid_records:
            logger.warning(
                "MTA-STS: found %d valid TXT records for %s (expected 1), ignoring",
                len(valid_records),
                domain,
            )
        else:
            logger.debug("MTA-STS: no v=STSv1 TXT record for %s", domain)
        return None

    # Parse "v=STSv1; id=..." from the single valid record
    return _extract_policy_id(valid_records[0])


def _extract_policy_id(txt: str) -> str | None:
    """Extract the ``id`` field from a ``v=STSv1; id=...`` TXT record.

    Args:
        txt: The raw TXT record value.

    Returns:
        The policy ID string, or None if parsing fails.
    """
    parts = [p.strip() for p in txt.split(";")]
    for part in parts:
        if part.startswith("id="):
            policy_id = part[3:].strip()
            if policy_id:
                return policy_id
    logger.debug("MTA-STS: no 'id=' found in TXT record: %s", txt)
    return None


async def _fetch_policy_file(domain: str) -> str | None:
    """Fetch the MTA-STS policy file over HTTPS.

    URL: ``https://mta-sts.{domain}/.well-known/mta-sts.txt``

    Returns:
        The raw policy text, or None on failure.
    """
    url = f"https://mta-sts.{domain}/.well-known/mta-sts.txt"
    try:
        async with httpx.AsyncClient(
            timeout=_HTTPS_TIMEOUT,
            follow_redirects=False,
        ) as client:
            response = await client.get(url)

        if response.status_code != 200:
            logger.debug(
                "MTA-STS policy fetch failed for %s: HTTP %d",
                domain,
                response.status_code,
            )
            return None

        return response.text

    except httpx.HTTPError as exc:
        logger.debug("MTA-STS policy fetch error for %s: %s", domain, exc)
        return None
    except Exception as exc:
        logger.debug("MTA-STS policy fetch unexpected error for %s: %s", domain, exc)
        return None


def _parse_policy(domain: str, policy_id: str, raw: str) -> MtaStsPolicy | None:
    """Parse a raw MTA-STS policy text file.

    Expected format (RFC 8461 §3.2)::

        version: STSv1
        mode: enforce
        mx: mail.example.com
        mx: *.example.com
        max_age: 86400

    Returns:
        A parsed :class:`MtaStsPolicy`, or None if validation fails.
    """
    fields: dict[str, str] = {}
    mx_patterns: list[str] = []

    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        if ":" not in line:
            continue

        key, _, value = line.partition(":")
        key = key.strip().lower()
        value = value.strip()

        if key == "mx":
            mx_patterns.append(value)
        else:
            fields[key] = value

    # Validate required fields
    version = fields.get("version", "")
    if version != "STSv1":
        logger.debug(
            "MTA-STS: invalid version '%s' for %s (expected STSv1)",
            version,
            domain,
        )
        return None

    mode = fields.get("mode", "")
    if mode not in _VALID_MODES:
        logger.debug(
            "MTA-STS: invalid mode '%s' for %s",
            mode,
            domain,
        )
        return None

    max_age_str = fields.get("max_age", "")
    try:
        max_age = int(max_age_str)
    except (ValueError, TypeError):
        logger.debug(
            "MTA-STS: invalid max_age '%s' for %s",
            max_age_str,
            domain,
        )
        return None

    if max_age < 0:
        logger.debug("MTA-STS: negative max_age %d for %s", max_age, domain)
        return None

    if not mx_patterns and mode != "none":
        logger.debug("MTA-STS: no mx patterns in policy for %s", domain)
        return None

    return MtaStsPolicy(
        domain=domain,
        mode=mode,
        mx_patterns=mx_patterns,
        max_age=max_age,
        policy_id=policy_id,
    )


# ------------------------------------------------------------------
# Redis caching
# ------------------------------------------------------------------


def _cache_key(domain: str, policy_id: str) -> str:
    """Build the Redis cache key for an MTA-STS policy."""
    return f"mta_sts:{domain}:{policy_id}"


async def _cache_get_policy(
    redis: aioredis.Redis,
    domain: str,
    policy_id: str,
) -> MtaStsPolicy | None:
    """Retrieve a cached MTA-STS policy from Redis.

    Returns:
        The cached policy, or None if not found or unparseable.
    """
    try:
        data = await cache_get(redis, _cache_key(domain, policy_id))
    except Exception as exc:
        logger.debug("MTA-STS Redis cache read error for %s: %s", domain, exc)
        return None

    if data is None:
        return None

    try:
        return MtaStsPolicy(
            domain=data["domain"],
            mode=data["mode"],
            mx_patterns=data["mx_patterns"],
            max_age=data["max_age"],
            policy_id=data["policy_id"],
        )
    except (KeyError, TypeError) as exc:
        logger.debug("MTA-STS Redis cache parse error for %s: %s", domain, exc)
        return None


async def _cache_set_policy(redis: aioredis.Redis, policy: MtaStsPolicy) -> None:
    """Store an MTA-STS policy in Redis with TTL = max_age."""
    data = {
        "domain": policy.domain,
        "mode": policy.mode,
        "mx_patterns": policy.mx_patterns,
        "max_age": policy.max_age,
        "policy_id": policy.policy_id,
    }
    try:
        await cache_set(
            redis,
            _cache_key(policy.domain, policy.policy_id),
            data,
            ttl=policy.max_age,
        )
    except Exception as exc:
        logger.debug(
            "MTA-STS Redis cache write error for %s: %s",
            policy.domain,
            exc,
        )
