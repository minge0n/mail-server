"""Unit tests for mail_common.exceptions module."""

import pytest

from mail_common.exceptions import (
    AuthenticationError,
    AuthorizationError,
    ConfigError,
    DomainNotFoundError,
    MailServerError,
    MessageTooLargeError,
    ProtocolError,
    RecipientNotFoundError,
    StorageError,
)

# ---------------------------------------------------------------------------
# MailServerError (base)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestMailServerError:
    """Tests for the MailServerError base exception."""

    def test_default_instantiation(self) -> None:
        err = MailServerError()
        assert str(err) == ""
        assert err.code == ""

    def test_custom_message_and_code(self) -> None:
        err = MailServerError("something broke", code="CUSTOM")
        assert str(err) == "something broke"
        assert err.code == "CUSTOM"

    def test_is_exception(self) -> None:
        assert issubclass(MailServerError, Exception)

    def test_can_be_raised_and_caught(self) -> None:
        with pytest.raises(MailServerError, match="test"):
            raise MailServerError("test", code="X")


# ---------------------------------------------------------------------------
# Inheritance hierarchy
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestInheritanceHierarchy:
    """All concrete exceptions must extend MailServerError."""

    @pytest.mark.parametrize(
        "exc_class",
        [
            AuthenticationError,
            AuthorizationError,
            RecipientNotFoundError,
            DomainNotFoundError,
            StorageError,
            MessageTooLargeError,
            ProtocolError,
            ConfigError,
        ],
    )
    def test_subclass_of_mail_server_error(self, exc_class: type) -> None:
        assert issubclass(exc_class, MailServerError)

    @pytest.mark.parametrize(
        "exc_class",
        [
            AuthenticationError,
            AuthorizationError,
            RecipientNotFoundError,
            DomainNotFoundError,
            StorageError,
            MessageTooLargeError,
            ProtocolError,
            ConfigError,
        ],
    )
    def test_can_be_caught_as_mail_server_error(self, exc_class: type) -> None:
        with pytest.raises(MailServerError):
            raise exc_class()


# ---------------------------------------------------------------------------
# AuthenticationError
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestAuthenticationError:
    def test_default_message(self) -> None:
        err = AuthenticationError()
        assert str(err) == "Authentication failed"
        assert err.code == "AUTH_FAILED"

    def test_custom_message(self) -> None:
        err = AuthenticationError("Invalid token")
        assert str(err) == "Invalid token"
        assert err.code == "AUTH_FAILED"


# ---------------------------------------------------------------------------
# AuthorizationError
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestAuthorizationError:
    def test_default_message(self) -> None:
        err = AuthorizationError()
        assert str(err) == "Permission denied"
        assert err.code == "AUTHZ_DENIED"

    def test_custom_message(self) -> None:
        err = AuthorizationError("Cannot delete domain")
        assert str(err) == "Cannot delete domain"
        assert err.code == "AUTHZ_DENIED"


# ---------------------------------------------------------------------------
# RecipientNotFoundError
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRecipientNotFoundError:
    def test_default_empty_address(self) -> None:
        err = RecipientNotFoundError()
        assert str(err) == "Recipient not found: "
        assert err.code == "RECIPIENT_NOT_FOUND"

    def test_with_address(self) -> None:
        err = RecipientNotFoundError("user@example.com")
        assert str(err) == "Recipient not found: user@example.com"
        assert err.code == "RECIPIENT_NOT_FOUND"


# ---------------------------------------------------------------------------
# DomainNotFoundError
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDomainNotFoundError:
    def test_default_empty_domain(self) -> None:
        err = DomainNotFoundError()
        assert str(err) == "Domain not found: "
        assert err.code == "DOMAIN_NOT_FOUND"

    def test_with_domain(self) -> None:
        err = DomainNotFoundError("example.com")
        assert str(err) == "Domain not found: example.com"
        assert err.code == "DOMAIN_NOT_FOUND"


# ---------------------------------------------------------------------------
# StorageError
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestStorageError:
    def test_default_message(self) -> None:
        err = StorageError()
        assert str(err) == "Storage operation failed"
        assert err.code == "STORAGE_ERROR"

    def test_custom_message(self) -> None:
        err = StorageError("Disk full")
        assert str(err) == "Disk full"
        assert err.code == "STORAGE_ERROR"


# ---------------------------------------------------------------------------
# MessageTooLargeError
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestMessageTooLargeError:
    def test_default_zeros(self) -> None:
        err = MessageTooLargeError()
        assert str(err) == "Message size 0 exceeds limit 0"
        assert err.code == "MESSAGE_TOO_LARGE"

    def test_with_size_and_limit(self) -> None:
        err = MessageTooLargeError(size=52_428_800, limit=26_214_400)
        assert str(err) == "Message size 52428800 exceeds limit 26214400"
        assert err.code == "MESSAGE_TOO_LARGE"

    def test_str_output_contains_both_values(self) -> None:
        err = MessageTooLargeError(size=100, limit=50)
        text = str(err)
        assert "100" in text
        assert "50" in text


# ---------------------------------------------------------------------------
# ProtocolError
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestProtocolError:
    def test_default_message(self) -> None:
        err = ProtocolError()
        assert str(err) == "Protocol error"
        assert err.code == "PROTOCOL_ERROR"

    def test_custom_message(self) -> None:
        err = ProtocolError("Bad EHLO sequence")
        assert str(err) == "Bad EHLO sequence"
        assert err.code == "PROTOCOL_ERROR"


# ---------------------------------------------------------------------------
# ConfigError
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestConfigError:
    def test_default_message(self) -> None:
        err = ConfigError()
        assert str(err) == "Configuration error"
        assert err.code == "CONFIG_ERROR"

    def test_custom_message(self) -> None:
        err = ConfigError("Missing JWT secret")
        assert str(err) == "Missing JWT secret"
        assert err.code == "CONFIG_ERROR"


# ---------------------------------------------------------------------------
# Code attribute completeness — ensure all 8 codes are distinct
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestCodeUniqueness:
    def test_all_codes_are_distinct(self) -> None:
        codes = [
            AuthenticationError().code,
            AuthorizationError().code,
            RecipientNotFoundError().code,
            DomainNotFoundError().code,
            StorageError().code,
            MessageTooLargeError().code,
            ProtocolError().code,
            ConfigError().code,
        ]
        assert len(codes) == len(set(codes)) == 8

    def test_expected_code_values(self) -> None:
        expected = {
            AuthenticationError: "AUTH_FAILED",
            AuthorizationError: "AUTHZ_DENIED",
            RecipientNotFoundError: "RECIPIENT_NOT_FOUND",
            DomainNotFoundError: "DOMAIN_NOT_FOUND",
            StorageError: "STORAGE_ERROR",
            MessageTooLargeError: "MESSAGE_TOO_LARGE",
            ProtocolError: "PROTOCOL_ERROR",
            ConfigError: "CONFIG_ERROR",
        }
        for cls, code in expected.items():
            assert cls().code == code
