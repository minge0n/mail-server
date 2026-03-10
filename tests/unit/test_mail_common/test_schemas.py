"""Unit tests for mail_common.schemas module — Pydantic validation."""

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from mail_common.schemas.apikey import ApiKeyCreate, ApiKeyCreateResponse, ApiKeyResponse
from mail_common.schemas.config import (
    ConfigNamespaceResponse,
    ServerConfigCreate,
    ServerConfigResponse,
    ServerConfigUpdate,
)
from mail_common.schemas.domain import DnsVerificationResult, DomainCreate, DomainResponse
from mail_common.schemas.mailbox import MailboxCreate, MailboxResponse, MailboxUpdate
from mail_common.schemas.message import DeliveryResult, FilterResult, MessageEnvelope
from mail_common.schemas.rbac import (
    PolicyCreate,
    PolicyDocument,
    PolicyResponse,
    PolicyStatement,
    PolicyUpdate,
    RbacSimulateRequest,
    RbacSimulateResponse,
    RoleCreate,
    RoleResponse,
    RoleUpdate,
    UserRoleAssign,
    UserRoleResponse,
)
from mail_common.schemas.user import (
    AliasCreate,
    AliasResponse,
    AuthProviderInfo,
    UserCreate,
    UserResponse,
    UserUpdate,
)

_NOW = datetime.now(UTC)
_UUID = uuid.uuid4()
_UUID2 = uuid.uuid4()


# ===================================================================
# UserCreate
# ===================================================================


@pytest.mark.unit
class TestUserCreate:
    def test_valid_minimal(self) -> None:
        u = UserCreate(username="alice", primary_email="alice@example.com")
        assert u.username == "alice"
        assert u.primary_email == "alice@example.com"
        assert u.password is None
        assert u.preferred_language == "en"
        assert u.display_name is None

    def test_valid_full(self) -> None:
        u = UserCreate(
            username="bob",
            primary_email="bob@example.com",
            display_name="Bob",
            password="securepassword123",
            preferred_language="ko",
        )
        assert u.display_name == "Bob"
        assert u.password == "securepassword123"
        assert u.preferred_language == "ko"

    def test_missing_username(self) -> None:
        with pytest.raises(ValidationError) as exc:
            UserCreate(primary_email="a@b.com")  # type: ignore[call-arg]
        assert "username" in str(exc.value)

    def test_missing_primary_email(self) -> None:
        with pytest.raises(ValidationError) as exc:
            UserCreate(username="alice")  # type: ignore[call-arg]
        assert "primary_email" in str(exc.value)

    def test_password_too_short(self) -> None:
        with pytest.raises(ValidationError) as exc:
            UserCreate(
                username="alice",
                primary_email="a@b.com",
                password="short",
            )
        errors = exc.value.errors()
        assert any("password" in str(e) for e in errors)

    def test_password_exactly_8_chars(self) -> None:
        u = UserCreate(
            username="alice",
            primary_email="a@b.com",
            password="12345678",
        )
        assert u.password == "12345678"

    def test_invalid_preferred_language(self) -> None:
        with pytest.raises(ValidationError) as exc:
            UserCreate(
                username="alice",
                primary_email="a@b.com",
                preferred_language="fr",
            )
        errors = exc.value.errors()
        assert any("preferred_language" in str(e) for e in errors)

    @pytest.mark.parametrize("lang", ["ko", "en"])
    def test_valid_languages(self, lang: str) -> None:
        u = UserCreate(
            username="alice",
            primary_email="a@b.com",
            preferred_language=lang,
        )
        assert u.preferred_language == lang


# ===================================================================
# UserUpdate
# ===================================================================


