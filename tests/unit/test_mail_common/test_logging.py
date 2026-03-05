"""Unit tests for mail_common.logging module — JSON formatting and sensitive-data masking."""

import json
import logging
import sys

import pytest

from mail_common.logging import JsonFormatter, mask_sensitive, setup_logging

# ===================================================================
# mask_sensitive
# ===================================================================


@pytest.mark.unit
class TestMaskSensitive:
    """Tests for the mask_sensitive() helper."""

    # -- Password / secret / token masking --

    def test_password_masked(self) -> None:
        result = mask_sensitive({"password": "supersecret"})
        assert result["password"] == "***"

    def test_token_masked(self) -> None:
        result = mask_sensitive({"token": "abc123"})
        assert result["token"] == "***"

    def test_secret_masked(self) -> None:
        result = mask_sensitive({"secret": "xyz"})
        assert result["secret"] == "***"

    def test_credential_masked(self) -> None:
        result = mask_sensitive({"credential": "some-cred"})
        assert result["credential"] == "***"

    def test_authorization_masked(self) -> None:
        result = mask_sensitive({"authorization": "Bearer xxx"})
        assert result["authorization"] == "***"

    def test_cookie_masked(self) -> None:
        result = mask_sensitive({"cookie": "session=abc"})
        assert result["cookie"] == "***"

    def test_hashed_key_masked(self) -> None:
        result = mask_sensitive({"hashed_key": "$argon2id$..."})
        assert result["hashed_key"] == "***"

    def test_client_secret_masked(self) -> None:
        result = mask_sensitive({"client_secret": "oidc-secret"})
        assert result["client_secret"] == "***"

    def test_access_token_masked(self) -> None:
        result = mask_sensitive({"access_token": "eyJhbG..."})
        assert result["access_token"] == "***"

    def test_refresh_token_masked(self) -> None:
        result = mask_sensitive({"refresh_token": "rt_abc"})
        assert result["refresh_token"] == "***"

    def test_id_token_masked(self) -> None:
        result = mask_sensitive({"id_token": "id_tok"})
        assert result["id_token"] == "***"

    def test_sasl_data_masked(self) -> None:
        result = mask_sensitive({"sasl_data": "AGFsaWNl..."})
        assert result["sasl_data"] == "***"

    # -- API key truncation --

    def test_api_key_truncated(self) -> None:
        """API key (ms_ prefix) in a sensitive field is truncated to 8 chars + ***."""
        result = mask_sensitive({"key": "ms_abcdef1234567890abcdef1234567890"})
        assert result["key"] == "ms_abcde***"

    def test_api_key_prefix_masked(self) -> None:
        result = mask_sensitive({"key_prefix": "ms_abcdef1234"})
        assert result["key_prefix"] == "ms_abcde***"

    def test_short_api_key_still_truncated(self) -> None:
        """An ms_ prefixed value with >= 4 chars after prefix still truncates."""
        result = mask_sensitive({"key": "ms_abcde"})
        assert result["key"] == "ms_abcde***"

    def test_sensitive_field_non_api_key_value(self) -> None:
        """A sensitive field with a non-ms_ value is fully masked."""
        result = mask_sensitive({"key": "regular_key_value"})
        assert result["key"] == "***"

    # -- Case-insensitive field matching --

    def test_case_insensitive_field(self) -> None:
        """Field name matching is case-insensitive (compared as lowercase)."""
        # The implementation lowercases the field name before checking
        result = mask_sensitive({"Password": "secret123"})
        # "Password".lower() == "password" → matches
        assert result["Password"] == "***"

    # -- Nested dict recursion --

    def test_nested_dict(self) -> None:
        data = {"auth": {"password": "secret", "username": "alice"}}
        result = mask_sensitive(data)
        assert result["auth"]["password"] == "***"
        assert result["auth"]["username"] == "alice"

    def test_deeply_nested(self) -> None:
        data = {"level1": {"level2": {"token": "jwt.token.here"}}}
        result = mask_sensitive(data)
        assert result["level1"]["level2"]["token"] == "***"

    # -- List handling --

    def test_list_with_dicts(self) -> None:
        data = {
            "items": [
                {"password": "pw1", "name": "a"},
                {"password": "pw2", "name": "b"},
            ]
        }
        result = mask_sensitive(data)
        assert result["items"][0]["password"] == "***"
        assert result["items"][0]["name"] == "a"
        assert result["items"][1]["password"] == "***"

    def test_list_with_non_dict_elements(self) -> None:
        data = {"tags": ["info", "debug", "warning"]}
        result = mask_sensitive(data)
        assert result["tags"] == ["info", "debug", "warning"]

    def test_mixed_list(self) -> None:
        data = {"mixed": [42, {"secret": "s"}, "hello"]}
        result = mask_sensitive(data)
        assert result["mixed"][0] == 42
        assert result["mixed"][1]["secret"] == "***"
        assert result["mixed"][2] == "hello"

    # -- Non-sensitive passthrough --

    def test_non_sensitive_passthrough(self) -> None:
        data = {"username": "alice", "email": "alice@example.com", "count": 42}
        result = mask_sensitive(data)
        assert result == data

    # -- Original not mutated --

    def test_original_not_mutated(self) -> None:
        data = {"password": "original"}
        result = mask_sensitive(data)
        assert data["password"] == "original"
        assert result["password"] == "***"

    # -- Empty dict --

    def test_empty_dict(self) -> None:
        assert mask_sensitive({}) == {}


