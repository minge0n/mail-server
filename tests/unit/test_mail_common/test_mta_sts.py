"""Unit tests for mail_common.mta_sts — MTA-STS policy lookup, parsing, caching.

Tests:
- Valid policy parsing (enforce, testing, none)
- Invalid TXT record (no v=STSv1) → None
- Multiple valid TXT records → None
- MX wildcard matching (positive + negative cases)
- Redis cache hit / miss
- HTTP fetch failure → None
- DNS lookup failure → None
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mail_common.mta_sts import (
    MtaStsPolicy,
    _extract_policy_id,
    _parse_policy,
    get_mta_sts_policy,
    mx_matches_policy,
)

# =====================================================================
# mx_matches_policy
# =====================================================================


class TestMxMatchesPolicy:
    """Tests for mx_matches_policy() wildcard and exact matching."""

    @pytest.fixture()
    def policy(self) -> MtaStsPolicy:
        return MtaStsPolicy(
            domain="example.com",
            mode="enforce",
            mx_patterns=["*.example.com", "mail.example.com"],
            max_age=86400,
            policy_id="abc123",
        )

    @pytest.mark.unit
    def test_exact_match(self, policy: MtaStsPolicy) -> None:
        assert mx_matches_policy("mail.example.com", policy) is True

    @pytest.mark.unit
    def test_exact_match_case_insensitive(self, policy: MtaStsPolicy) -> None:
        assert mx_matches_policy("MAIL.EXAMPLE.COM", policy) is True

    @pytest.mark.unit
    def test_wildcard_match_single_label(self, policy: MtaStsPolicy) -> None:
        assert mx_matches_policy("mx1.example.com", policy) is True

    @pytest.mark.unit
    def test_wildcard_match_another_label(self, policy: MtaStsPolicy) -> None:
        assert mx_matches_policy("backup.example.com", policy) is True

    @pytest.mark.unit
    def test_wildcard_no_match_bare_domain(self, policy: MtaStsPolicy) -> None:
        """Wildcard *.example.com should NOT match example.com."""
        assert mx_matches_policy("example.com", policy) is False

    @pytest.mark.unit
    def test_wildcard_no_match_sub_subdomain(self, policy: MtaStsPolicy) -> None:
        """Wildcard *.example.com should NOT match sub.mail.example.com."""
        assert mx_matches_policy("sub.mail.example.com", policy) is False

    @pytest.mark.unit
    def test_no_match_different_domain(self, policy: MtaStsPolicy) -> None:
        assert mx_matches_policy("mail.other.com", policy) is False

    @pytest.mark.unit
    def test_trailing_dot_handled(self, policy: MtaStsPolicy) -> None:
        """DNS names may have trailing dots — should still match."""
        assert mx_matches_policy("mx1.example.com.", policy) is True

    @pytest.mark.unit
    def test_empty_mx_patterns(self) -> None:
        policy = MtaStsPolicy(
            domain="example.com",
            mode="none",
            mx_patterns=[],
            max_age=86400,
            policy_id="abc123",
        )
        assert mx_matches_policy("mail.example.com", policy) is False

    @pytest.mark.unit
    def test_wildcard_only_policy(self) -> None:
        """Policy with only wildcard patterns."""
        policy = MtaStsPolicy(
            domain="example.com",
            mode="enforce",
            mx_patterns=["*.example.com"],
            max_age=86400,
            policy_id="abc123",
        )
        assert mx_matches_policy("mx.example.com", policy) is True
        assert mx_matches_policy("example.com", policy) is False


# =====================================================================
# _extract_policy_id
# =====================================================================


class TestExtractPolicyId:
    """Tests for _extract_policy_id()."""

    @pytest.mark.unit
    def test_valid_record(self) -> None:
        assert _extract_policy_id("v=STSv1; id=20240101T000000") == "20240101T000000"

    @pytest.mark.unit
    def test_no_spaces(self) -> None:
        assert _extract_policy_id("v=STSv1;id=abc123") == "abc123"

    @pytest.mark.unit
    def test_extra_fields(self) -> None:
        assert _extract_policy_id("v=STSv1; id=xyz; extra=ignored") == "xyz"

    @pytest.mark.unit
    def test_no_id_field(self) -> None:
        assert _extract_policy_id("v=STSv1; noid=here") is None

    @pytest.mark.unit
    def test_empty_id(self) -> None:
        assert _extract_policy_id("v=STSv1; id=") is None


# =====================================================================
# _parse_policy
# =====================================================================


class TestParsePolicy:
    """Tests for _parse_policy()."""

    @pytest.mark.unit
    def test_valid_enforce_policy(self) -> None:
        raw = (
            "version: STSv1\n"
            "mode: enforce\n"
            "mx: mail.example.com\n"
            "mx: *.example.com\n"
            "max_age: 86400\n"
        )
        policy = _parse_policy("example.com", "id123", raw)
        assert policy is not None
        assert policy.domain == "example.com"
        assert policy.mode == "enforce"
        assert policy.mx_patterns == ["mail.example.com", "*.example.com"]
        assert policy.max_age == 86400
        assert policy.policy_id == "id123"

    @pytest.mark.unit
    def test_valid_testing_policy(self) -> None:
        raw = "version: STSv1\nmode: testing\nmx: *.example.com\nmax_age: 3600\n"
        policy = _parse_policy("example.com", "id456", raw)
        assert policy is not None
        assert policy.mode == "testing"
        assert policy.max_age == 3600

    @pytest.mark.unit
    def test_valid_none_policy(self) -> None:
        raw = "version: STSv1\nmode: none\nmax_age: 0\n"
        policy = _parse_policy("example.com", "id789", raw)
        assert policy is not None
        assert policy.mode == "none"
        assert policy.mx_patterns == []

    @pytest.mark.unit
    def test_invalid_version(self) -> None:
        raw = "version: STSv2\nmode: enforce\nmx: mail.x.com\nmax_age: 86400\n"
        assert _parse_policy("x.com", "id", raw) is None

    @pytest.mark.unit
    def test_missing_version(self) -> None:
        raw = "mode: enforce\nmx: mail.x.com\nmax_age: 86400\n"
        assert _parse_policy("x.com", "id", raw) is None

    @pytest.mark.unit
    def test_invalid_mode(self) -> None:
        raw = "version: STSv1\nmode: invalid\nmx: mail.x.com\nmax_age: 86400\n"
        assert _parse_policy("x.com", "id", raw) is None

    @pytest.mark.unit
    def test_missing_max_age(self) -> None:
        raw = "version: STSv1\nmode: enforce\nmx: mail.x.com\n"
        assert _parse_policy("x.com", "id", raw) is None

    @pytest.mark.unit
    def test_non_numeric_max_age(self) -> None:
        raw = "version: STSv1\nmode: enforce\nmx: mail.x.com\nmax_age: abc\n"
        assert _parse_policy("x.com", "id", raw) is None

    @pytest.mark.unit
    def test_negative_max_age(self) -> None:
        raw = "version: STSv1\nmode: enforce\nmx: mail.x.com\nmax_age: -1\n"
        assert _parse_policy("x.com", "id", raw) is None

    @pytest.mark.unit
    def test_enforce_no_mx_patterns(self) -> None:
        """Enforce/testing modes require at least one mx pattern."""
        raw = "version: STSv1\nmode: enforce\nmax_age: 86400\n"
        assert _parse_policy("x.com", "id", raw) is None

    @pytest.mark.unit
    def test_empty_lines_and_whitespace(self) -> None:
        raw = (
            "  version: STSv1  \n"
            "\n"
            "  mode: enforce  \n"
            "  mx: mail.example.com  \n"
            "  max_age: 86400  \n"
            "\n"
        )
        policy = _parse_policy("example.com", "id", raw)
        assert policy is not None
        assert policy.mode == "enforce"


# =====================================================================
# get_mta_sts_policy — DNS failures
# =====================================================================


class TestGetMtaStsPolicyDnsFailure:
    """Tests for get_mta_sts_policy() when DNS lookup fails."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_dns_exception_returns_none(self) -> None:
        """DNS lookup failure → return None."""
        with patch(
            "mail_common.mta_sts._lookup_sts_txt_record",
            new_callable=AsyncMock,
            return_value=None,
        ):
            result = await get_mta_sts_policy("example.com")
            assert result is None


