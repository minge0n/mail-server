"""Common exception hierarchy for all mail-server services."""


class MailServerError(Exception):
    """Top-level exception for the mail-server platform."""

    def __init__(self, message: str = "", code: str = "") -> None:
        self.code = code
        super().__init__(message)


class AuthenticationError(MailServerError):
    """Raised when authentication fails (invalid credentials, expired token, etc.)."""

    def __init__(self, message: str = "Authentication failed") -> None:
        super().__init__(message, code="AUTH_FAILED")


class AuthorizationError(MailServerError):
    """Raised when the user lacks required permissions (RBAC deny)."""

    def __init__(self, message: str = "Permission denied") -> None:
        super().__init__(message, code="AUTHZ_DENIED")


class RecipientNotFoundError(MailServerError):
    """Raised when recipient resolution fails (no mailbox, alias, or catch-all match)."""

    def __init__(self, address: str = "") -> None:
        super().__init__(f"Recipient not found: {address}", code="RECIPIENT_NOT_FOUND")


class DomainNotFoundError(MailServerError):
    """Raised when a referenced domain does not exist or is inactive."""

    def __init__(self, domain: str = "") -> None:
        super().__init__(f"Domain not found: {domain}", code="DOMAIN_NOT_FOUND")


class StorageError(MailServerError):
    """Raised on database or file system storage failures."""

    def __init__(self, message: str = "Storage operation failed") -> None:
        super().__init__(message, code="STORAGE_ERROR")


class MessageTooLargeError(MailServerError):
    """Raised when a message exceeds the configured size limit."""

    def __init__(self, size: int = 0, limit: int = 0) -> None:
        super().__init__(
            f"Message size {size} exceeds limit {limit}",
            code="MESSAGE_TOO_LARGE",
        )


class ProtocolError(MailServerError):
    """Raised on SMTP/IMAP protocol violations."""

    def __init__(self, message: str = "Protocol error") -> None:
        super().__init__(message, code="PROTOCOL_ERROR")


class ConfigError(MailServerError):
    """Raised on configuration loading or validation failures."""

    def __init__(self, message: str = "Configuration error") -> None:
        super().__init__(message, code="CONFIG_ERROR")
