"""Unit tests for mail_common.metrics module — Prometheus formatting and type inference.

Only tests that do NOT require Redis (pure functions + data structures).
MetricsCollector and gather_all_metrics are async/Redis-dependent and
belong in integration tests.
"""

import pytest

from mail_common.metrics import (
    ALL_SERVICES,
    PREDEFINED_METRICS,
    _infer_type,
    format_prometheus,
)

# ===================================================================
# PREDEFINED_METRICS structure
# ===================================================================


@pytest.mark.unit
class TestPredefinedMetrics:
    """Validate the PREDEFINED_METRICS constant."""

    def test_is_dict(self) -> None:
        assert isinstance(PREDEFINED_METRICS, dict)

    def test_expected_services_present(self) -> None:
        expected = {"smtp_inbound", "smtp_outbound", "imap", "filter", "auth"}
        assert set(PREDEFINED_METRICS.keys()) == expected

    def test_each_service_has_metrics(self) -> None:
        for service, metrics in PREDEFINED_METRICS.items():
            assert isinstance(metrics, list), f"{service} metrics should be a list"
            assert len(metrics) > 0, f"{service} should have at least one metric"

    def test_smtp_inbound_metrics(self) -> None:
        expected = ["connections", "messages_received", "rejections", "bytes_received"]
        assert PREDEFINED_METRICS["smtp_inbound"] == expected

    def test_smtp_outbound_metrics(self) -> None:
        expected = ["messages_sent", "send_success", "send_failure", "send_retry", "queue_length"]
        assert PREDEFINED_METRICS["smtp_outbound"] == expected

    def test_imap_metrics(self) -> None:
        expected = ["active_sessions", "fetch_count", "idle_sessions"]
        assert PREDEFINED_METRICS["imap"] == expected

    def test_filter_metrics(self) -> None:
        expected = ["messages_processed", "spam_detected", "quarantined", "rejected"]
        assert PREDEFINED_METRICS["filter"] == expected

    def test_auth_metrics(self) -> None:
        expected = ["login_attempts", "login_success", "login_failure"]
        assert PREDEFINED_METRICS["auth"] == expected

    def test_all_metric_names_are_strings(self) -> None:
        for service, metrics in PREDEFINED_METRICS.items():
            for metric in metrics:
                assert isinstance(metric, str), f"{service}.{metric} should be a string"


# ===================================================================
# ALL_SERVICES
# ===================================================================


@pytest.mark.unit
class TestAllServices:
    def test_is_list(self) -> None:
        assert isinstance(ALL_SERVICES, list)

    def test_matches_predefined_keys(self) -> None:
        assert set(ALL_SERVICES) == set(PREDEFINED_METRICS.keys())

    def test_length(self) -> None:
        assert len(ALL_SERVICES) == 5


# ===================================================================
# _infer_type
# ===================================================================


@pytest.mark.unit
class TestInferType:
    """Tests for the _infer_type() helper."""

    # Gauge keywords: active, length, idle, queue

    def test_active_sessions_is_gauge(self) -> None:
        assert _infer_type("imap", "active_sessions") == "gauge"

    def test_queue_length_is_gauge(self) -> None:
        assert _infer_type("smtp_outbound", "queue_length") == "gauge"

    def test_idle_sessions_is_gauge(self) -> None:
        assert _infer_type("imap", "idle_sessions") == "gauge"

    def test_active_connections_is_gauge(self) -> None:
        assert _infer_type("smtp_inbound", "active_connections") == "gauge"

    def test_queue_in_name_is_gauge(self) -> None:
        assert _infer_type("any", "some_queue_metric") == "gauge"

    # Counters (everything else)

    def test_connections_is_counter(self) -> None:
        assert _infer_type("smtp_inbound", "connections") == "counter"

    def test_messages_received_is_counter(self) -> None:
        assert _infer_type("smtp_inbound", "messages_received") == "counter"

    def test_login_attempts_is_counter(self) -> None:
        assert _infer_type("auth", "login_attempts") == "counter"

    def test_send_success_is_counter(self) -> None:
        assert _infer_type("smtp_outbound", "send_success") == "counter"

    def test_spam_detected_is_counter(self) -> None:
        assert _infer_type("filter", "spam_detected") == "counter"

    def test_rejections_is_counter(self) -> None:
        assert _infer_type("smtp_inbound", "rejections") == "counter"

    def test_bytes_received_is_counter(self) -> None:
        assert _infer_type("smtp_inbound", "bytes_received") == "counter"

    def test_fetch_count_is_counter(self) -> None:
        assert _infer_type("imap", "fetch_count") == "counter"

    def test_service_name_does_not_affect_type(self) -> None:
        """_infer_type only looks at the metric name, not the service name."""
        assert _infer_type("anything", "connections") == "counter"
        assert _infer_type("anything", "active_foo") == "gauge"


