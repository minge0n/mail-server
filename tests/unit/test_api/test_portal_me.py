"""Unit tests for portal self-service mailbox routes and dependencies."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from admin_api.deps import get_session, require_authenticated_user
from admin_api.routes.portal_me import router
from mail_common.models.domain import Domain
from mail_common.models.mailbox import Mailbox, MailboxType
from mail_common.models.rbac import UserRole


PORTAL_USER = {
    "sub": str(uuid.uuid4()),
    "email": "alice@example.com",
    "roles": ["mailbox_user"],
    "mailboxes": ["alice@example.com"],
}


def _mailbox(
    *,
    address: str,
    owner_id: str | None,
    domain: str = "example.com",
    mailbox_type: MailboxType = MailboxType.PERSONAL,
) -> Mailbox:
    domain_obj = Domain(id=uuid.uuid4(), name=domain, is_active=True)
    mailbox = Mailbox(
        id=uuid.uuid4(),
        address=address,
        domain_id=domain_obj.id,
        owner_id=uuid.UUID(owner_id) if owner_id is not None else None,
        type=mailbox_type,
        quota_bytes=0,
        used_bytes=0,
        max_aliases=0,
        is_active=True,
    )
    mailbox.domain = domain_obj
    return mailbox


def _scoped_user_role(*, mailbox_patterns: list[str] | None = None) -> UserRole:
    return UserRole(
        id=uuid.uuid4(),
        user_id=uuid.UUID(PORTAL_USER["sub"]),
        role_id=uuid.uuid4(),
        scope={"mailboxes": mailbox_patterns or []},
    )


@pytest.fixture
def mock_session() -> AsyncMock:
    session = AsyncMock()
    session.flush = AsyncMock()
    return session


@pytest.fixture
def client(mock_session: AsyncMock) -> TestClient:
    app = FastAPI()
    app.include_router(router)

    async def override_session():
        yield mock_session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[require_authenticated_user] = lambda: PORTAL_USER
    return TestClient(app)


@pytest.mark.unit
def test_list_my_mailboxes_returns_owned_and_delegated_with_capabilities(
    client: TestClient,
    mock_session: AsyncMock,
) -> None:
    owned = _mailbox(address="alice@example.com", owner_id=PORTAL_USER["sub"])
    delegated = _mailbox(
        address="info@example.com",
        owner_id=None,
        mailbox_type=MailboxType.SHARED,
    )
    delegated_scope = _scoped_user_role(mailbox_patterns=["info@example.com"])

    execute_results = [
        MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[owned])))),
        MagicMock(
            scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[delegated_scope])))
        ),
        MagicMock(
            scalars=MagicMock(
                return_value=MagicMock(all=MagicMock(return_value=[owned, delegated]))
            )
        ),
    ]
    mock_session.execute.side_effect = execute_results

    permission_map = {
        ("alice@example.com", "mail:read"): True,
        ("alice@example.com", "mail:send"): True,
        ("alice@example.com", "mail:manage"): True,
        ("alice@example.com", "mail:history:read"): True,
        ("alice@example.com", "mail:delivery-log:read"): True,
        ("alice@example.com", "mail:audit:read"): True,
        ("info@example.com", "mail:read"): False,
        ("info@example.com", "mail:send"): True,
        ("info@example.com", "mail:manage"): False,
        ("info@example.com", "mail:history:read"): False,
        ("info@example.com", "mail:delivery-log:read"): False,
        ("info@example.com", "mail:audit:read"): False,
    }

    async def fake_check_permission(request, *, user_id: str, action: str, resource: str) -> bool:
        address = resource.removeprefix("mailbox:")
        return permission_map[(address, action)]

    with patch(
        "admin_api.routes.portal_me._check_mailbox_permission", side_effect=fake_check_permission
    ):
        response = client.get("/me/mailboxes")

    assert response.status_code == 200
    data = response.json()
    assert [item["address"] for item in data] == ["alice@example.com", "info@example.com"]
    assert data[0]["access_type"] == "owner"
    assert data[0]["capabilities"]["can_view_history"] is True
    assert data[1]["access_type"] == "delegated"
    assert data[1]["capabilities"] == {
        "can_read": False,
        "can_send": True,
        "can_manage": False,
        "can_view_history": False,
        "can_view_delivery_log": False,
        "can_view_audit": False,
    }


@pytest.mark.unit
def test_list_my_mailboxes_filters_out_candidates_without_permissions(
    client: TestClient,
    mock_session: AsyncMock,
) -> None:
    owned = _mailbox(address="alice@example.com", owner_id=PORTAL_USER["sub"])
    unrelated = _mailbox(
        address="hidden@example.com", owner_id=None, mailbox_type=MailboxType.SHARED
    )
    delegated_scope = _scoped_user_role(mailbox_patterns=["hidden@example.com"])

    execute_results = [
        MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[owned])))),
        MagicMock(
            scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[delegated_scope])))
        ),
        MagicMock(
            scalars=MagicMock(
                return_value=MagicMock(all=MagicMock(return_value=[owned, unrelated]))
            )
        ),
    ]
    mock_session.execute.side_effect = execute_results

    async def fake_check_permission(request, *, user_id: str, action: str, resource: str) -> bool:
        address = resource.removeprefix("mailbox:")
        return address == "alice@example.com"

    with patch(
        "admin_api.routes.portal_me._check_mailbox_permission", side_effect=fake_check_permission
    ):
        response = client.get("/me/mailboxes")

    assert response.status_code == 200
    data = response.json()
    assert [item["address"] for item in data] == ["alice@example.com"]


@pytest.mark.unit
def test_history_stub_requires_permission() -> None:
    from fastapi import HTTPException

    from admin_api.deps import require_mailbox_access

    dependency = require_mailbox_access("mail:history:read")
    request = MagicMock()
    request.app.state.settings.auth_service_url = "http://auth"
    session = AsyncMock()
    mailbox = _mailbox(address="alice@example.com", owner_id=PORTAL_USER["sub"])
    session.get.return_value = mailbox

    async def fake_check_permission(request, *, user_id: str, action: str, resource: str) -> bool:
        return False

    with patch("admin_api.deps._check_mailbox_permission", side_effect=fake_check_permission):
        with pytest.raises(HTTPException) as exc_info:
            import asyncio

            asyncio.run(
                dependency(
                    mailbox_id=str(mailbox.id),
                    request=request,
                    user=PORTAL_USER,
                    session=session,
                )
            )

    assert exc_info.value.status_code == 403
