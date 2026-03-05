"""Unit tests for auth_service.rbac.engine — pure helper functions.

Only tests module-level pure functions, NOT the async PolicyEngine class
(which requires DB + Redis and belongs in integration tests).
"""

from __future__ import annotations

from typing import Any

import pytest

from auth_service.rbac.engine import PolicyDecision, _statement_matches, _substitute_resources

# ===================================================================
# _substitute_resources
# ===================================================================


@pytest.mark.unit
class TestSubstituteResources:
    """Tests for _substitute_resources()."""

    def _vars(
        self,
        *,
        mailboxes: list[str] | None = None,
        user_id: str = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
        primary_email: str = "admin@example.com",
    ) -> dict[str, str | list[str]]:
        return {
            "${own_mailboxes}": mailboxes if mailboxes is not None else [],
            "${user.id}": user_id,
            "${user.primary_email}": primary_email,
        }

    def test_own_mailboxes_expansion(self) -> None:
        resources = ["mailbox:${own_mailboxes}"]
        variables = self._vars(mailboxes=["info@example.com", "admin@example.com"])
        result = _substitute_resources(resources, variables)
        assert result == ["mailbox:info@example.com", "mailbox:admin@example.com"]

    def test_own_mailboxes_empty_list(self) -> None:
        """Empty mailbox list produces no resources (effectively no match)."""
        resources = ["mailbox:${own_mailboxes}"]
        variables = self._vars(mailboxes=[])
        result = _substitute_resources(resources, variables)
        assert result == []

    def test_own_mailboxes_single(self) -> None:
        resources = ["mailbox:${own_mailboxes}"]
        variables = self._vars(mailboxes=["solo@example.com"])
        result = _substitute_resources(resources, variables)
        assert result == ["mailbox:solo@example.com"]

    def test_user_id_expansion(self) -> None:
        uid = "12345678-abcd-efab-cdef-123456789abc"
        resources = ["apikey:${user.id}:*"]
        variables = self._vars(user_id=uid)
        result = _substitute_resources(resources, variables)
        assert result == [f"apikey:{uid}:*"]

    def test_user_primary_email_expansion(self) -> None:
        resources = ["mailbox:${user.primary_email}"]
        variables = self._vars(primary_email="me@domain.com")
        result = _substitute_resources(resources, variables)
        assert result == ["mailbox:me@domain.com"]

    def test_no_variable_passthrough(self) -> None:
        """Resources without variables pass through unchanged."""
        resources = ["mailbox:*", "user:*", "*"]
        variables = self._vars()
        result = _substitute_resources(resources, variables)
        assert result == ["mailbox:*", "user:*", "*"]

    def test_missing_variable_passthrough(self) -> None:
        """Unknown ${...} patterns are NOT substituted — passed through literally."""
        resources = ["mailbox:${unknown_var}"]
        variables = self._vars()
        result = _substitute_resources(resources, variables)
        assert result == ["mailbox:${unknown_var}"]

    def test_mixed_resources(self) -> None:
        """Mix of variable and literal resources."""
        resources = [
            "mailbox:${own_mailboxes}",
            "apikey:${user.id}:*",
            "config:*",
        ]
        variables = self._vars(
            mailboxes=["a@example.com"],
            user_id="uid-123",
        )
        result = _substitute_resources(resources, variables)
        assert result == [
            "mailbox:a@example.com",
            "apikey:uid-123:*",
            "config:*",
        ]


# ===================================================================
# _statement_matches
# ===================================================================


@pytest.mark.unit
class TestStatementMatches:
    """Tests for _statement_matches()."""

    def test_action_wildcard_resource_wildcard(self) -> None:
        assert _statement_matches(["*"], ["*"], "users:create", "user:123") is True

    def test_action_wildcard_specific_resource(self) -> None:
        assert _statement_matches(["*"], ["user:123"], "users:create", "user:123") is True

    def test_specific_action_resource_wildcard(self) -> None:
        assert _statement_matches(["users:create"], ["*"], "users:create", "user:123") is True

    def test_both_match_exact(self) -> None:
        assert (
            _statement_matches(["users:create"], ["user:123"], "users:create", "user:123") is True
        )

    def test_action_mismatch(self) -> None:
        assert _statement_matches(["users:read"], ["*"], "users:create", "user:123") is False

    def test_resource_mismatch(self) -> None:
        assert (
            _statement_matches(["users:create"], ["user:456"], "users:create", "user:123") is False
        )

    def test_both_mismatch(self) -> None:
        assert _statement_matches(["users:read"], ["user:456"], "users:create", "user:123") is False

    def test_multiple_action_patterns_any_match(self) -> None:
        assert (
            _statement_matches(["users:read", "users:create"], ["*"], "users:create", "user:123")
            is True
        )

    def test_multiple_resource_patterns_any_match(self) -> None:
        assert (
            _statement_matches(
                ["users:create"], ["user:456", "user:123"], "users:create", "user:123"
            )
            is True
        )

    def test_prefix_wildcard_action(self) -> None:
        assert _statement_matches(["users:*"], ["*"], "users:delete", "user:123") is True

    def test_domain_wildcard_resource(self) -> None:
        assert (
            _statement_matches(
                ["mail:read"],
                ["mailbox:*@example.com"],
                "mail:read",
                "mailbox:info@example.com",
            )
            is True
        )

    def test_empty_action_patterns(self) -> None:
        assert _statement_matches([], ["*"], "users:create", "user:123") is False

    def test_empty_resource_patterns(self) -> None:
        assert _statement_matches(["*"], [], "users:create", "user:123") is False


# ===================================================================
# PolicyDecision dataclass
# ===================================================================


@pytest.mark.unit
class TestPolicyDecision:
    """Tests for PolicyDecision construction."""

    def test_basic_construction(self) -> None:
        d = PolicyDecision(allowed=True, reason="Explicit Allow")
        assert d.allowed is True
        assert d.reason == "Explicit Allow"
        assert d.matched_statement is None
        assert d.matched_policy is None
        assert d.matched_role is None

    def test_full_construction(self) -> None:
        stmt: dict[str, Any] = {
            "effect": "allow",
            "actions": ["*"],
            "resources": ["*"],
        }
        d = PolicyDecision(
            allowed=True,
            reason="Explicit Allow",
            matched_statement=stmt,
            matched_policy="FullAccess",
            matched_role="super_admin",
        )
        assert d.allowed is True
        assert d.matched_statement == stmt
        assert d.matched_policy == "FullAccess"
        assert d.matched_role == "super_admin"

    def test_deny_construction(self) -> None:
        d = PolicyDecision(allowed=False, reason="Explicit Deny")
        assert d.allowed is False
        assert d.reason == "Explicit Deny"

    def test_implicit_deny(self) -> None:
        d = PolicyDecision(
            allowed=False,
            reason="Implicit Deny (no matching allow statement)",
        )
        assert d.allowed is False
        assert "Implicit" in d.reason
