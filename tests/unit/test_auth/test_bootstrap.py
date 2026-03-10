"""Unit tests for auth_service.bootstrap — seed data integrity validation.

Tests the static BUILTIN_POLICIES, BUILTIN_ROLES, and DEFAULT_CONFIG_SEED
data structures for structural correctness and referential integrity.
"""

from __future__ import annotations

import pytest

from auth_service.bootstrap import BUILTIN_POLICIES, BUILTIN_ROLES, DEFAULT_CONFIG_SEED
from auth_service.rbac.validator import validate_policy_document

# ===================================================================
# BUILTIN_POLICIES
# ===================================================================


@pytest.mark.unit
class TestBuiltinPolicies:
    """Validate structure and content of BUILTIN_POLICIES."""

    def test_is_nonempty_list(self) -> None:
        assert isinstance(BUILTIN_POLICIES, list)
        assert len(BUILTIN_POLICIES) > 0

    def test_all_have_required_keys(self) -> None:
        for policy in BUILTIN_POLICIES:
            assert "name" in policy, f"Policy missing 'name': {policy}"
            assert "description" in policy, f"Policy {policy.get('name')} missing 'description'"
            assert "document" in policy, f"Policy {policy.get('name')} missing 'document'"

    def test_names_are_unique(self) -> None:
        names = [p["name"] for p in BUILTIN_POLICIES]
        assert len(names) == len(set(names)), f"Duplicate policy names: {names}"

    def test_names_are_strings(self) -> None:
        for policy in BUILTIN_POLICIES:
            assert isinstance(policy["name"], str)
            assert len(policy["name"]) > 0

    def test_descriptions_are_strings(self) -> None:
        for policy in BUILTIN_POLICIES:
            assert isinstance(policy["description"], str)
            assert len(policy["description"]) > 0

    def test_documents_have_version_and_statements(self) -> None:
        for policy in BUILTIN_POLICIES:
            doc = policy["document"]
            assert "version" in doc, f"Policy {policy['name']}: document missing 'version'"
            assert "statements" in doc, f"Policy {policy['name']}: document missing 'statements'"
            assert isinstance(doc["statements"], list)
            assert len(doc["statements"]) > 0, (
                f"Policy {policy['name']}: 'statements' must not be empty"
            )

    def test_all_documents_pass_validation(self) -> None:
        """Each built-in policy document should pass the validator."""
        for policy in BUILTIN_POLICIES:
            result = validate_policy_document(policy["document"])
            assert result.valid is True, (
                f"Policy {policy['name']} failed validation: {result.errors}"
            )

    def test_statements_have_required_fields(self) -> None:
        for policy in BUILTIN_POLICIES:
            for idx, stmt in enumerate(policy["document"]["statements"]):
                prefix = f"Policy {policy['name']}, statement[{idx}]"
                assert "effect" in stmt, f"{prefix}: missing 'effect'"
                assert stmt["effect"] in ("allow", "deny"), f"{prefix}: invalid effect"
                assert "actions" in stmt, f"{prefix}: missing 'actions'"
                assert isinstance(stmt["actions"], list), f"{prefix}: 'actions' not a list"
                assert len(stmt["actions"]) > 0, f"{prefix}: 'actions' is empty"
                assert "resources" in stmt, f"{prefix}: missing 'resources'"
                assert isinstance(stmt["resources"], list), f"{prefix}: 'resources' not a list"
                assert len(stmt["resources"]) > 0, f"{prefix}: 'resources' is empty"


# ===================================================================
# BUILTIN_ROLES
# ===================================================================


