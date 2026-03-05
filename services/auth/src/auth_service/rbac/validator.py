"""Policy document validator for RBAC policy JSON structures.

Validates the structure of Policy.document JSON against the expected schema:
- Required ``version`` field.
- Required ``statements`` array (non-empty).
- Each statement must have ``effect`` (allow|deny), ``actions`` (non-empty list),
  and ``resources`` (non-empty list).
- Unknown actions produce a warning log but are not rejected (extensibility).

See .plans/rbac-system.md for full specification.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

# Known action prefixes. Unknown prefixes produce a warning but are allowed.
KNOWN_ACTION_PREFIXES = frozenset(
    {
        "users",
        "domains",
        "config",
        "mailbox",
        "mail",
        "aliases",
        "queue",
        "filters",
        "system",
        "roles",
        "policies",
        "apikey",
    }
)

VALID_EFFECTS = frozenset({"allow", "deny"})


@dataclass
class ValidationResult:
    """Result of policy document validation."""

    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def validate_policy_document(document: dict[str, Any]) -> ValidationResult:
    """Validate a policy JSON document structure.

    Args:
        document: The policy document dict to validate.

    Returns:
        A ValidationResult with validity status, errors, and warnings.
    """
    errors: list[str] = []
    warnings: list[str] = []

    # Check version field
    if "version" not in document:
        errors.append("Missing required field: 'version'")
    elif not isinstance(document["version"], str):
        errors.append("Field 'version' must be a string")

    # Check statements field
    if "statements" not in document:
        errors.append("Missing required field: 'statements'")
        return ValidationResult(valid=False, errors=errors, warnings=warnings)

    statements = document["statements"]
    if not isinstance(statements, list):
        errors.append("Field 'statements' must be a list")
        return ValidationResult(valid=False, errors=errors, warnings=warnings)

    if len(statements) == 0:
        errors.append("Field 'statements' must not be empty")
        return ValidationResult(valid=False, errors=errors, warnings=warnings)

    # Validate each statement
    for idx, stmt in enumerate(statements):
        prefix = f"statements[{idx}]"

        if not isinstance(stmt, dict):
            errors.append(f"{prefix}: must be an object")
            continue

        # effect (required)
        if "effect" not in stmt:
            errors.append(f"{prefix}: missing required field 'effect'")
        elif stmt["effect"] not in VALID_EFFECTS:
            errors.append(
                f"{prefix}: invalid effect '{stmt['effect']}' — must be 'allow' or 'deny'"
            )

        # actions (required, non-empty list)
        if "actions" not in stmt:
            errors.append(f"{prefix}: missing required field 'actions'")
        else:
            actions = stmt["actions"]
            if not isinstance(actions, list):
                errors.append(f"{prefix}: field 'actions' must be a list")
            elif len(actions) == 0:
                errors.append(f"{prefix}: field 'actions' must not be empty")
            else:
                for action in actions:
                    if not isinstance(action, str):
                        errors.append(f"{prefix}: all actions must be strings")
                        break
                    _check_known_action(action, prefix, warnings)

        # resources (required, non-empty list)
        if "resources" not in stmt:
            errors.append(f"{prefix}: missing required field 'resources'")
        else:
            resources = stmt["resources"]
            if not isinstance(resources, list):
                errors.append(f"{prefix}: field 'resources' must be a list")
            elif len(resources) == 0:
                errors.append(f"{prefix}: field 'resources' must not be empty")
            else:
                for resource in resources:
                    if not isinstance(resource, str):
                        errors.append(f"{prefix}: all resources must be strings")
                        break

        # sid (optional)
        if "sid" in stmt and not isinstance(stmt["sid"], str):
            errors.append(f"{prefix}: field 'sid' must be a string if present")

    is_valid = len(errors) == 0

    if warnings:
        for w in warnings:
            logger.warning("Policy validation warning: %s", w)

    return ValidationResult(valid=is_valid, errors=errors, warnings=warnings)


def _check_known_action(action: str, prefix: str, warnings: list[str]) -> None:
    """Check if an action uses a known prefix and warn if not.

    Args:
        action: The action string (e.g., ``users:create``).
        prefix: The log prefix for the statement.
        warnings: List to append warnings to.
    """
    if action == "*":
        return

    if ":" not in action:
        warnings.append(f"{prefix}: action '{action}' has no namespace prefix")
        return

    namespace = action.split(":")[0]
    if namespace not in KNOWN_ACTION_PREFIXES:
        warnings.append(
            f"{prefix}: action '{action}' uses unknown namespace '{namespace}' "
            f"(known: {', '.join(sorted(KNOWN_ACTION_PREFIXES))})"
        )
