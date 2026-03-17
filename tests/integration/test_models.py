"""Integration tests for core model operations against a real PostgreSQL database."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mail_common.models.config import ConfigHistory, ServerConfig
from mail_common.models.domain import Domain
from mail_common.models.mailbox import Mailbox, MailboxType
from mail_common.models.message import (
    ImapFolder,
    ImapFolderMessage,
    Message,
    MessageDirection,
    MessageStatus,
)
from mail_common.models.queue import OutboundMessage, OutboundStatus
from mail_common.models.user import User


@pytest.mark.integration
async def test_create_domain(session: AsyncSession) -> None:
    """Domain can be created and queried."""
    domain = Domain(id=uuid.uuid4(), name="integration.example.com", is_active=True)
    session.add(domain)
    await session.flush()

    result = await session.execute(select(Domain).where(Domain.name == "integration.example.com"))
    fetched = result.scalar_one()
    assert fetched.name == "integration.example.com"
    assert fetched.is_active is True


@pytest.mark.integration
async def test_create_user_with_mailbox(session: AsyncSession, seed_domain) -> None:
    """User creation with personal mailbox and IMAP folders works end-to-end."""
    user = User(
        id=uuid.uuid4(),
        username="intuser",
        primary_email=f"intuser@{seed_domain.name}",
        preferred_language="ko",
    )
    session.add(user)
    await session.flush()

    mailbox = Mailbox(
        id=uuid.uuid4(),
        address=user.primary_email,
        domain_id=seed_domain.id,
        owner_id=user.id,
        type=MailboxType.PERSONAL,
    )
    session.add(mailbox)
    await session.flush()

    for name in ("INBOX", "Sent", "Drafts", "Trash", "Junk"):
        session.add(ImapFolder(mailbox_id=mailbox.id, name=name))
    await session.flush()

    # Verify folders
    result = await session.execute(select(ImapFolder).where(ImapFolder.mailbox_id == mailbox.id))
    folders = list(result.scalars().all())
    assert len(folders) == 5
    assert {f.name for f in folders} == {"INBOX", "Sent", "Drafts", "Trash", "Junk"}


@pytest.mark.integration
async def test_shared_mailbox_crud(session: AsyncSession, seed_domain) -> None:
    """Shared mailbox can be created, updated, and deleted."""
    mailbox = Mailbox(
        id=uuid.uuid4(),
        address=f"support@{seed_domain.name}",
        domain_id=seed_domain.id,
        owner_id=None,
        type=MailboxType.SHARED,
        quota_bytes=1_000_000,
    )
    session.add(mailbox)
    await session.flush()

    # Update quota
    mailbox.quota_bytes = 2_000_000
    await session.flush()

    result = await session.execute(select(Mailbox).where(Mailbox.id == mailbox.id))
    updated = result.scalar_one()
    assert updated.quota_bytes == 2_000_000

    # Delete
    await session.delete(updated)
    await session.flush()

    result = await session.execute(select(Mailbox).where(Mailbox.id == mailbox.id))
    assert result.scalar_one_or_none() is None


@pytest.mark.integration
async def test_message_delivery_to_inbox(session: AsyncSession, seed_user) -> None:
    """Message can be stored and linked to a mailbox INBOX folder."""
    user, mailbox = seed_user

    # Find INBOX folder
    result = await session.execute(
        select(ImapFolder).where(
            ImapFolder.mailbox_id == mailbox.id,
            ImapFolder.name == "INBOX",
        )
    )
    inbox = result.scalar_one()

    # Create a message
    msg = Message(
        id=uuid.uuid4(),
        sender="sender@external.com",
        recipients=[{"address": mailbox.address}],
        subject="Test Integration Message",
        raw=b"From: sender@external.com\r\nSubject: Test\r\n\r\nBody",
        size=50,
        direction=MessageDirection.INBOUND,
        status=MessageStatus.DELIVERED,
    )
    session.add(msg)
    await session.flush()

    # Link to INBOX
    ifm = ImapFolderMessage(
        folder_id=inbox.id,
        message_id=msg.id,
        uid=inbox.uid_next,
        flags=["\\Recent"],
    )
    session.add(ifm)
    inbox.uid_next += 1
    inbox.message_count += 1
    await session.flush()

    # Query inbox messages
    result = await session.execute(
        select(ImapFolderMessage, Message)
        .join(Message, ImapFolderMessage.message_id == Message.id)
        .where(ImapFolderMessage.folder_id == inbox.id)
    )
    rows = result.all()
    assert len(rows) == 1
    fetched_ifm, fetched_msg = rows[0]
    assert fetched_msg.subject == "Test Integration Message"
    assert fetched_msg.sender == "sender@external.com"
    assert "\\Recent" in fetched_ifm.flags


@pytest.mark.integration
async def test_outbound_queue_and_delivery_log(session: AsyncSession, seed_user) -> None:
    """Outbound message queue entries can be created and queried by sender."""
    user, mailbox = seed_user

    msg = Message(
        id=uuid.uuid4(),
        sender=mailbox.address,
        recipients=[{"address": "recipient@external.com"}],
        subject="Outbound Test",
        raw=b"From: test\r\nSubject: Outbound\r\n\r\nBody",
        size=40,
        direction=MessageDirection.OUTBOUND,
        status=MessageStatus.DELIVERED,
    )
    session.add(msg)
    await session.flush()

    outbound = OutboundMessage(
        id=uuid.uuid4(),
        message_id=msg.id,
        sender=mailbox.address,
        recipient="recipient@external.com",
        status=OutboundStatus.SENT,
        retry_count=0,
    )
    session.add(outbound)
    await session.flush()

    # Query delivery log by sender address
    result = await session.execute(
        select(OutboundMessage).where(OutboundMessage.sender == mailbox.address)
    )
    entries = list(result.scalars().all())
    assert len(entries) == 1
    assert entries[0].recipient == "recipient@external.com"
    assert entries[0].status == OutboundStatus.SENT


@pytest.mark.integration
async def test_config_and_audit_trail(session: AsyncSession) -> None:
    """ServerConfig changes create ConfigHistory audit entries."""
    config = ServerConfig(
        id=uuid.uuid4(),
        namespace="system",
        key="test_setting",
        value="initial",
    )
    session.add(config)
    await session.flush()

    # Record a change in history
    history = ConfigHistory(
        id=uuid.uuid4(),
        config_id=config.id,
        old_value="initial",
        new_value="updated",
    )
    session.add(history)
    config.value = "updated"
    await session.flush()

    # Query audit trail
    result = await session.execute(
        select(ConfigHistory).where(ConfigHistory.config_id == config.id)
    )
    entries = list(result.scalars().all())
    assert len(entries) == 1
    assert entries[0].old_value == "initial"
    assert entries[0].new_value == "updated"