@pytest.mark.unit
class TestBuiltinRoles:
    """Validate structure and referential integrity of BUILTIN_ROLES."""

    def test_is_nonempty_list(self) -> None:
        assert isinstance(BUILTIN_ROLES, list)
        assert len(BUILTIN_ROLES) > 0

    def test_all_have_required_keys(self) -> None:
        for role in BUILTIN_ROLES:
            assert "name" in role, f"Role missing 'name': {role}"
            assert "description" in role, f"Role {role.get('name')} missing 'description'"
            assert "policies" in role, f"Role {role.get('name')} missing 'policies'"

    def test_names_are_unique(self) -> None:
        names = [r["name"] for r in BUILTIN_ROLES]
        assert len(names) == len(set(names)), f"Duplicate role names: {names}"

    def test_names_are_strings(self) -> None:
        for role in BUILTIN_ROLES:
            assert isinstance(role["name"], str)
            assert len(role["name"]) > 0

    def test_descriptions_are_strings(self) -> None:
        for role in BUILTIN_ROLES:
            assert isinstance(role["description"], str)
            assert len(role["description"]) > 0

    def test_policies_are_nonempty_lists(self) -> None:
        for role in BUILTIN_ROLES:
            assert isinstance(role["policies"], list), (
                f"Role {role['name']}: 'policies' must be a list"
            )
            assert len(role["policies"]) > 0, f"Role {role['name']}: 'policies' must not be empty"

    def test_all_referenced_policies_exist_in_builtin_policies(self) -> None:
        """Every policy name referenced by a role must exist in BUILTIN_POLICIES."""
        policy_names = {p["name"] for p in BUILTIN_POLICIES}
        for role in BUILTIN_ROLES:
            for policy_name in role["policies"]:
                assert policy_name in policy_names, (
                    f"Role '{role['name']}' references unknown policy '{policy_name}'. "
                    f"Available policies: {sorted(policy_names)}"
                )

    def test_expected_roles_present(self) -> None:
        """The five documented built-in roles should exist."""
        names = {r["name"] for r in BUILTIN_ROLES}
        for expected in ("super_admin", "domain_admin", "operator", "auditor", "mailbox_user"):
            assert expected in names, f"Expected built-in role '{expected}' not found"

    def test_super_admin_has_full_access(self) -> None:
        super_admin = next(r for r in BUILTIN_ROLES if r["name"] == "super_admin")
        assert "FullAccess" in super_admin["policies"]

    def test_mailbox_user_policies(self) -> None:
        mailbox_user = next(r for r in BUILTIN_ROLES if r["name"] == "mailbox_user")
        assert "MailboxOwnerFull" in mailbox_user["policies"]
        assert "ApiKeySelfManage" in mailbox_user["policies"]

    def test_mailbox_owner_full_includes_portal_visibility_actions(self) -> None:
        mailbox_policy = next(p for p in BUILTIN_POLICIES if p["name"] == "MailboxOwnerFull")
        actions = mailbox_policy["document"]["statements"][0]["actions"]
        for action in ("mail:history:read", "mail:delivery-log:read", "mail:audit:read"):
            assert action in actions


# ===================================================================
# DEFAULT_CONFIG_SEED
# ===================================================================


@pytest.mark.unit
class TestDefaultConfigSeed:
    """Validate structure of DEFAULT_CONFIG_SEED."""

    def test_is_nonempty_list(self) -> None:
        assert isinstance(DEFAULT_CONFIG_SEED, list)
        assert len(DEFAULT_CONFIG_SEED) > 0

    def test_all_have_required_keys(self) -> None:
        for entry in DEFAULT_CONFIG_SEED:
            assert "namespace" in entry, f"Config entry missing 'namespace': {entry}"
            assert "key" in entry, f"Config entry missing 'key': {entry}"
            assert "value" in entry, f"Config entry missing 'value': {entry}"

    def test_namespaces_are_strings(self) -> None:
        for entry in DEFAULT_CONFIG_SEED:
            assert isinstance(entry["namespace"], str)
            assert len(entry["namespace"]) > 0

    def test_keys_are_strings(self) -> None:
        for entry in DEFAULT_CONFIG_SEED:
            assert isinstance(entry["key"], str)
            assert len(entry["key"]) > 0

    def test_namespace_key_pairs_unique(self) -> None:
        """Each (namespace, key) pair should be unique."""
        pairs = [(e["namespace"], e["key"]) for e in DEFAULT_CONFIG_SEED]
        assert len(pairs) == len(set(pairs)), "Duplicate namespace:key pairs found"

    def test_expected_config_entries_present(self) -> None:
        """Spot-check that key config entries are present."""
        pairs = {(e["namespace"], e["key"]) for e in DEFAULT_CONFIG_SEED}
        assert ("server", "mode") in pairs
        assert ("server", "hostname") in pairs
        assert ("filter", "spam_threshold") in pairs
        assert ("auth", "local_enabled") in pairs

    def test_server_mode_value(self) -> None:
        mode_entry = next(
            e for e in DEFAULT_CONFIG_SEED if e["namespace"] == "server" and e["key"] == "mode"
        )
        assert mode_entry["value"] in ("both", "inbound", "outbound")

    def test_values_are_not_none(self) -> None:
        for entry in DEFAULT_CONFIG_SEED:
            assert entry["value"] is not None, (
                f"Config {entry['namespace']}.{entry['key']} has None value"
            )