# ===================================================================
# JsonFormatter
# ===================================================================


@pytest.mark.unit
class TestJsonFormatter:
    """Tests for the JsonFormatter log formatter."""

    def _make_record(
        self,
        msg: str = "test message",
        level: int = logging.INFO,
        **extra: object,
    ) -> logging.LogRecord:
        """Create a LogRecord with optional extra fields."""
        record = logging.LogRecord(
            name="test.logger",
            level=level,
            pathname="test.py",
            lineno=1,
            msg=msg,
            args=(),
            exc_info=None,
        )
        for k, v in extra.items():
            setattr(record, k, v)
        return record

    def test_output_is_valid_json(self) -> None:
        formatter = JsonFormatter(service_name="test-service")
        record = self._make_record()
        output = formatter.format(record)
        parsed = json.loads(output)
        assert isinstance(parsed, dict)

    def test_required_fields(self) -> None:
        formatter = JsonFormatter(service_name="auth")
        record = self._make_record("hello world", logging.WARNING)
        parsed = json.loads(formatter.format(record))

        assert "timestamp" in parsed
        assert parsed["level"] == "WARNING"
        assert parsed["service"] == "auth"
        assert parsed["logger"] == "test.logger"
        assert parsed["message"] == "hello world"

    def test_service_name(self) -> None:
        formatter = JsonFormatter(service_name="smtp-inbound")
        record = self._make_record()
        parsed = json.loads(formatter.format(record))
        assert parsed["service"] == "smtp-inbound"

    def test_extra_fields_included(self) -> None:
        formatter = JsonFormatter(service_name="test")
        record = self._make_record(session_id="sess-123", correlation_id="corr-456")
        parsed = json.loads(formatter.format(record))
        assert parsed["session_id"] == "sess-123"
        assert parsed["correlation_id"] == "corr-456"

    def test_sensitive_extras_masked(self) -> None:
        formatter = JsonFormatter(service_name="test")
        record = self._make_record(password="secret123", username="alice")
        parsed = json.loads(formatter.format(record))
        assert parsed["password"] == "***"
        assert parsed["username"] == "alice"

    def test_api_key_in_extras_truncated(self) -> None:
        formatter = JsonFormatter(service_name="test")
        record = self._make_record(key="ms_abcdef1234567890")
        parsed = json.loads(formatter.format(record))
        assert parsed["key"] == "ms_abcde***"

    def test_exception_info_included(self) -> None:
        formatter = JsonFormatter(service_name="test")
        try:
            raise ValueError("boom")
        except ValueError:
            record = self._make_record()
            record.exc_info = sys.exc_info()

        parsed = json.loads(formatter.format(record))
        assert "exception" in parsed
        assert "ValueError" in parsed["exception"]
        assert "boom" in parsed["exception"]

    def test_default_service_name(self) -> None:
        formatter = JsonFormatter()
        record = self._make_record()
        parsed = json.loads(formatter.format(record))
        assert parsed["service"] == "unknown"

    def test_ad_hoc_extras(self) -> None:
        """Extra fields set directly on the record should appear in output."""
        formatter = JsonFormatter(service_name="test")
        record = self._make_record()
        record.request_id = "req-789"  # type: ignore[attr-defined]
        parsed = json.loads(formatter.format(record))
        assert parsed["request_id"] == "req-789"

    def test_user_id_extra(self) -> None:
        formatter = JsonFormatter(service_name="test")
        record = self._make_record(user_id="user-001")
        parsed = json.loads(formatter.format(record))
        assert parsed["user_id"] == "user-001"


# ===================================================================
# setup_logging
# ===================================================================


@pytest.mark.unit
class TestSetupLogging:
    """Tests for setup_logging() — root logger configuration."""

    def test_root_logger_configured(self) -> None:
        setup_logging("test-svc", level="DEBUG")
        root = logging.getLogger()

        assert root.level == logging.DEBUG
        assert len(root.handlers) == 1

        handler = root.handlers[0]
        assert isinstance(handler, logging.StreamHandler)
        assert isinstance(handler.formatter, JsonFormatter)
        assert handler.formatter.service_name == "test-svc"

    def test_clears_existing_handlers(self) -> None:
        root = logging.getLogger()
        root.addHandler(logging.StreamHandler())
        root.addHandler(logging.StreamHandler())
        assert len(root.handlers) >= 2

        setup_logging("svc")
        assert len(root.handlers) == 1

    def test_level_string_parsing(self) -> None:
        setup_logging("svc", level="ERROR")
        root = logging.getLogger()
        assert root.level == logging.ERROR

    def test_case_insensitive_level(self) -> None:
        setup_logging("svc", level="warning")
        root = logging.getLogger()
        assert root.level == logging.WARNING

    def test_suppresses_noisy_loggers(self) -> None:
        setup_logging("svc")
        assert logging.getLogger("aiokafka").level == logging.WARNING
        assert logging.getLogger("sqlalchemy.engine").level == logging.WARNING

    def test_handler_writes_to_stdout(self) -> None:
        setup_logging("svc")
        root = logging.getLogger()
        handler = root.handlers[0]
        assert isinstance(handler, logging.StreamHandler)
        assert handler.stream is sys.stdout
