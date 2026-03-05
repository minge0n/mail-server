"""Unit tests for auth_service.rbac.validator — policy document validation."""

from __future__ import annotations

import pytest

from auth_service.rbac.validator import (
    KNOWN_ACTION_PREFIXES,
    VALID_EFFECTS,
    ValidationResult,
    validate_policy_document,
)

# ===================================================================
# validate_policy_document
# ===================================================================


@pytest.mark.unit
class TestValidatePolicyDocument:
    """Tests for validate_policy_document()."""

    def _valid_document(self) -> dict:
        """Return a minimal valid policy document."""
        return {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "Allow1",
                    "effect": "allow",
                    "actions": ["users:create"],
                    "resources": ["user:*"],
                }
            ],
        }

    def test_valid_document(self) -> None:
        result = validate_policy_document(self._valid_document())
        assert result.valid is True
        assert result.errors == []
        assert result.warnings == []

    def test_valid_document_with_deny(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {
                    "effect": "deny",
                    "actions": ["users:delete"],
                    "resources": ["user:*"],
                }
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is True

    def test_valid_document_multiple_statements(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {"effect": "allow", "actions": ["users:read"], "resources": ["user:*"]},
                {"effect": "deny", "actions": ["users:delete"], "resources": ["user:admin"]},
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is True
        assert result.errors == []

    def test_wildcard_action_no_warning(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {"effect": "allow", "actions": ["*"], "resources": ["*"]},
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is True
        assert result.warnings == []

    # --- Missing fields ---

    def test_missing_version(self) -> None:
        doc = {
            "statements": [
                {"effect": "allow", "actions": ["users:read"], "resources": ["user:*"]},
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("version" in e for e in result.errors)

    def test_version_not_string(self) -> None:
        doc = {
            "version": 123,
            "statements": [
                {"effect": "allow", "actions": ["users:read"], "resources": ["user:*"]},
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("version" in e and "string" in e for e in result.errors)

    def test_missing_statements(self) -> None:
        doc = {"version": "2025-01-01"}
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("statements" in e for e in result.errors)

    def test_statements_not_a_list(self) -> None:
        doc = {"version": "2025-01-01", "statements": "not a list"}
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("statements" in e and "list" in e for e in result.errors)

    def test_empty_statements_list(self) -> None:
        doc = {"version": "2025-01-01", "statements": []}
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("empty" in e.lower() or "not be empty" in e for e in result.errors)

    # --- Statement-level validation ---

    def test_invalid_effect(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {"effect": "permit", "actions": ["users:read"], "resources": ["user:*"]},
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("effect" in e and "permit" in e for e in result.errors)

    def test_missing_effect(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {"actions": ["users:read"], "resources": ["user:*"]},
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("effect" in e for e in result.errors)

    def test_missing_actions(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {"effect": "allow", "resources": ["user:*"]},
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("actions" in e for e in result.errors)

    def test_empty_actions(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {"effect": "allow", "actions": [], "resources": ["user:*"]},
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("actions" in e and "empty" in e.lower() for e in result.errors)

    def test_actions_not_list(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {"effect": "allow", "actions": "users:read", "resources": ["user:*"]},
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("actions" in e and "list" in e for e in result.errors)

    def test_missing_resources(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {"effect": "allow", "actions": ["users:read"]},
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("resources" in e for e in result.errors)

    def test_empty_resources(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {"effect": "allow", "actions": ["users:read"], "resources": []},
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("resources" in e and "empty" in e.lower() for e in result.errors)

    def test_resources_not_list(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {"effect": "allow", "actions": ["users:read"], "resources": "user:*"},
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("resources" in e and "list" in e for e in result.errors)

    def test_statement_not_a_dict(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": ["not a dict"],
        }
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("object" in e for e in result.errors)

    def test_sid_must_be_string(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": 123,
                    "effect": "allow",
                    "actions": ["users:read"],
                    "resources": ["user:*"],
                },
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("sid" in e for e in result.errors)

    def test_action_not_string_in_list(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {"effect": "allow", "actions": [123], "resources": ["user:*"]},
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("actions" in e and "string" in e for e in result.errors)

    def test_resource_not_string_in_list(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {"effect": "allow", "actions": ["users:read"], "resources": [42]},
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is False
        assert any("resources" in e and "string" in e for e in result.errors)

    # --- Warnings ---

    def test_unknown_action_namespace_produces_warning(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {
                    "effect": "allow",
                    "actions": ["banana:peel"],
                    "resources": ["banana:*"],
                },
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is True
        assert len(result.warnings) >= 1
        assert any("banana" in w for w in result.warnings)

    def test_action_without_namespace_prefix_produces_warning(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {
                    "effect": "allow",
                    "actions": ["noprefix"],
                    "resources": ["*"],
                },
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is True
        assert len(result.warnings) >= 1
        assert any("no namespace" in w for w in result.warnings)

    def test_known_namespace_no_warning(self) -> None:
        doc = {
            "version": "2025-01-01",
            "statements": [
                {
                    "effect": "allow",
                    "actions": ["users:create", "mail:send"],
                    "resources": ["*"],
                },
            ],
        }
        result = validate_policy_document(doc)
        assert result.valid is True
        assert result.warnings == []


# ===================================================================
# ValidationResult
# ===================================================================


@pytest.mark.unit
class TestValidationResult:
    """Tests for the ValidationResult dataclass."""

    def test_defaults(self) -> None:
        r = ValidationResult(valid=True)
        assert r.valid is True
        assert r.errors == []
        assert r.warnings == []

    def test_with_errors(self) -> None:
        r = ValidationResult(valid=False, errors=["err1", "err2"])
        assert r.valid is False
        assert len(r.errors) == 2


# ===================================================================
# KNOWN_ACTION_PREFIXES
# ===================================================================


@pytest.mark.unit
class TestKnownActionPrefixes:
    """Tests for KNOWN_ACTION_PREFIXES membership."""

    @pytest.mark.parametrize(
        "prefix",
        [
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
        ],
    )
    def test_expected_prefixes_present(self, prefix: str) -> None:
        assert prefix in KNOWN_ACTION_PREFIXES

    def test_unknown_prefix_not_present(self) -> None:
        assert "banana" not in KNOWN_ACTION_PREFIXES
        assert "admin" not in KNOWN_ACTION_PREFIXES

    def test_is_frozenset(self) -> None:
        assert isinstance(KNOWN_ACTION_PREFIXES, frozenset)


# ===================================================================
# VALID_EFFECTS
# ===================================================================


@pytest.mark.unit
class TestValidEffects:
    """Tests for VALID_EFFECTS membership."""

    def test_allow_and_deny(self) -> None:
        assert "allow" in VALID_EFFECTS
        assert "deny" in VALID_EFFECTS

    def test_nothing_else(self) -> None:
        assert {"allow", "deny"} == VALID_EFFECTS

    def test_is_frozenset(self) -> None:
        assert isinstance(VALID_EFFECTS, frozenset)
