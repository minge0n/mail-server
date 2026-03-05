"""RBAC PolicyEngine — AWS IAM-like permission evaluation.

Evaluation order: Explicit Deny > Explicit Allow > Implicit Deny.

Loads user roles and their attached policies, evaluates all statements
against the requested action/resource pair, and returns a decision.

Features:
- Redis caching of user roles/policies (TTL 300s).
- Scoped role support (domain/mailbox restrictions).
- Variable substitution in resource patterns (``${own_mailboxes}``,
  ``${user.id}``, ``${user.primary_email}``).

See .plans/rbac-system.md for full specification.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any

import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from auth_service.rbac.matcher import matches_action, matches_resource, scope_matches
from mail_common.models.mailbox import Mailbox
from mail_common.models.rbac import Role, RolePolicy, UserRole
from mail_common.models.user import User

logger = logging.getLogger(__name__)

CACHE_KEY_PREFIX = "rbac:user:"
CACHE_TTL = 300  # 5 minutes


@dataclass
class PolicyDecision:
    """Detailed result of an RBAC permission evaluation.

    Attributes:
        allowed: Whether the action is permitted.
        reason: Human-readable explanation of the decision.
        matched_statement: The policy statement that determined the outcome,
            or None if the decision is implicit deny.
        matched_policy: Name of the policy containing the matched statement.
        matched_role: Name of the role that attached the matched policy.
    """

    allowed: bool
    reason: str
    matched_statement: dict[str, Any] | None = None
    matched_policy: str | None = None
    matched_role: str | None = None


@dataclass
class _CachedRoleData:
    """Internal representation of cached role + policy data for a user."""

    role_entries: list[dict[str, Any]] = field(default_factory=list)
    mailbox_addresses: list[str] = field(default_factory=list)
    user_id: str = ""
    primary_email: str = ""


class PolicyEngine:
    """RBAC policy evaluation engine.

    Loads user roles and their attached policies, evaluates all statements
    following AWS IAM evaluation logic:

    1. Collect all applicable statements from all roles/policies.
    2. Two-pass evaluation:
       - **Pass 1 (Deny):** Check all deny statements *without* scope filtering.
         If any deny statement matches the action+resource, return Explicit Deny.
       - **Pass 2 (Allow):** Check all allow statements *with* scope filtering.
         If any allow statement matches the action+resource and the role scope
         permits, return Explicit Allow.
    3. If no explicit decision is reached, return Implicit Deny.

    Args:
        session_factory: Async SQLAlchemy session factory.
        redis: Async Redis connection pool.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        redis: aioredis.Redis,
    ) -> None:
        self._session_factory = session_factory
        self._redis = redis

    async def is_allowed(
        self,
        user_id: uuid.UUID,
        action: str,
        resource: str,
    ) -> bool:
        """Check if a user is allowed to perform an action on a resource.

        Args:
            user_id: The user's UUID.
            action: The action (e.g., ``users:create``, ``mail:read``).
            resource: The resource (e.g., ``mailbox:info@example.com``).

        Returns:
            True if explicitly allowed, False otherwise.
        """
        decision = await self.evaluate_detailed(user_id, action, resource)
        return decision.allowed

    async def evaluate_detailed(
        self,
        user_id: uuid.UUID,
        action: str,
        resource: str,
    ) -> PolicyDecision:
        """Evaluate permissions and return a detailed decision.

        Same logic as ``is_allowed`` but returns full context about which
        statement/policy/role determined the outcome.

        Args:
            user_id: The user's UUID.
            action: The action being checked.
            resource: The resource being checked.

        Returns:
            A ``PolicyDecision`` with the evaluation result and context.
        """
        cached = await self._load_user_data(user_id)

        if not cached.role_entries:
            return PolicyDecision(
                allowed=False,
                reason="No roles assigned to user",
            )

        # Perform variable substitution context
        substitution_vars = {
            "${own_mailboxes}": cached.mailbox_addresses,
            "${user.id}": str(user_id),
            "${user.primary_email}": cached.primary_email,
        }

        # --- Pass 1: Explicit Deny (scope ignored for deny) ---
        for entry in cached.role_entries:
            role_name: str = entry["role_name"]
            for policy_entry in entry["policies"]:
                policy_name: str = policy_entry["policy_name"]
                document: dict[str, Any] = policy_entry["document"]

                for stmt in document.get("statements", []):
                    if stmt.get("effect") != "deny":
                        continue

                    actions = stmt.get("actions", [])
                    resources = _substitute_resources(stmt.get("resources", []), substitution_vars)

                    if _statement_matches(actions, resources, action, resource):
                        return PolicyDecision(
                            allowed=False,
                            reason="Explicit Deny",
                            matched_statement=stmt,
                            matched_policy=policy_name,
                            matched_role=role_name,
                        )

        # --- Pass 2: Explicit Allow (scope checked) ---
        for entry in cached.role_entries:
            role_name = entry["role_name"]
            scope: dict[str, Any] | None = entry.get("scope")

            for policy_entry in entry["policies"]:
                policy_name = policy_entry["policy_name"]
                document = policy_entry["document"]

                for stmt in document.get("statements", []):
                    if stmt.get("effect") != "allow":
                        continue

                    actions = stmt.get("actions", [])
                    resources = _substitute_resources(stmt.get("resources", []), substitution_vars)

                    if _statement_matches(actions, resources, action, resource) and scope_matches(
                        scope, action, resource
                    ):
                        return PolicyDecision(
                            allowed=True,
                            reason="Explicit Allow",
                            matched_statement=stmt,
                            matched_policy=policy_name,
                            matched_role=role_name,
                        )

        # --- Implicit Deny ---
        return PolicyDecision(
            allowed=False,
            reason="Implicit Deny (no matching allow statement)",
        )

    async def invalidate_cache(self, user_id: uuid.UUID) -> None:
        """Delete the Redis cache for a user's RBAC data.

        Should be called when a user's roles or policies change.

        Args:
            user_id: The user's UUID.
        """
        cache_key = f"{CACHE_KEY_PREFIX}{user_id}"
        await self._redis.delete(cache_key)
        logger.debug("Invalidated RBAC cache for user %s", user_id)

    async def _load_user_data(self, user_id: uuid.UUID) -> _CachedRoleData:
        """Load user role/policy data from cache or DB.

        Tries Redis first. On cache miss, loads from the database and
        caches for ``CACHE_TTL`` seconds.

        Args:
            user_id: The user's UUID.

        Returns:
            The cached role data structure.
        """
        cache_key = f"{CACHE_KEY_PREFIX}{user_id}"

        # Try cache
        try:
            raw = await self._redis.get(cache_key)
            if raw is not None:
                data = json.loads(raw)
                cached = _CachedRoleData(
                    role_entries=data["role_entries"],
                    mailbox_addresses=data["mailbox_addresses"],
                    user_id=data["user_id"],
                    primary_email=data["primary_email"],
                )
                return cached
        except Exception:
            logger.debug("Redis cache read failed for %s, falling back to DB", user_id)

        # Load from DB
        cached = await self._load_from_db(user_id)

        # Write to cache
        try:
            cache_data = {
                "role_entries": cached.role_entries,
                "mailbox_addresses": cached.mailbox_addresses,
                "user_id": cached.user_id,
                "primary_email": cached.primary_email,
            }
            await self._redis.set(cache_key, json.dumps(cache_data), ex=CACHE_TTL)
        except Exception:
            logger.debug("Redis cache write failed for %s", user_id)

        return cached

    async def _load_from_db(self, user_id: uuid.UUID) -> _CachedRoleData:
        """Load user role/policy data from the database.

        Queries:
        1. User record (for primary_email).
        2. UserRole records with eager-loaded Role and Role -> RolePolicy -> Policy.
        3. User's owned Mailbox addresses (for ``${own_mailboxes}`` substitution).

        Args:
            user_id: The user's UUID.

        Returns:
            A ``_CachedRoleData`` with all roles, policies, and mailbox addresses.
        """
        cached = _CachedRoleData(user_id=str(user_id))

        async with self._session_factory() as session:
            # Load user for primary_email
            user_stmt = select(User).where(User.id == user_id)
            user_result = await session.execute(user_stmt)
            user = user_result.scalar_one_or_none()

            if user is None:
                logger.warning("User %s not found for RBAC evaluation", user_id)
                return cached

            cached.primary_email = user.primary_email

            # Load user roles with policies eagerly loaded
            roles_stmt = (
                select(UserRole)
                .options(
                    selectinload(UserRole.role)
                    .selectinload(Role.role_policies)
                    .selectinload(RolePolicy.policy)
                )
                .where(UserRole.user_id == user_id)
            )
            roles_result = await session.execute(roles_stmt)
            user_roles = roles_result.scalars().unique().all()

            for ur in user_roles:
                role = ur.role
                if not role.is_active:
                    continue

                policies_data: list[dict[str, Any]] = []
                for rp in role.role_policies:
                    policy = rp.policy
                    if not policy.is_active:
                        continue
                    policies_data.append(
                        {
                            "policy_name": policy.name,
                            "document": policy.document,
                        }
                    )

                cached.role_entries.append(
                    {
                        "role_name": role.name,
                        "scope": ur.scope,
                        "policies": policies_data,
                    }
                )

            # Load mailbox addresses for variable substitution
            mb_stmt = select(Mailbox.address).where(
                Mailbox.owner_id == user_id,
                Mailbox.is_active.is_(True),
            )
            mb_result = await session.execute(mb_stmt)
            cached.mailbox_addresses = list(mb_result.scalars().all())

        return cached


