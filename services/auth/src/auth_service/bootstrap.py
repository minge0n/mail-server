"""Admin bootstrap, RBAC seed, and config seed logic.

MVP-D-01: On first boot with empty DB, create initial admin user.
Seed RBAC roles/policies and server_config from config.seed.yaml.

See .plans/00-mvp-dashboard.md and .plans/rbac-system.md for specification.
"""

import logging
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from auth_service.providers.local import hash_password
from mail_common.config import BaseConfig, load_seed_data
from mail_common.models.config import ServerConfig
from mail_common.models.domain import Domain
from mail_common.models.mailbox import Mailbox, MailboxType
from mail_common.models.rbac import Policy, Role, RolePolicy, UserRole
from mail_common.models.user import AuthProviderLink, ProviderType, User

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Built-in RBAC seed data (from .plans/rbac-system.md)
# ---------------------------------------------------------------------------

BUILTIN_POLICIES: list[dict[str, Any]] = [
    {
        "name": "FullAccess",
        "description": "Full system access",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {"sid": "AllowAll", "effect": "allow", "actions": ["*"], "resources": ["*"]}
            ],
        },
    },
    {
        "name": "UserManagement",
        "description": "Full user CRUD",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "AllowUserAll",
                    "effect": "allow",
                    "actions": ["users:*"],
                    "resources": ["user:*"],
                }
            ],
        },
    },
    {
        "name": "DomainManagement",
        "description": "Full domain management",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "AllowDomainAll",
                    "effect": "allow",
                    "actions": ["domains:*"],
                    "resources": ["domain:*"],
                }
            ],
        },
    },
    {
        "name": "AliasManagement",
        "description": "Full alias management",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "AllowAliasAll",
                    "effect": "allow",
                    "actions": ["aliases:*"],
                    "resources": ["alias:*"],
                }
            ],
        },
    },
    {
        "name": "ConfigReadOnly",
        "description": "Read-only config access",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "AllowConfigRead",
                    "effect": "allow",
                    "actions": ["config:read"],
                    "resources": ["config:*"],
                }
            ],
        },
    },
    {
        "name": "ConfigManagement",
        "description": "Config read and update",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "AllowConfigManage",
                    "effect": "allow",
                    "actions": ["config:read", "config:update"],
                    "resources": ["config:*"],
                }
            ],
        },
    },
    {
        "name": "QueueOperations",
        "description": "Full queue management",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "AllowQueueAll",
                    "effect": "allow",
                    "actions": ["queue:*"],
                    "resources": ["queue:*"],
                }
            ],
        },
    },
    {
        "name": "FilterManagement",
        "description": "Full filter management",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "AllowFilterAll",
                    "effect": "allow",
                    "actions": ["filters:*"],
                    "resources": ["filter:*"],
                }
            ],
        },
    },
    {
        "name": "RBACManagement",
        "description": "Full RBAC role and policy management",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "AllowRBACAll",
                    "effect": "allow",
                    "actions": ["roles:*", "policies:*"],
                    "resources": ["role:*", "policy:*"],
                }
            ],
        },
    },
    {
        "name": "SystemView",
        "description": "System health and metrics view",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "AllowSystemView",
                    "effect": "allow",
                    "actions": ["system:health", "system:metrics"],
                    "resources": ["system:*"],
                }
            ],
        },
    },
    {
        "name": "ReadOnly",
        "description": "Global read-only access including mail",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "AllowGlobalRead",
                    "effect": "allow",
                    "actions": [
                        "users:read",
                        "users:list",
                        "domains:read",
                        "domains:list",
                        "aliases:read",
                        "aliases:list",
                        "config:read",
                        "queue:read",
                        "filters:read",
                        "system:health",
                        "mailbox:list",
                        "mail:read",
                    ],
                    "resources": ["*"],
                }
            ],
        },
    },
    {
        "name": "MailboxOwnerFull",
        "description": "Full access to own mailboxes",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "AllowOwnMailboxAccess",
                    "effect": "allow",
                    "actions": [
                        "mail:read",
                        "mail:send",
                        "mail:manage",
                        "mail:history:read",
                        "mail:delivery-log:read",
                        "mail:audit:read",
                    ],
                    "resources": ["mailbox:${own_mailboxes}"],
                }
            ],
        },
    },
    {
        "name": "ApiKeySelfManage",
        "description": "Self-service API key management",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "AllowSelfApiKeys",
                    "effect": "allow",
                    "actions": ["apikey:create", "apikey:revoke", "apikey:list"],
                    "resources": ["apikey:${user.id}:*"],
                }
            ],
        },
    },
    {
        "name": "MailboxAdminFull",
        "description": "Full mailbox administration",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "AllowMailboxAdmin",
                    "effect": "allow",
                    "actions": [
                        "mailbox:create",
                        "mailbox:delete",
                        "mailbox:update",
                        "mailbox:list",
                    ],
                    "resources": ["mailbox:*"],
                }
            ],
        },
    },
    {
        "name": "DomainMailAccess",
        "description": "Full mail and mailbox access (scoped by domain via UserRole.scope)",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "AllowDomainMail",
                    "effect": "allow",
                    "actions": ["mail:*", "mailbox:*"],
                    "resources": ["mailbox:*"],
                }
            ],
        },
    },
    {
        "name": "MailReadOnly",
        "description": "Read-only mail and mailbox list access",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "AllowMailRead",
                    "effect": "allow",
                    "actions": ["mail:read", "mailbox:list"],
                    "resources": ["mailbox:*"],
                }
            ],
        },
    },
    {
        "name": "ApiKeyAdminFull",
        "description": "Full API key management including other users",
        "document": {
            "version": "2025-01-01",
            "statements": [
                {
                    "sid": "AllowApiKeyAdmin",
                    "effect": "allow",
                    "actions": ["apikey:*"],
                    "resources": ["apikey:*"],
                }
            ],
        },
    },
]

