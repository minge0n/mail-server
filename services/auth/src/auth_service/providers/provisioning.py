"""Shared user provisioning logic for OIDC and SAML providers.

Centralises the ``provision_or_link`` flow so both OIDCProvider and
SAMLProvider share identical user-creation / auto-link semantics.

Logic:
1. Check ``auth_provider_links`` for an existing link -> return user.
2. Check ``users`` for a matching ``primary_email``:
   - If found AND ``email_verified=True``: auto-link to existing user.
   - If found AND ``email_verified=False``: reject (security).
3. If no match: create new User + personal Mailbox + default IMAP
   folders + assign ``mailbox_user`` role.
"""

from __future__ import annotations

import logging
import secrets

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mail_common.models.domain import Domain
from mail_common.models.mailbox import Mailbox, MailboxType
from mail_common.models.message import ImapFolder
from mail_common.models.rbac import Role, UserRole
from mail_common.models.user import AuthProviderLink, ProviderType, User, UserStatus

logger = logging.getLogger(__name__)

# Default IMAP folders created for new users.
DEFAULT_IMAP_FOLDERS = ("INBOX", "Drafts", "Sent", "Trash", "Junk")


async def provision_or_link(
    *,
    email: str,
    name: str,
    provider_type: ProviderType,
    provider_name: str,
    provider_user_id: str,
    email_verified: bool,
    session: AsyncSession,
) -> User:
    """Provision a new user or link to an existing one.

    This function is provider-agnostic: callers pass in the
    ``provider_type`` (OIDC or SAML) so the created
    ``AuthProviderLink`` records the correct discriminator.

    Args:
        email: User's email from the identity provider.
        name: User's display name from the identity provider.
        provider_type: The ``ProviderType`` enum value (OIDC or SAML).
        provider_name: Slug of the provider (e.g. ``google``, ``okta``).
        provider_user_id: User's unique ID at the identity provider.
        email_verified: Whether the provider has verified the email.
        session: Active async DB session.

    Returns:
        The User (existing or newly created).

    Raises:
        ValueError: If auto-link is rejected due to unverified email,
            or the linked user is inactive / not found.
    """
    # 1. Check for existing provider link
    link_stmt = select(AuthProviderLink).where(
        AuthProviderLink.provider_type == provider_type,
        AuthProviderLink.provider_name == provider_name,
        AuthProviderLink.provider_user_id == provider_user_id,
    )
    link_result = await session.execute(link_stmt)
    existing_link = link_result.scalar_one_or_none()

    if existing_link is not None:
        user_stmt = select(User).where(User.id == existing_link.user_id)
        user_result = await session.execute(user_stmt)
        user = user_result.scalar_one_or_none()
        if user is not None and user.status == UserStatus.ACTIVE:
            return user
        if user is not None:
            raise ValueError(f"User account is {user.status.value}")
        raise ValueError("Linked user not found")

    # 2. Check for existing user with matching email
    user_stmt = select(User).where(User.primary_email == email)
    user_result = await session.execute(user_stmt)
    existing_user = user_result.scalar_one_or_none()

    if existing_user is not None:
        if not email_verified:
            raise ValueError(
                f"Cannot auto-link to existing user: provider "
                f"'{provider_name}' did not verify the email address '{email}'. "
                f"Auto-linking requires email_verified=true."
            )

        # Auto-link verified email to existing user
        link = AuthProviderLink(
            user_id=existing_user.id,
            provider_type=provider_type,
            provider_name=provider_name,
            provider_user_id=provider_user_id,
        )
        session.add(link)
        await session.flush()
        logger.info(
            "Auto-linked %s provider '%s' (sub=%s) to existing user %s",
            provider_type.value,
            provider_name,
            provider_user_id,
            existing_user.id,
        )
        return existing_user

    # 3. Create new user
    username = _derive_username(email)
    user = User(
        username=username,
        primary_email=email,
        display_name=name or username,
        password_hash=None,  # Federated users have no local password
    )
    session.add(user)
    await session.flush()

    # Create AuthProviderLink
    link = AuthProviderLink(
        user_id=user.id,
        provider_type=provider_type,
        provider_name=provider_name,
        provider_user_id=provider_user_id,
    )
    session.add(link)

    # Create domain if needed
    domain_name = email.rsplit("@", 1)[1]
    domain_stmt = select(Domain).where(Domain.name == domain_name)
    domain_result = await session.execute(domain_stmt)
    domain = domain_result.scalar_one_or_none()

    if domain is None:
        domain = Domain(name=domain_name, is_active=True)
        session.add(domain)
        await session.flush()

    # Create personal mailbox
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

    # Create default IMAP folders
    for folder_name in DEFAULT_IMAP_FOLDERS:
        folder = ImapFolder(
            mailbox_id=mailbox.id,
            name=folder_name,
            uid_validity=1,
            uid_next=1,
            message_count=0,
            recent_count=0,
        )
        session.add(folder)

    # Assign mailbox_user role
    role_stmt = select(Role).where(Role.name == "mailbox_user")
    role_result = await session.execute(role_stmt)
    mailbox_user_role = role_result.scalar_one_or_none()

    if mailbox_user_role:
        user_role = UserRole(
            user_id=user.id,
            role_id=mailbox_user_role.id,
            scope=None,
        )
        session.add(user_role)

    await session.flush()
    logger.info(
        "Provisioned new user from %s: provider=%s, email=%s, user_id=%s",
        provider_type.value,
        provider_name,
        email,
        user.id,
    )
    return user


def _derive_username(email: str) -> str:
    """Derive a unique username from an email address.

    Takes the local part before ``@`` and appends a short random suffix
    to avoid collisions.

    Args:
        email: The user's email address.

    Returns:
        A username string (e.g., ``john_a1b2``).
    """
    local = email.split("@")[0]
    suffix = secrets.token_hex(2)  # 4-char hex suffix
    return f"{local}_{suffix}"