def _substitute_resources(
    resources: list[str],
    variables: dict[str, str | list[str]],
) -> list[str]:
    """Perform variable substitution in resource patterns.

    Handles:
    - ``${own_mailboxes}`` -> expands to one resource per mailbox address.
    - ``${user.id}`` -> replaced with the user's UUID string.
    - ``${user.primary_email}`` -> replaced with the user's primary email.

    Args:
        resources: List of resource patterns from a policy statement.
        variables: Substitution map.

    Returns:
        Expanded list of resource patterns.
    """
    expanded: list[str] = []

    for resource in resources:
        if "${own_mailboxes}" in resource:
            mailboxes = variables.get("${own_mailboxes}", [])
            if isinstance(mailboxes, list):
                for mb_addr in mailboxes:
                    expanded.append(resource.replace("${own_mailboxes}", mb_addr))
                if not mailboxes:
                    # If the user has no mailboxes, the resource cannot match.
                    # We skip adding anything, so it effectively won't match.
                    pass
            else:
                expanded.append(resource.replace("${own_mailboxes}", str(mailboxes)))
        elif "${user.id}" in resource:
            user_id_str = variables.get("${user.id}", "")
            if isinstance(user_id_str, str):
                expanded.append(resource.replace("${user.id}", user_id_str))
            else:
                expanded.append(resource)
        elif "${user.primary_email}" in resource:
            email_str = variables.get("${user.primary_email}", "")
            if isinstance(email_str, str):
                expanded.append(resource.replace("${user.primary_email}", email_str))
            else:
                expanded.append(resource)
        else:
            expanded.append(resource)

    return expanded


def _statement_matches(
    action_patterns: list[str],
    resource_patterns: list[str],
    action: str,
    resource: str,
) -> bool:
    """Check if a statement's action and resource patterns match the request.

    Both an action AND a resource must match for the statement to apply.

    Args:
        action_patterns: Action patterns from the statement.
        resource_patterns: Resource patterns from the statement (already
            variable-substituted).
        action: The requested action.
        resource: The requested resource.

    Returns:
        True if both an action and resource pattern match.
    """
    action_match = any(matches_action(pat, action) for pat in action_patterns)
    if not action_match:
        return False

    resource_match = any(matches_resource(pat, resource) for pat in resource_patterns)
    return resource_match
