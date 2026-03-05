"""RBAC engine — AWS IAM-like permission evaluation.

Provides PolicyEngine for checking user permissions against Role-Policy documents.
See .plans/rbac-system.md for full design specification.
"""

from auth_service.rbac.engine import PolicyDecision, PolicyEngine
from auth_service.rbac.matcher import matches_action, matches_resource, scope_matches
from auth_service.rbac.validator import validate_policy_document

__all__ = [
    "PolicyDecision",
    "PolicyEngine",
    "matches_action",
    "matches_resource",
    "scope_matches",
    "validate_policy_document",
]
