"""Unit tests for imap_server.session — RBAC context, state machine, and command tables."""

from __future__ import annotations

import uuid

import pytest

from imap_server.session import (
    COMMANDS_BY_STATE,
    ImapState,
    RbacContext,
)

# ---------------------------------------------------------------------------
# ImapState enum
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestImapState:
    """Tests for ImapState enum values."""

    def test_not_authenticated(self) -> None:
        assert ImapState.NOT_AUTHENTICATED.value == "not_authenticated"

    def test_authenticated(self) -> None:
        assert ImapState.AUTHENTICATED.value == "authenticated"

    def test_selected(self) -> None:
        assert ImapState.SELECTED.value == "selected"

    def test_logout(self) -> None:
        assert ImapState.LOGOUT.value == "logout"

    def test_four_states(self) -> None:
        assert len(ImapState) == 4


# ---------------------------------------------------------------------------
# RbacContext._matches  (static method)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRbacMatches:
    """Tests for RbacContext._matches() wildcard pattern matching."""

    def test_exact_match(self) -> None:
        assert RbacContext._matches("mail:read", "mail:read") is True

    def test_exact_mismatch(self) -> None:
        assert RbacContext._matches("mail:read", "mail:send") is False

    def test_full_wildcard(self) -> None:
        assert RbacContext._matches("*", "anything:at:all") is True

    def test_full_wildcard_empty_string(self) -> None:
        assert RbacContext._matches("*", "") is True

    def test_colon_star_wildcard(self) -> None:
        assert RbacContext._matches("mail:*", "mail:read") is True
        assert RbacContext._matches("mail:*", "mail:send") is True

    def test_colon_star_no_match(self) -> None:
        assert RbacContext._matches("mail:*", "users:list") is False

    def test_prefix_wildcard_without_colon(self) -> None:
        assert RbacContext._matches("mailbox*", "mailbox:info@example.com") is True

    def test_prefix_wildcard_mismatch(self) -> None:
        assert RbacContext._matches("mailbox:admin*", "mailbox:user@example.com") is False

    def test_domain_wildcard(self) -> None:
        assert (
            RbacContext._matches(
                "mailbox:*@example.com",
                "mailbox:user@example.com",
            )
            is True
        )

    def test_domain_wildcard_different_domain(self) -> None:
        assert (
            RbacContext._matches(
                "mailbox:*@example.com",
                "mailbox:user@other.com",
            )
            is False
        )

    def test_domain_wildcard_no_at_in_value(self) -> None:
        assert (
            RbacContext._matches(
                "mailbox:*@example.com",
                "mailbox:localonly",
            )
            is False
        )

    def test_empty_pattern_no_match(self) -> None:
        assert RbacContext._matches("", "mail:read") is False

    def test_empty_pattern_empty_value(self) -> None:
        assert RbacContext._matches("", "") is True


# ---------------------------------------------------------------------------
# RbacContext.check_permission
# ---------------------------------------------------------------------------


def _make_rbac(
    *statements: dict,
) -> RbacContext:
    """Helper: build an RbacContext with a single policy containing the given statements."""
    return RbacContext(
        user_id=uuid.uuid4(),
        username="testuser",
        policies=[{"statements": list(statements)}],
    )