# ===================================================================
# format_prometheus
# ===================================================================


@pytest.mark.unit
class TestFormatPrometheus:
    """Tests for the format_prometheus() function."""

    def test_empty_metrics(self) -> None:
        assert format_prometheus({}) == ""

    def test_empty_service_metrics(self) -> None:
        assert format_prometheus({"smtp_inbound": {}}) == ""

    def test_single_counter_metric(self) -> None:
        metrics = {"smtp_inbound": {"connections": 42}}
        result = format_prometheus(metrics)
        assert "# HELP mail_server_smtp_inbound_connections Auto-collected metric" in result
        assert "# TYPE mail_server_smtp_inbound_connections counter" in result
        assert "mail_server_smtp_inbound_connections 42" in result

    def test_single_gauge_metric(self) -> None:
        metrics = {"imap": {"active_sessions": 10}}
        result = format_prometheus(metrics)
        assert "# TYPE mail_server_imap_active_sessions gauge" in result
        assert "mail_server_imap_active_sessions 10" in result

    def test_multiple_metrics_single_service(self) -> None:
        metrics = {"auth": {"login_attempts": 100, "login_success": 95, "login_failure": 5}}
        result = format_prometheus(metrics)
        lines = result.strip().split("\n")
        # Each metric produces 3 lines (HELP, TYPE, value)
        assert len(lines) == 9  # 3 metrics × 3 lines

    def test_multiple_services(self) -> None:
        metrics = {
            "smtp_inbound": {"connections": 50},
            "auth": {"login_attempts": 10},
        }
        result = format_prometheus(metrics)
        assert "mail_server_smtp_inbound_connections 50" in result
        assert "mail_server_auth_login_attempts 10" in result

    def test_output_ends_with_newline(self) -> None:
        metrics = {"auth": {"login_attempts": 1}}
        result = format_prometheus(metrics)
        assert result.endswith("\n")

    def test_float_value(self) -> None:
        metrics = {"filter": {"spam_detected": 3.5}}
        result = format_prometheus(metrics)
        assert "mail_server_filter_spam_detected 3.5" in result

    def test_services_sorted(self) -> None:
        metrics = {
            "smtp_outbound": {"messages_sent": 1},
            "auth": {"login_attempts": 2},
            "imap": {"fetch_count": 3},
        }
        result = format_prometheus(metrics)
        lines = result.strip().split("\n")
        # auth comes before imap, which comes before smtp_outbound
        auth_idx = next(i for i, line in enumerate(lines) if "auth" in line)
        imap_idx = next(i for i, line in enumerate(lines) if "imap" in line)
        smtp_idx = next(i for i, line in enumerate(lines) if "smtp_outbound" in line)
        assert auth_idx < imap_idx < smtp_idx

    def test_metrics_within_service_sorted(self) -> None:
        metrics = {"auth": {"login_success": 5, "login_attempts": 10, "login_failure": 2}}
        result = format_prometheus(metrics)
        lines = result.strip().split("\n")
        # Extract value lines (every 3rd line starting from index 2)
        value_lines = [lines[i] for i in range(2, len(lines), 3)]
        metric_names = [line.split(" ")[0] for line in value_lines]
        assert metric_names == sorted(metric_names)

    def test_fully_qualified_name_format(self) -> None:
        metrics = {"smtp_outbound": {"queue_length": 7}}
        result = format_prometheus(metrics)
        assert "mail_server_smtp_outbound_queue_length" in result

    def test_zero_value(self) -> None:
        metrics = {"filter": {"rejected": 0}}
        result = format_prometheus(metrics)
        assert "mail_server_filter_rejected 0" in result