BUILTIN_ROLES: list[dict[str, Any]] = [
    {
        "name": "super_admin",
        "description": "Full system administrator",
        "policies": ["FullAccess"],
    },
    {
        "name": "domain_admin",
        "description": "Domain administrator (scope required)",
        "policies": [
            "UserManagement",
            "DomainManagement",
            "AliasManagement",
            "DomainMailAccess",
            "SystemView",
        ],
    },
    {
        "name": "operator",
        "description": "System operator",
        "policies": [
            "ConfigManagement",
            "QueueOperations",
            "FilterManagement",
            "MailReadOnly",
            "SystemView",
        ],
    },
    {
        "name": "auditor",
        "description": "Read-only auditor",
        "policies": ["ReadOnly"],
    },
    {
        "name": "mailbox_user",
        "description": "Standard mail user (auto-assigned to all users)",
        "policies": ["MailboxOwnerFull", "ApiKeySelfManage"],
    },
]

# ---------------------------------------------------------------------------
# Default config seed data (used when config.seed.yaml is absent)
# ---------------------------------------------------------------------------

DEFAULT_CONFIG_SEED: list[dict[str, Any]] = [
    {"namespace": "server", "key": "mode", "value": "both"},
    {"namespace": "server", "key": "hostname", "value": "localhost"},
    {"namespace": "server", "key": "public_ipv4", "value": ""},
    {"namespace": "server", "key": "public_ipv6", "value": ""},
    {"namespace": "server", "key": "max_message_size", "value": 26214400},
    {"namespace": "server", "key": "max_recipients", "value": 100},
    {"namespace": "filter", "key": "spam_threshold", "value": 5.0},
    {"namespace": "filter", "key": "quarantine_threshold", "value": 3.0},
    {"namespace": "auth", "key": "local_enabled", "value": True},
    {"namespace": "auth", "key": "oidc_providers", "value": []},
    # DNS record guide defaults
    {"namespace": "dns", "key": "dkim_record_type", "value": "cname"},
    {"namespace": "dns", "key": "spf_extra_includes", "value": []},
    {"namespace": "dns", "key": "dmarc_policy", "value": "none"},
    {"namespace": "dns", "key": "dmarc_sp", "value": "none"},
    {"namespace": "dns", "key": "dmarc_pct", "value": 100},
    {"namespace": "dns", "key": "dmarc_rua", "value": ""},
    {"namespace": "dns", "key": "dmarc_ruf", "value": ""},
    {"namespace": "dns", "key": "mta_sts_mode", "value": "testing"},
    {"namespace": "dns", "key": "tls_rpt_rua", "value": ""},
]


# ---------------------------------------------------------------------------
# RBAC seed
# ---------------------------------------------------------------------------


