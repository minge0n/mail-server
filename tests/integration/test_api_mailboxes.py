"""Integration tests for Admin API endpoints against a real PostgreSQL database."""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.deps import get_session, require_authenticated_user, require_dashboard_access
from admin_api.routes import mailboxes, portal_me, users
from mail_common.models.domain import Domain
from mail_common.models.mailbox import Mailbox, MailboxType
from mail_common.models.message import ImapFolder


ADMIN_USER: dict[str, Any] = {
    "sub": str(uuid.uuid4()),
    "email": "admin@test.example.com",
    "roles": ["super_admin"],
    "mailboxes": [],
}


@pytest_asyncio.fixture
async def api_client(session: AsyncSession, seed_domain) -> AsyncClient:
    """Create an async test client with real DB session."""
    app = FastAPI()
    app.include_router(mailboxes.router)
    app.include_router(users.router)

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[require_dashboard_access] = lambda: ADMIN_USER

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.mark.integration
async def test_create_shared_mailbox_via_api(
    api_client: AsyncClient,
    seed_domain: Domain,
) -> None:
    """POST /mailboxes creates a shared mailbox with IMAP folders."""
    response = await api_client.post(
        "/mailboxes",
        json={
            "address": f"support@{seed_domain.name}",
            "domain_id": str(seed_domain.id),
            "type": "shared",
            "quota_bytes": 500_000,
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert data["address"] == f"support@{seed_domain.name}"
    assert data["type"] == "shared"
    assert data["quota_bytes"] == 500_000


@pytest.mark.integration
async def test_create_personal_mailbox_rejected(
    api_client: AsyncClient,
    seed_domain: Domain,
) -> None:
    """POST /mailboxes rejects personal mailbox creation."""
    response = await api_client.post(
        "/mailboxes",
        json={
            "address": f"personal@{seed_domain.name}",
            "domain_id": str(seed_domain.id),
            "type": "personal",
            "quota_bytes": 0,
        },
    )
    assert response.status_code == 400
    assert "auto-created" in response.json()["detail"].lower()


@pytest.mark.integration
async def test_update_mailbox_quota(
    api_client: AsyncClient,
    session: AsyncSession,
    seed_domain: Domain,
) -> None:
    """PATCH /mailboxes/{id} updates quota."""
    mailbox = Mailbox(
        id=uuid.uuid4(),
        address=f"quota-test@{seed_domain.name}",
        domain_id=seed_domain.id,
        type=MailboxType.SHARED,
    )
    session.add(mailbox)
    await session.flush()

    response = await api_client.patch(
        f"/mailboxes/{mailbox.id}",
        json={"quota_bytes": 999_999},
    )
    assert response.status_code == 200
    assert response.json()["quota_bytes"] == 999_999


@pytest.mark.integration
async def test_delete_shared_mailbox(
    api_client: AsyncClient,
    session: AsyncSession,
    seed_domain: Domain,
) -> None:
    """DELETE /mailboxes/{id} deletes a shared mailbox."""
    mailbox = Mailbox(
        id=uuid.uuid4(),
        address=f"delete-me@{seed_domain.name}",
        domain_id=seed_domain.id,
        type=MailboxType.SHARED,
    )
    session.add(mailbox)
    await session.flush()

    response = await api_client.delete(f"/mailboxes/{mailbox.id}")
    assert response.status_code == 204


@pytest.mark.integration
async def test_delete_personal_mailbox_rejected(
    api_client: AsyncClient,
    session: AsyncSession,
    seed_user,
) -> None:
    """DELETE /mailboxes/{id} rejects personal mailbox deletion."""
    _, mailbox = seed_user
    response = await api_client.delete(f"/mailboxes/{mailbox.id}")
    assert response.status_code == 400
    assert "personal" in response.json()["detail"].lower()


@pytest.mark.integration
async def test_list_mailboxes_with_filters(
    api_client: AsyncClient,
    session: AsyncSession,
    seed_domain: Domain,
    seed_user,
) -> None:
    """GET /mailboxes returns filtered results."""
    # seed_user already created a personal mailbox
    shared = Mailbox(
        id=uuid.uuid4(),
        address=f"shared-list@{seed_domain.name}",
        domain_id=seed_domain.id,
        type=MailboxType.SHARED,
    )
    session.add(shared)
    await session.flush()

    # Filter by type=shared
    response = await api_client.get("/mailboxes", params={"type": "shared"})
    assert response.status_code == 200
    data = response.json()
    assert all(m["type"] == "shared" for m in data)
