"""SQLAlchemy model definitions for the mail-server platform."""

from mail_common.models.apikey import ApiKey
from mail_common.models.base import Base, TimestampMixin
from mail_common.models.certificate import AcmeChallengeRecord, Certificate
from mail_common.models.config import ConfigHistory, ServerConfig
from mail_common.models.domain import Domain
from mail_common.models.domain_dns_override import DomainDnsOverride
from mail_common.models.dkim_key import DkimKey
from mail_common.models.mailbox import Mailbox
from mail_common.models.mailing_list import MailingList, Subscriber
from mail_common.models.message import ImapFolder, ImapFolderMessage, Message
from mail_common.models.oidc_provider import OidcProvider
from mail_common.models.queue import OutboundMessage
from mail_common.models.rbac import Policy, Role, RolePolicy, UserRole
from mail_common.models.saml_provider import SamlProvider
from mail_common.models.sending_event import SendingEvent
from mail_common.models.suppression import Suppression
from mail_common.models.template import EmailTemplate
from mail_common.models.tls_report import TlsReportEntry
from mail_common.models.tracking import TrackingEvent
from mail_common.models.unsubscription import Unsubscription
from mail_common.models.user import AuthProviderLink, EmailAlias, User
from mail_common.models.webhook import Webhook, WebhookDelivery

__all__ = [
    "ApiKey",
    "AcmeChallengeRecord",
    "AuthProviderLink",
    "Base",
    "Certificate",
    "ConfigHistory",
    "DkimKey",
    "Domain",
    "DomainDnsOverride",
    "EmailAlias",
    "EmailTemplate",
    "ImapFolder",
    "ImapFolderMessage",
    "Mailbox",
    "MailingList",
    "Message",
    "OidcProvider",
    "OutboundMessage",
    "Policy",
    "Role",
    "RolePolicy",
    "SamlProvider",
    "SendingEvent",
    "Subscriber",
    "Suppression",
    "TimestampMixin",
    "TlsReportEntry",
    "TrackingEvent",
    "Unsubscription",
    "User",
    "UserRole",
    "Webhook",
    "WebhookDelivery",
]