async def seed_rbac_data(session: AsyncSession) -> None:
    """Seed built-in RBAC roles and policies if the roles table is empty.

    All seeded records have ``is_system=True`` and cannot be deleted or modified.
    Idempotent: skips if roles already exist.
    """
    count_result = await session.execute(select(func.count()).select_from(Role))
    role_count = count_result.scalar_one()

    if role_count > 0:
        logger.info("RBAC data already exists (%d roles), skipping seed", role_count)
        return

    logger.info(
        "Seeding RBAC data: %d policies, %d roles", len(BUILTIN_POLICIES), len(BUILTIN_ROLES)
    )

    # Create policies
    policy_map: dict[str, Policy] = {}
    for pdata in BUILTIN_POLICIES:
        policy = Policy(
            name=pdata["name"],
            description=pdata["description"],
            document=pdata["document"],
            is_system=True,
            is_active=True,
        )
        session.add(policy)
        policy_map[pdata["name"]] = policy

    await session.flush()

    # Create roles and attach policies
    for rdata in BUILTIN_ROLES:
        role = Role(
            name=rdata["name"],
            description=rdata["description"],
            is_system=True,
            is_active=True,
        )
        session.add(role)
        await session.flush()

        for policy_name in rdata["policies"]:
            policy = policy_map[policy_name]
            role_policy = RolePolicy(
                role_id=role.id,
                policy_id=policy.id,
            )
            session.add(role_policy)

    await session.flush()
    logger.info("RBAC seed complete")


# ---------------------------------------------------------------------------
# Config seed
# ---------------------------------------------------------------------------


async def seed_config_data(
    session: AsyncSession,
    seed_path: str | Path | None = None,
) -> None:
    """Seed server_config table if empty.

    Loads from ``config.seed.yaml`` if it exists, otherwise uses built-in defaults.
    Idempotent: skips if config data already exists.

    Args:
        session: Active DB session.
        seed_path: Path to ``config.seed.yaml`` (optional).
    """
    count_result = await session.execute(select(func.count()).select_from(ServerConfig))
    config_count = count_result.scalar_one()

    if config_count > 0:
        logger.info("Config data already exists (%d entries), skipping seed", config_count)
        return

    # Try loading from seed file
    seed_entries = DEFAULT_CONFIG_SEED
    if seed_path:
        path = Path(seed_path)
        if path.exists():
            logger.info("Loading config seed from %s", path)
            data = load_seed_data(path)
            if "config" in data and isinstance(data["config"], list):
                seed_entries = data["config"]
        else:
            logger.warning("Seed file not found: %s, using defaults", path)

    logger.info("Seeding server_config: %d entries", len(seed_entries))
    for entry in seed_entries:
        config = ServerConfig(
            namespace=entry["namespace"],
            key=entry["key"],
            value=entry["value"],
        )
        session.add(config)

    await session.flush()
    logger.info("Config seed complete")


# ---------------------------------------------------------------------------
# Admin bootstrap
# ---------------------------------------------------------------------------


