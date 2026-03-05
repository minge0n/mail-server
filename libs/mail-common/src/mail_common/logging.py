"""Structured JSON logging for all mail-server services.

Includes sensitive-data masking (8C-01b) applied automatically by the
JsonFormatter so that passwords, API keys, tokens, and other credentials
are never emitted to log output in plaintext.
"""

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

# ---------------------------------------------------------------------------
# Sensitive-data masking (Phase 8C-01b)
# ---------------------------------------------------------------------------

# Field names whose values must be fully masked.
_SENSITIVE_FIELDS: frozenset[str] = frozenset(
    {
        "password",
        "credential",
        "secret",
        "token",
        "key",
        "authorization",
        "cookie",
        "hashed_key",
        "key_prefix",
        "client_secret",
        "access_token",
        "refresh_token",
        "id_token",
        "sasl_data",
    }
)

# Pre-compiled pattern to detect API key format (ms_ prefix).
_API_KEY_RE = re.compile(r"^ms_.{4,}")


def mask_sensitive(data: dict[str, Any]) -> dict[str, Any]:
    """Return a deep copy of *data* with sensitive field values masked.

    Rules:
    - Fields whose lowercase name matches an entry in the denylist are
      replaced with ``"***"``.
    - String values that look like API keys (``ms_`` prefix, length > 8)
      are truncated to the first 8 characters plus ``"***"``.
    - Nested dicts are processed recursively.
    - Lists are iterated; any dict elements inside are also processed.

    Args:
        data: Dictionary (typically log extra fields or request payload).

    Returns:
        A new dict with sensitive values masked.  The original is not mutated.
    """
    result: dict[str, Any] = {}
    for field, value in data.items():
        field_lower = field.lower()

        # Check denylist
        if field_lower in _SENSITIVE_FIELDS:
            if isinstance(value, str) and _API_KEY_RE.match(value):
                result[field] = value[:8] + "***"
            else:
                result[field] = "***"
            continue

        # Recurse into nested structures
        if isinstance(value, dict):
            result[field] = mask_sensitive(value)
        elif isinstance(value, list):
            result[field] = [
                mask_sensitive(item) if isinstance(item, dict) else item for item in value
            ]
        else:
            result[field] = value

    return result


# ---------------------------------------------------------------------------
# JSON formatter
# ---------------------------------------------------------------------------

# Extra fields to propagate from LogRecord into the JSON envelope.
_EXTRA_FIELDS = ("session_id", "correlation_id", "user_id", "request_id")


class JsonFormatter(logging.Formatter):
    """Formats log records as JSON for Docker log collection.

    Automatically applies ``mask_sensitive`` to extra fields so that
    credentials, tokens, and API keys are never emitted in plaintext.
    """

    def __init__(self, service_name: str = "unknown") -> None:
        super().__init__()
        self.service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        log_entry: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "service": self.service_name,
            "logger": record.name,
            "message": record.getMessage(),
        }

        if record.exc_info and record.exc_info[1]:
            log_entry["exception"] = self.formatException(record.exc_info)

        # Collect extra fields
        extras: dict[str, Any] = {}
        for key in _EXTRA_FIELDS:
            value = getattr(record, key, None)
            if value is not None:
                extras[key] = value

        # Also pick up any ad-hoc extra fields attached by the caller
        # (e.g., logger.info("...", extra={"credential": "..."})).
        _standard_attrs = {
            "name",
            "msg",
            "args",
            "created",
            "relativeCreated",
            "exc_info",
            "exc_text",
            "stack_info",
            "lineno",
            "funcName",
            "pathname",
            "filename",
            "module",
            "levelno",
            "levelname",
            "thread",
            "threadName",
            "process",
            "processName",
            "msecs",
            "message",
            "taskName",
        }
        for key, value in record.__dict__.items():
            if key.startswith("_") or key in _standard_attrs or key in extras:
                continue
            extras[key] = value

        # Mask sensitive data before serialization
        if extras:
            masked = mask_sensitive(extras)
            log_entry.update(masked)

        return json.dumps(log_entry)


def setup_logging(
    service_name: str,
    level: str = "INFO",
) -> None:
    """Configure structured JSON logging for a service.

    Args:
        service_name: Name of the service (e.g., 'smtp-inbound', 'auth').
        level: Log level string (DEBUG, INFO, WARNING, ERROR, CRITICAL).
    """
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Remove existing handlers
    root_logger.handlers.clear()

    # Add JSON handler to stdout
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(service_name=service_name))
    root_logger.addHandler(handler)

    # Suppress noisy third-party loggers
    logging.getLogger("aiokafka").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
