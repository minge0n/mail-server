"""Unit tests for auth_service.rbac.matcher — pattern matching for RBAC."""

from __future__ import annotations

import pytest

from auth_service.rbac.matcher import (
    _extract_domain,
    _extract_resource_value,
    matches_action,
    matches_resource,
    scope_matches,
)

# ===================================================================
# matches_action
# ===================================================================


@pytest.mark.unit
class TestMatchesAction:
    """Tests for matches_action()."""

    def test_wildcard_matches_anything(self) -> None:
        assert matches_action("*", "users:create") is True
        assert matches_action("*", "mail:send") is True
        assert matches_action("*", "anything") is True

    def test_prefix_wildcard(self) -> None:
        assert matches_action("users:*", "users:create") is True
        assert matches_action("users:*", "users:read") is True
        assert matches_action("users:*", "users:delete") is True

    def test_prefix_wildcard_no_cross_namespace(self) -> None:
        assert matches_action("users:*", "mail:send") is False
        assert matches_action("mail:*", "users:create") is False

    def test_exact_match(self) -> None:
        assert matches_action("users:create", "users:create") is True
        assert matches_action("mail:read", "mail:read") is True

    def test_exact_no_match(self) -> None:
        assert matches_action("users:read", "users:create") is False
        assert matches_action("mail:send", "mail:read") is False

    def test_mail_wildcard(self) -> None:
        assert matches_action("mail:*", "mail:send") is True
        assert matches_action("mail:*", "mail:read") is True
        assert matches_action("mail:*", "mail:manage") is True

    def test_no_match_different_namespace(self) -> None:
        assert matches_action("config:read", "users:read") is False

    def test_partial_string_no_match(self) -> None:
        """A non-wildcard partial pattern should not match a longer action."""
        assert matches_action("users:crea", "users:create") is False


# ===================================================================
# matches_resource
# ===================================================================


@pytest.mark.unit
class TestMatchesResource:
    """Tests for matches_resource()."""

    def test_wildcard_matches_everything(self) -> None:
        assert matches_resource("*", "mailbox:info@example.com") is True
        assert matches_resource("*", "user:some-uuid") is True
        assert matches_resource("*", "anything") is True

    def test_mailbox_wildcard(self) -> None:
        assert matches_resource("mailbox:*", "mailbox:info@example.com") is True
        assert matches_resource("mailbox:*", "mailbox:admin@other.com") is True

    def test_domain_scoped_wildcard(self) -> None:
        assert matches_resource("mailbox:*@example.com", "mailbox:info@example.com") is True
        assert matches_resource("mailbox:*@example.com", "mailbox:admin@example.com") is True

    def test_domain_scoped_wildcard_no_match(self) -> None:
        assert matches_resource("mailbox:*@example.com", "mailbox:info@other.com") is False

    def test_exact_match(self) -> None:
        assert matches_resource("mailbox:info@example.com", "mailbox:info@example.com") is True

    def test_no_match(self) -> None:
        assert matches_resource("mailbox:info@example.com", "mailbox:admin@example.com") is False

    def test_apikey_wildcard(self) -> None:
        assert matches_resource("apikey:*", "apikey:some-uuid") is True

    def test_cross_type_no_match(self) -> None:
        assert matches_resource("mailbox:*", "apikey:some-uuid") is False
        assert matches_resource("user:*", "mailbox:info@example.com") is False


# ===================================================================
# scope_matches
# ===================================================================


@pytest.mark.unit
class TestScopeMatches:
    """Tests for scope_matches()."""

    def test_none_scope_always_true(self) -> None:
        assert scope_matches(None, "users:create", "user:123") is True
        assert scope_matches(None, "mail:read", "mailbox:info@example.com") is True

    def test_empty_scope_dict_treated_as_unscoped(self) -> None:
        assert scope_matches({}, "mail:read", "mailbox:info@example.com") is True

    def test_domain_scope_matching(self) -> None:
        scope = {"domains": ["example.com"]}
        assert scope_matches(scope, "mail:read", "mailbox:info@example.com") is True

    def test_domain_scope_no_match(self) -> None:
        scope = {"domains": ["example.com"]}
        assert scope_matches(scope, "mail:read", "mailbox:info@other.com") is False

    def test_domain_scope_multiple_domains(self) -> None:
        scope = {"domains": ["example.com", "other.com"]}
        assert scope_matches(scope, "mail:read", "mailbox:info@example.com") is True
        assert scope_matches(scope, "mail:read", "mailbox:admin@other.com") is True
        assert scope_matches(scope, "mail:read", "mailbox:x@third.com") is False

    def test_mailbox_scope_matching(self) -> None:
        scope = {"mailboxes": ["info@example.com"]}
        assert scope_matches(scope, "mail:read", "mailbox:info@example.com") is True

    def test_mailbox_scope_no_match(self) -> None:
        scope = {"mailboxes": ["info@example.com"]}
        assert scope_matches(scope, "mail:read", "mailbox:admin@example.com") is False

    def test_both_domain_and_mailbox_scope_either_sufficient(self) -> None:
        scope = {
            "domains": ["example.com"],
            "mailboxes": ["support@other.com"],
        }
        # Matches via domain
        assert scope_matches(scope, "mail:read", "mailbox:info@example.com") is True
        # Matches via mailbox
        assert scope_matches(scope, "mail:read", "mailbox:support@other.com") is True
        # Neither
        assert scope_matches(scope, "mail:read", "mailbox:x@third.com") is False

    def test_resource_without_at_domain_scope_no_match(self) -> None:
        """If resource value has no '@', domain scope cannot match."""
        scope = {"domains": ["example.com"]}
        assert scope_matches(scope, "users:read", "user:some-uuid") is False

    def test_resource_without_colon(self) -> None:
        """Resource with no colon means _extract_resource_value returns None."""
        scope = {"domains": ["example.com"]}
        assert scope_matches(scope, "users:read", "nocolon") is False

    def test_empty_domains_and_mailboxes(self) -> None:
        """Empty lists for both should be treated as unscoped."""
        scope = {"domains": [], "mailboxes": []}
        assert scope_matches(scope, "mail:read", "mailbox:info@example.com") is True


# ===================================================================
# _extract_resource_value (internal helper)
# ===================================================================


@pytest.mark.unit
class TestExtractResourceValue:
    """Tests for _extract_resource_value()."""

    def test_with_colon(self) -> None:
        assert _extract_resource_value("mailbox:info@example.com") == "info@example.com"

    def test_without_colon(self) -> None:
        assert _extract_resource_value("nocolon") is None

    def test_empty_value_after_colon(self) -> None:
        assert _extract_resource_value("mailbox:") is None

    def test_multiple_colons(self) -> None:
        """Only the first colon is the type separator."""
        assert _extract_resource_value("apikey:uuid:extra") == "uuid:extra"


# ===================================================================
# _extract_domain (internal helper)
# ===================================================================


@pytest.mark.unit
class TestExtractDomain:
    """Tests for _extract_domain()."""

    def test_email_like(self) -> None:
        assert _extract_domain("info@example.com") == "example.com"

    def test_wildcard_email(self) -> None:
        assert _extract_domain("*@example.com") == "example.com"

    def test_no_at(self) -> None:
        assert _extract_domain("noemail") is None

    def test_multiple_at(self) -> None:
        """Uses rsplit, so takes the part after the last '@'."""
        assert _extract_domain("user@sub@example.com") == "example.com"