async def auto_create_admin(
    session: AsyncSession,
    config: BaseConfig,
) -> None:
    """Auto-create the initial admin user on first boot.

    MVP-D-01: If the users table is empty and ``MAIL_ADMIN_EMAIL`` +
    ``MAIL_ADMIN_PASSWORD`` env vars are set, create:
    - User record with Argon2id-hashed password
    - Domain record (extracted from admin email)
    - Personal Mailbox (address = admin email)
    - super_admin role assignment
    - mailbox_user role assignment
    - Local AuthProviderLink

    Idempotent: skips if any users exist.

    Args:
        session: Active DB session.
        config: Application config containing admin env vars.
    """
    # Check if users already exist
    count_result = await session.execute(select(func.count()).select_from(User))
    user_count = count_result.scalar_one()

    if user_count > 0:
        logger.info("Users already exist (%d), skipping admin bootstrap", user_count)
        return

    admin_email = config.mail_admin_email
    admin_password = config.mail_admin_password

    if not admin_email or not admin_password:
        logger.warning(
            "MAIL_ADMIN_EMAIL and/or MAIL_ADMIN_PASSWORD not set. "
            "Cannot create initial admin user. Dashboard login will be impossible. "
            "Use 'python -m auth_service create-admin' to create one manually."
        )
        return

    logger.info("Creating initial admin user: %s", admin_email)

    # Derive username from email
    username = admin_email.split("@")[0]
    domain_name = admin_email.split("@")[1]

    # 1. Create user
    user = User(
        username=username,
        primary_email=admin_email,
        display_name="Admin",
        password_hash=hash_password(admin_password),
        preferred_language=config.default_language,
    )
    session.add(user)
    await session.flush()

    # 2. Create or get domain
    stmt = select(Domain).where(Domain.name == domain_name)
    result = await session.execute(stmt)
    domain = result.scalar_one_or_none()

    if domain is None:
        domain = Domain(name=domain_name, is_active=True)
        session.add(domain)
        await session.flush()

    # 3. Create personal mailbox
    mailbox = Mailbox(
        address=admin_email,
        domain_id=domain.id,
        owner_id=user.id,
        type=MailboxType.PERSONAL,
        quota_bytes=0,
        is_active=True,
    )
    session.add(mailbox)
    await session.flush()

    # 4. Assign super_admin role
    stmt_role = select(Role).where(Role.name == "super_admin")
    result = await session.execute(stmt_role)
    super_admin_role = result.scalar_one_or_none()

    if super_admin_role:
        user_role = UserRole(
            user_id=user.id,
            role_id=super_admin_role.id,
            scope=None,
        )
        session.add(user_role)

    # 5. Assign mailbox_user role
    stmt_mbu = select(Role).where(Role.name == "mailbox_user")
    result = await session.execute(stmt_mbu)
    mailbox_user_role = result.scalar_one_or_none()

    if mailbox_user_role:
        user_role_mbu = UserRole(
            user_id=user.id,
            role_id=mailbox_user_role.id,
            scope=None,
        )
        session.add(user_role_mbu)

    # 6. Create AuthProviderLink for local
    link = AuthProviderLink(
        user_id=user.id,
        provider_type=ProviderType.LOCAL,
        provider_name="local",
        provider_user_id=str(user.id),
    )
    session.add(link)

    await session.flush()
    logger.info(
        "Admin bootstrap complete: user=%s, email=%s, roles=[super_admin, mailbox_user]",
        user.id,
        admin_email,
    )


# ---------------------------------------------------------------------------
# CLI admin creation (MVP-D-02)
# ---------------------------------------------------------------------------


async def cli_create_admin(
    email: str,
    password: str,
    session: AsyncSession,
) -> None:
    """Create an admin user from the CLI.

    Used by ``python -m auth_service create-admin --email X --password Y``.

    Args:
        email: Admin email address.
        password: Admin password (will be hashed).
        session: Active DB session.

    Raises:
        SystemExit: If a user with that email already exists.
    """
    # Check for existing user with this email
    stmt = select(User).where(User.primary_email == email)
    result = await session.execute(stmt)
    existing = result.scalar_one_or_none()

    if existing is not None:
        logger.error("User with email %s already exists (id=%s)", email, existing.id)
        raise SystemExit(f"Error: User with email '{email}' already exists.")

    username = email.split("@")[0]
    domain_name = email.split("@")[1]

    # Create user
    user = User(
        username=username,
        primary_email=email,
        display_name="Admin",
        password_hash=hash_password(password),
    )
    session.add(user)
    await session.flush()

    # Domain
    stmt_d = select(Domain).where(Domain.name == domain_name)
    result = await session.execute(stmt_d)
    domain = result.scalar_one_or_none()
    if domain is None:
        domain = Domain(name=domain_name, is_active=True)
        session.add(domain)
        await session.flush()

    # Mailbox
    mailbox = Mailbox(
        address=email,
        domain_id=domain.id,
        owner_id=user.id,
        type=MailboxType.PERSONAL,
        quota_bytes=0,
        is_active=True,
    )
    session.add(mailbox)
    await session.flush()

    # Assign super_admin + mailbox_user
    for role_name in ("super_admin", "mailbox_user"):
        stmt_r = select(Role).where(Role.name == role_name)
        result = await session.execute(stmt_r)
        role = result.scalar_one_or_none()
        if role:
            ur = UserRole(user_id=user.id, role_id=role.id, scope=None)
            session.add(ur)

    # Auth provider link
    link = AuthProviderLink(
        user_id=user.id,
        provider_type=ProviderType.LOCAL,
        provider_name="local",
        provider_user_id=str(user.id),
    )
    session.add(link)

    await session.flush()
    logger.info("CLI admin created: email=%s, user_id=%s", email, user.id)
