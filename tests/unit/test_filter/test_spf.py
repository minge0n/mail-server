"""Unit tests for pure functions in filter_service.filters.spf."""

from __future__ import annotations

import pytest

from filter_service.filters.spf import (
    _parse_domain_cidr,
    _parse_qualifier,
    _qualifier_result,
    _SpfState,
)

# ===========================================================================
# _parse_qualifier()
# ===========================================================================


class TestParseQualifier:
    @pytest.mark.unit
    def test_plus_all(self) -> None:
        assert _parse_qualifier("+all") == ("+", "all")

    @pytest.mark.unit
    def test_minus_all(self) -> None:
        assert _parse_qualifier("-all") == ("-", "all")

    @pytest.mark.unit
    def test_tilde_all(self) -> None:
        assert _parse_qualifier("~all") == ("~", "all")

    @pytest.mark.unit
    def test_question_all(self) -> None:
        assert _parse_qualifier("?all") == ("?", "all")

    @pytest.mark.unit
    def test_bare_mechanism_defaults_to_plus(self) -> None:
        assert _parse_qualifier("all") == ("+", "all")

    @pytest.mark.unit
    def test_plus_ip4(self) -> None:
        assert _parse_qualifier("+ip4:1.2.3.4") == ("+", "ip4:1.2.3.4")

    @pytest.mark.unit
    def test_minus_include(self) -> None:
        assert _parse_qualifier("-include:example.com") == ("-", "include:example.com")

    @pytest.mark.unit
    def test_empty_string(self) -> None:
        assert _parse_qualifier("") == ("+", "")


# ===========================================================================
# _qualifier_result()
# ===========================================================================


class TestQualifierResult:
    @pytest.mark.unit
    def test_plus_returns_pass(self) -> None:
        assert _qualifier_result("+") == "pass"

    @pytest.mark.unit
    def test_minus_returns_fail(self) -> None:
        assert _qualifier_result("-") == "fail"

    @pytest.mark.unit
    def test_tilde_returns_softfail(self) -> None:
        assert _qualifier_result("~") == "softfail"

    @pytest.mark.unit
    def test_question_returns_neutral(self) -> None:
        assert _qualifier_result("?") == "neutral"

    @pytest.mark.unit
    def test_unknown_returns_neutral(self) -> None:
        assert _qualifier_result("X") == "neutral"


# ===========================================================================
# _parse_domain_cidr()
# ===========================================================================


class TestParseDomainCidr:
    @pytest.mark.unit
    def test_empty_suffix_returns_defaults(self) -> None:
        domain, p4, p6 = _parse_domain_cidr("", "default.com")
        assert domain == "default.com"
        assert p4 == 32
        assert p6 == 128

    @pytest.mark.unit
    def test_colon_domain(self) -> None:
        domain, p4, p6 = _parse_domain_cidr(":other.com", "default.com")
        assert domain == "other.com"
        assert p4 == 32
        assert p6 == 128

    @pytest.mark.unit
    def test_slash_prefix4(self) -> None:
        domain, p4, p6 = _parse_domain_cidr("/24", "default.com")
        assert domain == "default.com"
        assert p4 == 24
        assert p6 == 128

    @pytest.mark.unit
    def test_double_slash_prefix6(self) -> None:
        domain, p4, p6 = _parse_domain_cidr("//64", "default.com")
        assert domain == "default.com"
        assert p4 == 32
        assert p6 == 64

    @pytest.mark.unit
    def test_combined_domain_prefix4_prefix6(self) -> None:
        domain, p4, p6 = _parse_domain_cidr(":custom.com/24//64", "default.com")
        assert domain == "custom.com"
        assert p4 == 24
        assert p6 == 64

    @pytest.mark.unit
    def test_prefix4_only_no_domain(self) -> None:
        """When only /prefix4 is given with no domain, default is used."""
        domain, p4, p6 = _parse_domain_cidr("/16", "fallback.com")
        assert domain == "fallback.com"
        assert p4 == 16
        assert p6 == 128

    @pytest.mark.unit
    def test_domain_with_prefix4_no_prefix6(self) -> None:
        domain, p4, p6 = _parse_domain_cidr(":test.org/28", "default.com")
        assert domain == "test.org"
        assert p4 == 28
        assert p6 == 128


# ===========================================================================
# _SpfState.count_dns_lookup()
# ===========================================================================


class TestSpfStateDnsLookup:
    @pytest.mark.unit
    def test_increments_counter(self) -> None:
        state = _SpfState()
        assert state.dns_lookups == 0
        state.count_dns_lookup()
        assert state.dns_lookups == 1

    @pytest.mark.unit
    def test_returns_none_before_limit(self) -> None:
        state = _SpfState()
        for _ in range(10):
            result = state.count_dns_lookup()
            assert result is None

    @pytest.mark.unit
    def test_returns_permerror_at_eleven(self) -> None:
        state = _SpfState()
        for _ in range(10):
            state.count_dns_lookup()
        # 11th lookup should trigger permerror
        result = state.count_dns_lookup()
        assert result == "permerror"

    @pytest.mark.unit
    def test_returns_permerror_beyond_limit(self) -> None:
        state = _SpfState()
        for _ in range(15):
            state.count_dns_lookup()
        result = state.count_dns_lookup()
        assert result == "permerror"


# ===========================================================================
# _SpfState.count_void_lookup()
# ===========================================================================


class TestSpfStateVoidLookup:
    @pytest.mark.unit
    def test_returns_none_before_limit(self) -> None:
        state = _SpfState()
        assert state.count_void_lookup() is None
        assert state.count_void_lookup() is None

    @pytest.mark.unit
    def test_returns_permerror_at_three(self) -> None:
        state = _SpfState()
        state.count_void_lookup()  # 1
        state.count_void_lookup()  # 2
        result = state.count_void_lookup()  # 3 → exceeds limit of 2
        assert result == "permerror"

    @pytest.mark.unit
    def test_counter_tracks_correctly(self) -> None:
        state = _SpfState()
        assert state.void_lookups == 0
        state.count_void_lookup()
        assert state.void_lookups == 1