@pytest.mark.unit
class TestUserUpdate:
    def test_all_none_defaults(self) -> None:
        u = UserUpdate()
        assert u.display_name is None
        assert u.preferred_language is None
        assert u.status is None

    def test_valid_updates(self) -> None:
        u = UserUpdate(display_name="Alice", preferred_language="ko", status="suspended")
        assert u.display_name == "Alice"
        assert u.preferred_language == "ko"
        assert u.status == "suspended"

    def test_invalid_language(self) -> None:
        with pytest.raises(ValidationError):
            UserUpdate(preferred_language="de")

    def test_invalid_status(self) -> None:
        with pytest.raises(ValidationError):
            UserUpdate(status="banned")

    @pytest.mark.parametrize("status", ["active", "suspended", "deleted"])
    def test_valid_statuses(self, status: str) -> None:
        u = UserUpdate(status=status)
        assert u.status == status


# ===================================================================
# UserResponse
# ===================================================================


@pytest.mark.unit
class TestUserResponse:
    def test_from_attributes_config(self) -> None:
        assert UserResponse.model_config.get("from_attributes") is True

    def test_valid_response(self) -> None:
        data = {
            "id": _UUID,
            "username": "alice",
            "primary_email": "alice@example.com",
            "display_name": "Alice",
            "status": "active",
            "preferred_language": "en",
            "created_at": _NOW,
            "updated_at": _NOW,
        }
        r = UserResponse(**data)
        assert r.id == _UUID
        assert r.username == "alice"


# ===================================================================
# AliasCreate / AliasResponse
# ===================================================================


@pytest.mark.unit
class TestAliasSchemas:
    def test_alias_create_valid(self) -> None:
        a = AliasCreate(mailbox_id=_UUID, alias_address="alias@example.com")
        assert a.mailbox_id == _UUID

    def test_alias_create_address_too_short(self) -> None:
        with pytest.raises(ValidationError):
            AliasCreate(mailbox_id=_UUID, alias_address="ab")

    def test_alias_response_from_attributes(self) -> None:
        assert AliasResponse.model_config.get("from_attributes") is True


# ===================================================================
# AuthProviderInfo
# ===================================================================


@pytest.mark.unit
class TestAuthProviderInfo:
    def test_valid(self) -> None:
        info = AuthProviderInfo(provider_type="oidc", provider_name="google")
        assert info.provider_type == "oidc"
        assert info.provider_user_id is None

    def test_from_attributes(self) -> None:
        assert AuthProviderInfo.model_config.get("from_attributes") is True


# ===================================================================
# MailboxCreate
# ===================================================================


@pytest.mark.unit
class TestMailboxCreate:
    def test_valid_personal(self) -> None:
        m = MailboxCreate(address="info@example.com", domain_id=_UUID, type="personal")
        assert m.type == "personal"
        assert m.quota_bytes == 0
        assert m.owner_id is None

    def test_valid_shared(self) -> None:
        m = MailboxCreate(address="support@example.com", domain_id=_UUID, type="shared")
        assert m.type == "shared"

    def test_valid_system(self) -> None:
        m = MailboxCreate(address="postmaster@example.com", domain_id=_UUID, type="system")
        assert m.type == "system"

    def test_invalid_type(self) -> None:
        with pytest.raises(ValidationError) as exc:
            MailboxCreate(address="x@y.com", domain_id=_UUID, type="group")
        assert "type" in str(exc.value)

    def test_negative_quota(self) -> None:
        with pytest.raises(ValidationError) as exc:
            MailboxCreate(address="x@y.com", domain_id=_UUID, type="personal", quota_bytes=-1)
        errors = exc.value.errors()
        assert any("quota_bytes" in str(e) for e in errors)

    def test_zero_quota_allowed(self) -> None:
        m = MailboxCreate(address="x@y.com", domain_id=_UUID, type="personal", quota_bytes=0)
        assert m.quota_bytes == 0

    def test_large_quota(self) -> None:
        m = MailboxCreate(
            address="x@y.com",
            domain_id=_UUID,
            type="personal",
            quota_bytes=10_737_418_240,  # 10 GB
        )
        assert m.quota_bytes == 10_737_418_240


# ===================================================================
# MailboxResponse
# ===================================================================


