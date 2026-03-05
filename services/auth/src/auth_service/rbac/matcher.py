"""RBAC pattern matching for actions, resources, and scoped roles.

Implements wildcard matching following AWS IAM-style patterns:
- ``*`` matches everything.
- ``users:*`` matches ``users:create``, ``users:read``, etc.
- ``mailbox:*@example.com`` matches all mailboxes in a domain.
- Scope matching for domain-scoped and mailbox-scoped roles.
"""

from __future__ import annotations

import fnmatch
import logging
from typing import Any

logger = logging.getLogger(__name__)


def matches_action(pattern: str, action: str) -> bool:
    """Check if an action pattern matches the given action.

    Args:
        pattern: Pattern from a policy statement (e.g., ``*``, ``users:*``,
            ``mail:read``).
        action: The actual action being checked (e.g., ``users:create``).

    Returns:
        True if the pattern matches the action.

    Examples:
        >>> matches_action("*", "users:create")
        True
        >>> matches_action("users:*", "users:create")
        True
        >>> matches_action("users:read", "users:create")
        False
        >>> matches_action("mail:*", "mail:send")
        True
    """
    if pattern == "*":
        return True
    return fnmatch.fnmatch(action, pattern)


def matches_resource(pattern: str, resource: str) -> bool:
    """Check if a resource pattern matches the given resource.

    Supports wildcard matching with domain-aware patterns:
    - ``*`` matches everything.
    - ``mailbox:*`` matches all mailboxes.
    - ``mailbox:*@example.com`` matches all mailboxes in ``example.com``.
    - ``apikey:*`` matches all API keys.

    Args:
        pattern: Pattern from a policy statement (e.g., ``mailbox:*@example.com``).
        resource: The actual resource being checked (e.g., ``mailbox:info@example.com``).

    Returns:
        True if the pattern matches the resource.

    Examples:
        >>> matches_resource("*", "mailbox:info@example.com")
        True
        >>> matches_resource("mailbox:*", "mailbox:info@example.com")
        True
        >>> matches_resource("mailbox:*@example.com", "mailbox:info@example.com")
        True
        >>> matches_resource("mailbox:*@example.com", "mailbox:info@other.com")
        False
    """
    if pattern == "*":
        return True
    return fnmatch.fnmatch(resource, pattern)


def scope_matches(
    scope: dict[str, Any] | None,
    action: str,
    resource: str,
) -> bool:
    """Check if a UserRole scope allows access to the given action/resource.

    When a UserRole has a scope (e.g., ``{"domains": ["example.com"]}``),
    the role only applies to resources within that scope. Deny statements
    ignore scope (they apply globally) — this must be handled by the caller.

    Args:
        scope: The scope dict from UserRole (None means unscoped = global).
        action: The action being checked.
        resource: The resource being checked.

    Returns:
        True if the scope allows the resource (or scope is None).

    Rules:
        - ``scope is None`` -> always True (unscoped role).
        - ``scope.domains`` present -> extract domain from resource and check
          membership.
        - ``scope.mailboxes`` present -> check if resource is in the mailbox
          list.
        - If both domains and mailboxes are present, either match is sufficient.
        - If the resource has no domain part (not a mailbox resource), domain
          scope does not match.
    """
    if scope is None:
        return True

    domains: list[str] = scope.get("domains", [])
    mailboxes: list[str] = scope.get("mailboxes", [])

    if not domains and not mailboxes:
        # Empty scope dict — treat as unscoped.
        return True

    # Extract the resource value (after the type prefix, e.g., "mailbox:info@example.com")
    resource_value = _extract_resource_value(resource)

    # Check domain scope
    if domains and resource_value:
        resource_domain = _extract_domain(resource_value)
        if resource_domain and resource_domain in domains:
            return True

    # Check mailbox scope
    if mailboxes and resource_value:
        # Match against the full resource (type:value) or just the value
        if resource_value in mailboxes or resource in mailboxes:
            return True
        # Also check resource type:value format (e.g., "mailbox:info@example.com")
        for mb in mailboxes:
            if fnmatch.fnmatch(resource_value, mb) or fnmatch.fnmatch(resource, mb):
                return True

    return False


def _extract_resource_value(resource: str) -> str | None:
    """Extract the value part from a typed resource string.

    Args:
        resource: Resource string like ``mailbox:info@example.com``.

    Returns:
        The value part (``info@example.com``) or None if no colon.
    """
    if ":" not in resource:
        return None
    _, _, value = resource.partition(":")
    return value or None


def _extract_domain(value: str) -> str | None:
    """Extract domain from an email-like value.

    Args:
        value: A value like ``info@example.com`` or ``*@example.com``.

    Returns:
        The domain part (``example.com``) or None if no ``@``.
    """
    if "@" not in value:
        return None
    return value.rsplit("@", 1)[1]