@pytest.mark.unit
class TestRbacCheckPermission:
    """Tests for RbacContext.check_permission() — IAM-style evaluation."""

    def test_explicit_allow(self) -> None:
        rbac = _make_rbac(
            {"effect": "allow", "actions": ["mail:read"], "resources": ["mailbox:inbox@ex.com"]},
        )
        assert rbac.check_permission("mail:read", "mailbox:inbox@ex.com") is True

    def test_implicit_deny(self) -> None:
        rbac = _make_rbac(
            {"effect": "allow", "actions": ["mail:read"], "resources": ["mailbox:inbox@ex.com"]},
        )
        assert rbac.check_permission("mail:send", "mailbox:inbox@ex.com") is False

    def test_explicit_deny_wins_over_allow(self) -> None:
        rbac = _make_rbac(
            {"effect": "allow", "actions": ["mail:*"], "resources": ["*"]},
            {"effect": "deny", "actions": ["mail:send"], "resources": ["mailbox:secret@ex.com"]},
        )
        # Should be allowed for mail:read
        assert rbac.check_permission("mail:read", "mailbox:secret@ex.com") is True
        # Should be denied for mail:send on the specific resource
        assert rbac.check_permission("mail:send", "mailbox:secret@ex.com") is False

    def test_deny_evaluated_before_allow(self) -> None:
        # Even if allow comes first in the list, deny should still win
        rbac = _make_rbac(
            {"effect": "allow", "actions": ["mail:read"], "resources": ["mailbox:*"]},
            {"effect": "deny", "actions": ["mail:read"], "resources": ["mailbox:secret@ex.com"]},
        )
        assert rbac.check_permission("mail:read", "mailbox:secret@ex.com") is False

    def test_no_policies(self) -> None:
        rbac = RbacContext(
            user_id=uuid.uuid4(),
            username="testuser",
            policies=[],
        )
        assert rbac.check_permission("mail:read", "mailbox:any@ex.com") is False

    def test_empty_statements(self) -> None:
        rbac = RbacContext(
            user_id=uuid.uuid4(),
            username="testuser",
            policies=[{"statements": []}],
        )
        assert rbac.check_permission("mail:read", "mailbox:any@ex.com") is False

    def test_wildcard_action_and_resource(self) -> None:
        rbac = _make_rbac(
            {"effect": "allow", "actions": ["*"], "resources": ["*"]},
        )
        assert rbac.check_permission("anything", "any_resource") is True

    def test_domain_wildcard_allow(self) -> None:
        rbac = _make_rbac(
            {"effect": "allow", "actions": ["mail:read"], "resources": ["mailbox:*@example.com"]},
        )
        assert rbac.check_permission("mail:read", "mailbox:user@example.com") is True
        assert rbac.check_permission("mail:read", "mailbox:user@other.com") is False

    def test_multiple_policies(self) -> None:
        rbac = RbacContext(
            user_id=uuid.uuid4(),
            username="testuser",
            policies=[
                {
                    "statements": [
                        {
                            "effect": "allow",
                            "actions": ["mail:read"],
                            "resources": ["mailbox:a@ex.com"],
                        },
                    ]
                },
                {
                    "statements": [
                        {
                            "effect": "allow",
                            "actions": ["mail:send"],
                            "resources": ["mailbox:b@ex.com"],
                        },
                    ]
                },
            ],
        )
        assert rbac.check_permission("mail:read", "mailbox:a@ex.com") is True
        assert rbac.check_permission("mail:send", "mailbox:b@ex.com") is True
        assert rbac.check_permission("mail:read", "mailbox:b@ex.com") is False

    def test_action_prefix_wildcard(self) -> None:
        rbac = _make_rbac(
            {"effect": "allow", "actions": ["mail:*"], "resources": ["mailbox:inbox@ex.com"]},
        )
        assert rbac.check_permission("mail:read", "mailbox:inbox@ex.com") is True
        assert rbac.check_permission("mail:send", "mailbox:inbox@ex.com") is True
        assert rbac.check_permission("users:list", "mailbox:inbox@ex.com") is False

    def test_deny_with_wildcard_resources(self) -> None:
        rbac = _make_rbac(
            {"effect": "allow", "actions": ["mail:read"], "resources": ["mailbox:*"]},
            {"effect": "deny", "actions": ["mail:read"], "resources": ["*"]},
        )
        # Deny on '*' matches everything => explicit deny wins
        assert rbac.check_permission("mail:read", "mailbox:inbox@ex.com") is False