# =====================================================================
# get_mta_sts_policy — HTTP failures
# =====================================================================


class TestGetMtaStsPolicyHttpFailure:
    """Tests for get_mta_sts_policy() when HTTP fetch fails."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_http_failure_returns_none(self) -> None:
        """HTTP fetch failure → return None."""
        with (
            patch(
                "mail_common.mta_sts._lookup_sts_txt_record",
                new_callable=AsyncMock,
                return_value="id123",
            ),
            patch(
                "mail_common.mta_sts._fetch_policy_file",
                new_callable=AsyncMock,
                return_value=None,
            ),
        ):
            result = await get_mta_sts_policy("example.com")
            assert result is None


# =====================================================================
# get_mta_sts_policy — invalid TXT records
# =====================================================================


class TestGetMtaStsPolicyInvalidTxt:
    """Tests for invalid DNS TXT records."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_no_v_stsv1_record_returns_none(self) -> None:
        """TXT record not starting with v=STSv1 → None."""
        mock_rdata = MagicMock()
        mock_rdata.strings = [b"v=spf1 include:example.com ~all"]
        mock_answers = MagicMock()
        mock_answers.__iter__ = MagicMock(return_value=iter([mock_rdata]))

        with patch(
            "mail_common.mta_sts.dns.asyncresolver.Resolver.resolve",
            new_callable=AsyncMock,
            return_value=mock_answers,
        ):
            result = await get_mta_sts_policy("example.com")
            assert result is None

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_multiple_valid_txt_records_returns_none(self) -> None:
        """Multiple valid v=STSv1 records → None (ambiguous)."""
        rdata1 = MagicMock()
        rdata1.strings = [b"v=STSv1; id=id1"]
        rdata2 = MagicMock()
        rdata2.strings = [b"v=STSv1; id=id2"]
        mock_answers = MagicMock()
        mock_answers.__iter__ = MagicMock(return_value=iter([rdata1, rdata2]))

        with patch(
            "mail_common.mta_sts.dns.asyncresolver.Resolver.resolve",
            new_callable=AsyncMock,
            return_value=mock_answers,
        ):
            result = await get_mta_sts_policy("example.com")
            assert result is None