@pytest.mark.unit
class TestMailboxResponse:
    def test_from_attributes(self) -> None:
        assert MailboxResponse.model_config.get("from_attributes") is True

    def test_valid(self) -> None:
        r = MailboxResponse(
            id=_UUID,
            address="info@example.com",
            domain_id=_UUID2,
            owner_id=None,
            type="shared",
            quota_bytes=0,
            used_bytes=1024,
            is_active=True,
            created_at=_NOW,
            updated_at=_NOW,
        )
        assert r.owner_id is None
        assert r.used_bytes == 1024


# ===================================================================
# MailboxUpdate
# ===================================================================


@pytest.mark.unit
class TestMailboxUpdate:
    def test_defaults(self) -> None:
        m = MailboxUpdate()
        assert m.quota_bytes is None
        assert m.is_active is None

    def test_negative_quota_rejected(self) -> None:
        with pytest.raises(ValidationError):
            MailboxUpdate(quota_bytes=-5)


# ===================================================================
# PolicyStatement
# ===================================================================


@pytest.mark.unit
class TestPolicyStatement:
    def test_valid_allow(self) -> None:
        ps = PolicyStatement(effect="allow", actions=["users:read"], resources=["*"])
        assert ps.effect == "allow"
        assert ps.sid is None

    def test_valid_deny_with_sid(self) -> None:
        ps = PolicyStatement(
            sid="deny-delete",
            effect="deny",
            actions=["users:delete"],
            resources=["user:*"],
        )
        assert ps.sid == "deny-delete"
        assert ps.effect == "deny"

    def test_invalid_effect(self) -> None:
        with pytest.raises(ValidationError):
            PolicyStatement(effect="maybe", actions=["x"], resources=["y"])

    def test_empty_actions(self) -> None:
        with pytest.raises(ValidationError):
            PolicyStatement(effect="allow", actions=[], resources=["*"])

    def test_empty_resources(self) -> None:
        with pytest.raises(ValidationError):
            PolicyStatement(effect="allow", actions=["x"], resources=[])

    def test_multiple_actions_and_resources(self) -> None:
        ps = PolicyStatement(
            effect="allow",
            actions=["users:read", "users:list", "domains:read"],
            resources=["domain:example.com", "user:*"],
        )
        assert len(ps.actions) == 3
        assert len(ps.resources) == 2


# ===================================================================
# PolicyDocument
# ===================================================================


@pytest.mark.unit
class TestPolicyDocument:
    def test_valid_single_statement(self) -> None:
        pd = PolicyDocument(
            statements=[PolicyStatement(effect="allow", actions=["*"], resources=["*"])]
        )
        assert pd.version == "2024-01-01"
        assert len(pd.statements) == 1

    def test_custom_version(self) -> None:
        pd = PolicyDocument(
            version="2025-01-01",
            statements=[PolicyStatement(effect="deny", actions=["x"], resources=["y"])],
        )
        assert pd.version == "2025-01-01"

    def test_empty_statements_rejected(self) -> None:
        with pytest.raises(ValidationError):
            PolicyDocument(statements=[])

    def test_multiple_statements(self) -> None:
        pd = PolicyDocument(
            statements=[
                PolicyStatement(effect="allow", actions=["users:read"], resources=["*"]),
                PolicyStatement(effect="deny", actions=["users:delete"], resources=["user:admin"]),
            ]
        )
        assert len(pd.statements) == 2

    def test_nested_validation_propagates(self) -> None:
        """Invalid inner statement should fail outer document."""
        with pytest.raises(ValidationError):
            PolicyDocument(
                statements=[
                    PolicyStatement(effect="invalid", actions=["x"], resources=["y"]),
                ]
            )


# ===================================================================
# RoleCreate / RoleResponse / RoleUpdate
# ===================================================================


@pytest.mark.unit
class TestRoleSchemas:
    def test_role_create_valid(self) -> None:
        r = RoleCreate(name="viewer")
        assert r.name == "viewer"
        assert r.description is None

    def test_role_create_empty_name(self) -> None:
        with pytest.raises(ValidationError):
            RoleCreate(name="")

    def test_role_response_from_attributes(self) -> None:
        assert RoleResponse.model_config.get("from_attributes") is True

    def test_role_update_defaults(self) -> None:
        r = RoleUpdate()
        assert r.description is None
        assert r.is_active is None