# ---------------------------------------------------------------------------
# COMMANDS_BY_STATE
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestCommandsByState:
    """Tests for the COMMANDS_BY_STATE mapping."""

    def test_capability_in_all_active_states(self) -> None:
        for state in [ImapState.NOT_AUTHENTICATED, ImapState.AUTHENTICATED, ImapState.SELECTED]:
            assert "CAPABILITY" in COMMANDS_BY_STATE[state], f"CAPABILITY missing in {state}"

    def test_noop_in_all_active_states(self) -> None:
        for state in [ImapState.NOT_AUTHENTICATED, ImapState.AUTHENTICATED, ImapState.SELECTED]:
            assert "NOOP" in COMMANDS_BY_STATE[state], f"NOOP missing in {state}"

    def test_logout_in_all_active_states(self) -> None:
        for state in [ImapState.NOT_AUTHENTICATED, ImapState.AUTHENTICATED, ImapState.SELECTED]:
            assert "LOGOUT" in COMMANDS_BY_STATE[state], f"LOGOUT missing in {state}"

    def test_login_only_in_not_authenticated(self) -> None:
        assert "LOGIN" in COMMANDS_BY_STATE[ImapState.NOT_AUTHENTICATED]
        assert "LOGIN" not in COMMANDS_BY_STATE[ImapState.AUTHENTICATED]
        assert "LOGIN" not in COMMANDS_BY_STATE[ImapState.SELECTED]

    def test_authenticate_only_in_not_authenticated(self) -> None:
        assert "AUTHENTICATE" in COMMANDS_BY_STATE[ImapState.NOT_AUTHENTICATED]
        assert "AUTHENTICATE" not in COMMANDS_BY_STATE[ImapState.AUTHENTICATED]
        assert "AUTHENTICATE" not in COMMANDS_BY_STATE[ImapState.SELECTED]

    def test_select_in_authenticated_and_selected(self) -> None:
        assert "SELECT" not in COMMANDS_BY_STATE[ImapState.NOT_AUTHENTICATED]
        assert "SELECT" in COMMANDS_BY_STATE[ImapState.AUTHENTICATED]
        assert "SELECT" in COMMANDS_BY_STATE[ImapState.SELECTED]

    def test_examine_in_authenticated_and_selected(self) -> None:
        assert "EXAMINE" not in COMMANDS_BY_STATE[ImapState.NOT_AUTHENTICATED]
        assert "EXAMINE" in COMMANDS_BY_STATE[ImapState.AUTHENTICATED]
        assert "EXAMINE" in COMMANDS_BY_STATE[ImapState.SELECTED]

    def test_fetch_only_in_selected(self) -> None:
        assert "FETCH" not in COMMANDS_BY_STATE[ImapState.NOT_AUTHENTICATED]
        assert "FETCH" not in COMMANDS_BY_STATE[ImapState.AUTHENTICATED]
        assert "FETCH" in COMMANDS_BY_STATE[ImapState.SELECTED]

    def test_store_only_in_selected(self) -> None:
        assert "STORE" not in COMMANDS_BY_STATE[ImapState.NOT_AUTHENTICATED]
        assert "STORE" not in COMMANDS_BY_STATE[ImapState.AUTHENTICATED]
        assert "STORE" in COMMANDS_BY_STATE[ImapState.SELECTED]

    def test_search_only_in_selected(self) -> None:
        assert "SEARCH" not in COMMANDS_BY_STATE[ImapState.NOT_AUTHENTICATED]
        assert "SEARCH" not in COMMANDS_BY_STATE[ImapState.AUTHENTICATED]
        assert "SEARCH" in COMMANDS_BY_STATE[ImapState.SELECTED]

    def test_expunge_only_in_selected(self) -> None:
        assert "EXPUNGE" not in COMMANDS_BY_STATE[ImapState.NOT_AUTHENTICATED]
        assert "EXPUNGE" not in COMMANDS_BY_STATE[ImapState.AUTHENTICATED]
        assert "EXPUNGE" in COMMANDS_BY_STATE[ImapState.SELECTED]

    def test_uid_only_in_selected(self) -> None:
        assert "UID" not in COMMANDS_BY_STATE[ImapState.NOT_AUTHENTICATED]
        assert "UID" not in COMMANDS_BY_STATE[ImapState.AUTHENTICATED]
        assert "UID" in COMMANDS_BY_STATE[ImapState.SELECTED]

    def test_idle_only_in_selected(self) -> None:
        assert "IDLE" not in COMMANDS_BY_STATE[ImapState.NOT_AUTHENTICATED]
        assert "IDLE" not in COMMANDS_BY_STATE[ImapState.AUTHENTICATED]
        assert "IDLE" in COMMANDS_BY_STATE[ImapState.SELECTED]

    def test_close_only_in_selected(self) -> None:
        assert "CLOSE" not in COMMANDS_BY_STATE[ImapState.NOT_AUTHENTICATED]
        assert "CLOSE" not in COMMANDS_BY_STATE[ImapState.AUTHENTICATED]
        assert "CLOSE" in COMMANDS_BY_STATE[ImapState.SELECTED]

    def test_list_in_authenticated_and_selected(self) -> None:
        assert "LIST" not in COMMANDS_BY_STATE[ImapState.NOT_AUTHENTICATED]
        assert "LIST" in COMMANDS_BY_STATE[ImapState.AUTHENTICATED]
        assert "LIST" in COMMANDS_BY_STATE[ImapState.SELECTED]

    def test_logout_state_is_empty(self) -> None:
        assert COMMANDS_BY_STATE[ImapState.LOGOUT] == set()

    def test_id_in_all_active_states(self) -> None:
        for state in [ImapState.NOT_AUTHENTICATED, ImapState.AUTHENTICATED, ImapState.SELECTED]:
            assert "ID" in COMMANDS_BY_STATE[state], f"ID missing in {state}"

    def test_namespace_in_authenticated_and_selected(self) -> None:
        assert "NAMESPACE" not in COMMANDS_BY_STATE[ImapState.NOT_AUTHENTICATED]
        assert "NAMESPACE" in COMMANDS_BY_STATE[ImapState.AUTHENTICATED]
        assert "NAMESPACE" in COMMANDS_BY_STATE[ImapState.SELECTED]

    def test_all_states_have_entries(self) -> None:
        for state in ImapState:
            assert state in COMMANDS_BY_STATE, f"Missing entry for {state}"
