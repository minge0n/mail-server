"""Unit tests for filter_service.filters.rbl — RBL (Real-time Blackhole List) filter."""

from __future__ import annotations

import ipaddress

import pytest

from filter_service.filters.rbl import _reverse_ip

# ===========================================================================
# _reverse_ip()
# ===========================================================================


class TestReverseIp:
    @pytest.mark.unit
    def test_ipv4_reversal(self) -> None:
        ip = ipaddress.IPv4Address("1.2.3.4")
        assert _reverse_ip(ip) == "4.3.2.1"

    @pytest.mark.unit
    def test_ipv4_all_same_octets(self) -> None:
        ip = ipaddress.IPv4Address("10.10.10.10")
        assert _reverse_ip(ip) == "10.10.10.10"

    @pytest.mark.unit
    def test_ipv4_loopback(self) -> None:
        ip = ipaddress.IPv4Address("127.0.0.1")
        assert _reverse_ip(ip) == "1.0.0.127"

    @pytest.mark.unit
    def test_ipv6_returns_none(self) -> None:
        ip = ipaddress.IPv6Address("::1")
        assert _reverse_ip(ip) is None

    @pytest.mark.unit
    def test_ipv6_full_address_returns_none(self) -> None:
        ip = ipaddress.IPv6Address("2001:db8::1")
        assert _reverse_ip(ip) is None

    @pytest.mark.unit
    def test_ipv4_zero_address(self) -> None:
        ip = ipaddress.IPv4Address("0.0.0.0")
        assert _reverse_ip(ip) == "0.0.0.0"

    @pytest.mark.unit
    def test_ipv4_broadcast(self) -> None:
        ip = ipaddress.IPv4Address("255.255.255.255")
        assert _reverse_ip(ip) == "255.255.255.255"