# ===================================================================
# PolicyCreate / PolicyResponse / PolicyUpdate
# ===================================================================


@pytest.mark.unit
class TestPolicySchemas:
    def test_policy_create(self) -> None:
        doc = PolicyDocument(
            statements=[PolicyStatement(effect="allow", actions=["*"], resources=["*"])]
        )
        pc = PolicyCreate(name="admin-full", document=doc)
        assert pc.name == "admin-full"
        assert pc.description is None

    def test_policy_response_from_attributes(self) -> None:
        assert PolicyResponse.model_config.get("from_attributes") is True

    def test_policy_update_with_new_document(self) -> None:
        doc = PolicyDocument(
            statements=[PolicyStatement(effect="deny", actions=["x"], resources=["y"])]
        )
        pu = PolicyUpdate(document=doc)
        assert pu.document is not None

    def test_policy_update_without_document(self) -> None:
        pu = PolicyUpdate(description="updated desc")
        assert pu.document is None


# ===================================================================
# UserRoleAssign / UserRoleResponse
# ===================================================================


@pytest.mark.unit
class TestUserRoleSchemas:
    def test_assign_minimal(self) -> None:
        a = UserRoleAssign(role_id=_UUID)
        assert a.scope is None

    def test_assign_with_scope(self) -> None:
        a = UserRoleAssign(role_id=_UUID, scope={"domains": ["example.com"]})
        assert a.scope == {"domains": ["example.com"]}

    def test_response_from_attributes(self) -> None:
        assert UserRoleResponse.model_config.get("from_attributes") is True


# ===================================================================
# RbacSimulate
# ===================================================================


@pytest.mark.unit
class TestRbacSimulate:
    def test_request(self) -> None:
        req = RbacSimulateRequest(user_id=_UUID, action="users:read", resource="user:*")
        assert req.action == "users:read"

    def test_response_defaults(self) -> None:
        resp = RbacSimulateResponse(allowed=False, reason="implicit deny")
        assert resp.matched_statement is None
        assert resp.matched_policy is None
        assert resp.matched_role is None


# ===================================================================
# ApiKeyCreate
# ===================================================================


@pytest.mark.unit
class TestApiKeyCreate:
    def test_defaults(self) -> None:
        ak = ApiKeyCreate(name="Thunderbird")
        assert ak.allowed_protocols == ["smtp", "imap"]
        assert ak.expires_at is None

    def test_custom_protocols(self) -> None:
        ak = ApiKeyCreate(name="SMTP only", allowed_protocols=["smtp"])
        assert ak.allowed_protocols == ["smtp"]

    def test_empty_name(self) -> None:
        with pytest.raises(ValidationError):
            ApiKeyCreate(name="")


# ===================================================================
# ApiKeyResponse / ApiKeyCreateResponse
# ===================================================================


@pytest.mark.unit
class TestApiKeyResponseSchemas:
    def test_response_from_attributes(self) -> None:
        assert ApiKeyResponse.model_config.get("from_attributes") is True

    def test_create_response_includes_key(self) -> None:
        data = {
            "id": _UUID,
            "name": "Test",
            "key_prefix": "ms_abcd",
            "allowed_protocols": ["smtp", "imap"],
            "expires_at": None,
            "last_used_at": None,
            "is_active": True,
            "created_at": _NOW,
            "key": "ms_abcdef1234567890abcdef1234567890",
        }
        resp = ApiKeyCreateResponse(**data)
        assert resp.key.startswith("ms_")

    def test_create_response_inherits_api_key_response(self) -> None:
        assert issubclass(ApiKeyCreateResponse, ApiKeyResponse)


# ===================================================================
# MessageEnvelope
# ===================================================================