# =====================================================================
# get_mta_sts_policy — successful end-to-end
# =====================================================================


class TestGetMtaStsPolicySuccess:
    """Tests for successful MTA-STS policy retrieval."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_full_lookup_no_cache(self) -> None:
        """Full lookup without Redis cache → return parsed policy."""
        policy_text = "version: STSv1\nmode: enforce\nmx: *.example.com\nmax_age: 86400\n"

        with (
            patch(
                "mail_common.mta_sts._lookup_sts_txt_record",
                new_callable=AsyncMock,
                return_value="20240101",
            ),
            patch(
                "mail_common.mta_sts._fetch_policy_file",
                new_callable=AsyncMock,
                return_value=policy_text,
            ),
        ):
            result = await get_mta_sts_policy("example.com")
            assert result is not None
            assert result.mode == "enforce"
            assert result.mx_patterns == ["*.example.com"]
            assert result.max_age == 86400
            assert result.policy_id == "20240101"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_full_lookup_parse_failure_returns_none(self) -> None:
        """Valid DNS + HTTP but malformed policy → None."""
        bad_policy = "this is not a valid policy"

        with (
            patch(
                "mail_common.mta_sts._lookup_sts_txt_record",
                new_callable=AsyncMock,
                return_value="badid",
            ),
            patch(
                "mail_common.mta_sts._fetch_policy_file",
                new_callable=AsyncMock,
                return_value=bad_policy,
            ),
        ):
            result = await get_mta_sts_policy("example.com")
            assert result is None


# =====================================================================
# get_mta_sts_policy — Redis caching
# =====================================================================


class TestGetMtaStsPolicyCache:
    """Tests for Redis cache interactions."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_cache_hit_returns_cached_policy(self) -> None:
        """Redis cache hit → return cached policy, skip HTTP fetch."""
        cached_data = {
            "domain": "example.com",
            "mode": "enforce",
            "mx_patterns": ["*.example.com"],
            "max_age": 86400,
            "policy_id": "cacheid",
        }
        mock_redis = AsyncMock()

        with (
            patch(
                "mail_common.mta_sts._lookup_sts_txt_record",
                new_callable=AsyncMock,
                return_value="cacheid",
            ),
            patch(
                "mail_common.mta_sts.cache_get",
                new_callable=AsyncMock,
                return_value=cached_data,
            ) as mock_cache_get,
            patch(
                "mail_common.mta_sts._fetch_policy_file",
                new_callable=AsyncMock,
            ) as mock_fetch,
        ):
            result = await get_mta_sts_policy("example.com", redis=mock_redis)

            assert result is not None
            assert result.mode == "enforce"
            assert result.policy_id == "cacheid"
            mock_cache_get.assert_awaited_once()
            mock_fetch.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_cache_miss_fetches_and_caches(self) -> None:
        """Redis cache miss → fetch over HTTP → cache result."""
        policy_text = "version: STSv1\nmode: testing\nmx: mx.example.com\nmax_age: 3600\n"
        mock_redis = AsyncMock()

        with (
            patch(
                "mail_common.mta_sts._lookup_sts_txt_record",
                new_callable=AsyncMock,
                return_value="newid",
            ),
            patch(
                "mail_common.mta_sts.cache_get",
                new_callable=AsyncMock,
                return_value=None,
            ),
            patch(
                "mail_common.mta_sts._fetch_policy_file",
                new_callable=AsyncMock,
                return_value=policy_text,
            ),
            patch(
                "mail_common.mta_sts.cache_set",
                new_callable=AsyncMock,
            ) as mock_cache_set,
        ):
            result = await get_mta_sts_policy("example.com", redis=mock_redis)

            assert result is not None
            assert result.mode == "testing"
            mock_cache_set.assert_awaited_once()
            # Verify TTL matches max_age
            call_args = mock_cache_set.call_args
            assert call_args.kwargs.get("ttl") == 3600
