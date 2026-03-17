"""Setup wizard endpoints — first-time server provisioning.

These endpoints are only active before setup is completed.
After ``POST /setup/complete`` succeeds, they return 409 on subsequent calls.
No authentication is required (the first admin is created during setup).
"""

import logging
from typing import Any

from argon2 import PasswordHasher
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mail_common.models import (
    Domain,
    ImapFolder,
    Mailbox,
    Policy,
    Role,
    RolePolicy,
    ServerConfig,
    User,
    UserRole,
)
from mail_common.models.mailbox import MailboxType

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/setup", tags=["setup"])

ph = PasswordHasher()

# Default IMAP folders created for every new personal mailbox.
DEFAULT_IMAP_FOLDERS = ("INBOX", "Sent", "Drafts", "Trash", "Junk")


# ---------------------------------------------------------------------------
# Seed data — Python constants, no YAML.
# Canonical source: auth_service.bootstrap (reused here to avoid import
# across service boundaries in Docker).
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
        "description": "Full mail and mailbox access (scoped by domain)",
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
    {"name": "super_admin", "description": "Full system administrator", "policies": ["FullAccess"]},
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
    {"name": "auditor", "description": "Read-only auditor", "policies": ["ReadOnly"]},
    {
        "name": "mailbox_user",
        "description": "Standard mail user (auto-assigned)",
        "policies": ["MailboxOwnerFull", "ApiKeySelfManage"],
    },
]

DEFAULT_CONFIG: list[dict[str, Any]] = [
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
# Request / Response models
# ---------------------------------------------------------------------------


class SetupStatusResponse(BaseModel):
    """Response for GET /setup/status."""

    setup_completed: bool
    current_step: int | None = None


class SetupCompleteRequest(BaseModel):
    """Request body for POST /setup/complete."""

    language: str = Field(default="en", pattern=r"^(en|ko)$")
    admin_username: str = Field(min_length=1, max_length=255)
    admin_email: str = Field(min_length=3, max_length=255)
    admin_password: str = Field(min_length=8, max_length=255)
    hostname: str = Field(min_length=1, max_length=255)
    server_mode: str = Field(default="both", pattern=r"^(inbound|outbound|both)$")
    domain: str = Field(min_length=1, max_length=255)

    @field_validator("admin_email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        """Basic email format validation without email-validator dependency."""
        if "@" not in v or "." not in v.split("@")[-1]:
            msg = "Invalid email address"
            raise ValueError(msg)
        return v.strip().lower()


class SetupCompleteResponse(BaseModel):
    """Response for POST /setup/complete."""

    success: bool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def is_setup_completed(session: AsyncSession) -> bool:
    """Check whether the system setup has already been completed."""
    result = await session.execute(
        select(ServerConfig.value).where(
            ServerConfig.namespace == "system",
            ServerConfig.key == "setup_completed",
        )
    )
    value = result.scalar_one_or_none()
    return value is True


async def _seed_rbac(session: AsyncSession) -> None:
    """Seed built-in RBAC policies and roles from Python constants."""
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
            policy = policy_map.get(policy_name)
            if policy is not None:
                session.add(RolePolicy(role_id=role.id, policy_id=policy.id))

    await session.flush()


async def _seed_config(
    session: AsyncSession,
    *,
    overrides: dict[tuple[str, str], Any] | None = None,
) -> None:
    """Seed server_config table from Python constants with optional overrides."""
    for entry in DEFAULT_CONFIG:
        ns, key, value = entry["namespace"], entry["key"], entry["value"]
        # Apply override if present
        if overrides and (ns, key) in overrides:
            value = overrides[(ns, key)]
        session.add(ServerConfig(namespace=ns, key=key, value=value))

    await session.flush()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("/status", response_model=SetupStatusResponse)
async def get_setup_status(request: Request) -> SetupStatusResponse:
    """Check whether first-time setup has been completed.

    Always accessible — no authentication required.
    """
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        completed = await is_setup_completed(session)

    return SetupStatusResponse(
        setup_completed=completed,
        current_step=None if completed else 1,
    )


@router.post("/complete", response_model=SetupCompleteResponse, status_code=201)
async def complete_setup(body: SetupCompleteRequest, request: Request) -> SetupCompleteResponse:
    """Run the first-time setup wizard in a single transaction.

    Provisions RBAC, default config, admin user, domain, and mailbox.
    Rejects with 409 if setup has already been completed.
    """
    session_factory = request.app.state.session_factory

    async with session_factory() as session:
        try:
            # Guard: reject if already completed
            if await is_setup_completed(session):
                raise HTTPException(
                    status_code=409,
                    detail="Setup has already been completed",
                )

            # 1. Seed RBAC (policies + roles)
            await _seed_rbac(session)

            # 2. Seed default config with wizard overrides
            await _seed_config(
                session,
                overrides={
                    ("server", "hostname"): body.hostname,
                    ("server", "mode"): body.server_mode,
                },
            )

            # 3. Create admin user
            admin_user = User(
                username=body.admin_username,
                primary_email=body.admin_email,
                display_name=body.admin_username,
                password_hash=ph.hash(body.admin_password),
                preferred_language=body.language,
            )
            session.add(admin_user)
            await session.flush()

            # 4. Create domain
            domain_name = body.domain.strip().lower()
            domain = Domain(name=domain_name)
            session.add(domain)
            await session.flush()

            # 5. Create admin's personal mailbox
            mailbox = Mailbox(
                address=body.admin_email,
                domain_id=domain.id,
                owner_id=admin_user.id,
                type=MailboxType.PERSONAL,
            )
            session.add(mailbox)
            await session.flush()

            # Create default IMAP folders
            for folder_name in DEFAULT_IMAP_FOLDERS:
                session.add(ImapFolder(mailbox_id=mailbox.id, name=folder_name))

            # 6. Assign super_admin + mailbox_user roles
            for role_name in ("super_admin", "mailbox_user"):
                result = await session.execute(select(Role).where(Role.name == role_name))
                role = result.scalar_one_or_none()
                if role is not None:
                    scope = None
                    if role_name == "mailbox_user":
                        scope = {"mailboxes": [body.admin_email]}
                    session.add(UserRole(user_id=admin_user.id, role_id=role.id, scope=scope))

            # 7. Mark setup as completed
            session.add(ServerConfig(namespace="system", key="setup_completed", value=True))

            await session.flush()
            await session.commit()

            # Flip app-level flag so the guard middleware lets traffic through
            request.app.state.setup_completed = True

            logger.info(
                "Setup completed: admin=%s, domain=%s, hostname=%s",
                body.admin_username,
                domain_name,
                body.hostname,
            )

            return SetupCompleteResponse(success=True)

        except HTTPException:
            await session.rollback()
            raise
        except Exception:
            await session.rollback()
            logger.exception("Setup failed")
            raise HTTPException(
                status_code=500,
                detail="Setup failed due to an internal error",
            ) from None