@pytest.mark.unit
class TestMessageEnvelope:
    def test_defaults(self) -> None:
        env = MessageEnvelope(
            sender="from@example.com",
            recipients=[{"address": "to@example.com", "mailbox_id": str(_UUID), "folder": "INBOX"}],
        )
        assert env.sender_ip == ""
        assert env.helo_domain == ""
        assert env.authenticated_user is None

    def test_full(self) -> None:
        env = MessageEnvelope(
            sender="from@example.com",
            recipients=[{"address": "to@example.com"}],
            sender_ip="192.168.1.1",
            helo_domain="mail.example.com",
            authenticated_user="user1",
        )
        assert env.sender_ip == "192.168.1.1"
        assert env.authenticated_user == "user1"


# ===================================================================
# DeliveryResult
# ===================================================================


@pytest.mark.unit
class TestDeliveryResult:
    def test_defaults(self) -> None:
        dr = DeliveryResult(mailbox_id=str(_UUID))
        assert dr.folder == "INBOX"
        assert dr.success is True
        assert dr.error is None

    def test_failure(self) -> None:
        dr = DeliveryResult(
            mailbox_id=str(_UUID),
            folder="Junk",
            success=False,
            error="Quota exceeded",
        )
        assert dr.success is False
        assert dr.error == "Quota exceeded"


# ===================================================================
# FilterResult
# ===================================================================


@pytest.mark.unit
class TestFilterResult:
    def test_defaults(self) -> None:
        fr = FilterResult(filter_name="spf")
        assert fr.score == 0.0
        assert fr.action == "accept"
        assert fr.details is None

    def test_spam_result(self) -> None:
        fr = FilterResult(
            filter_name="rbl",
            score=5.0,
            action="reject",
            details={"rbl_list": "zen.spamhaus.org"},
        )
        assert fr.score == 5.0
        assert fr.action == "reject"


# ===================================================================
# DomainCreate / DomainResponse / DnsVerificationResult
# ===================================================================


@pytest.mark.unit
class TestDomainSchemas:
    def test_domain_create_valid(self) -> None:
        d = DomainCreate(name="example.com")
        assert d.name == "example.com"

    def test_domain_create_empty_name(self) -> None:
        with pytest.raises(ValidationError):
            DomainCreate(name="")

    def test_domain_response_from_attributes(self) -> None:
        assert DomainResponse.model_config.get("from_attributes") is True

    def test_domain_response_valid(self) -> None:
        r = DomainResponse(
            id=_UUID,
            name="example.com",
            is_active=True,
            catch_all_mailbox_id=None,
            mx_verified=True,
            spf_verified=False,
            dkim_verified=False,
            dmarc_verified=False,
            ptr_verified=False,
            mta_sts_verified=False,
            tls_rpt_verified=False,
            created_at=_NOW,
            updated_at=_NOW,
        )
        assert r.mx_verified is True
        assert r.spf_verified is False

    def test_dns_verification_result(self) -> None:
        dvr = DnsVerificationResult(
            domain="example.com",
            mx_verified=True,
            spf_verified=True,
            dkim_verified=False,
            dmarc_verified=False,
            ptr_verified=False,
            mta_sts_verified=False,
            tls_rpt_verified=False,
        )
        assert dvr.domain == "example.com"


# ===================================================================
# ServerConfig schemas
# ===================================================================


@pytest.mark.unit
class TestServerConfigSchemas:
    def test_config_create(self) -> None:
        c = ServerConfigCreate(namespace="server", key="mode", value="both")
        assert c.namespace == "server"
        assert c.value == "both"

    def test_config_update(self) -> None:
        c = ServerConfigUpdate(value={"relay_host": "smtp.ses.amazonaws.com"})
        assert isinstance(c.value, dict)

    def test_config_response_from_attributes(self) -> None:
        assert ServerConfigResponse.model_config.get("from_attributes") is True

    def test_config_namespace_response(self) -> None:
        entry = ServerConfigResponse(
            id=_UUID,
            namespace="server",
            key="mode",
            value="both",
            updated_at=_NOW,
            updated_by=None,
        )
        ns = ConfigNamespaceResponse(namespace="server", settings=[entry])
        assert len(ns.settings) == 1
        assert ns.settings[0].key == "mode"
