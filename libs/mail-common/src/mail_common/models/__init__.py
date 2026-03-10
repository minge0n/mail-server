"""SQLAlchemy model definitions for the mail-server platform."""

from mail_common.models.apikey import ApiKey
from mail_common.models.base import Base, TimestampMixin
from mail_common.models.config import ConfigHistory, ServerConfig
from mail_common.models.domain import Domain
from mail_common.models.mailbox import Mailbox
from mail_common.models.message import ImapFolder, ImapFolderMessage, Message
from mail_common.models.oidc_provider import OidcProvider
from mail_common.models.queue import OutboundMessage
from mail_common.models.rbac import Policy, Role, RolePolicy, UserRole
from mail_common.models.saml_provider import SamlProvider
from mail_common.models.user import AuthProviderLink, User

__all__ = [
    "ApiKey",
    "AuthProviderLink",
    "Base",
    "ConfigHistory",
    "Domain",
    "ImapFolder",
    "ImapFolderMessage",
    "Mailbox",
    "Message",
    "OidcProvider",
    "OutboundMessage",
    "Policy",
    "Role",
    "RolePolicy",
    "SamlProvider",
    "ServerConfig",
    "TimestampMixin",
    "User",
    "UserRole",
]
