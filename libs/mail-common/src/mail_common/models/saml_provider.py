"""SamlProvider model -- stores SAML identity provider configurations.

Sensitive fields (signing key material) are encrypted at rest using Fernet
symmetric encryption, reusing the same pattern as OidcProvider.

Supports:
- SP/IdP-initiated SSO and SLO (Phase 10C-01)
- Encrypted assertions via wantNameIdEncrypted / wantAssertionsEncrypted (10C-02)
- Multiple IdP signing certificates for cert rotation (10C-03)
- Group-to-role mapping with optional sync on login (10C-04)
"""

import uuid

from sqlalchemy import Boolean, Integer, LargeBinary, String, Text
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column

from mail_common.models.base import Base, TimestampMixin, generate_uuid
from mail_common.models.oidc_provider import decrypt_secret, encrypt_secret


class SamlProvider(Base, TimestampMixin):
    """A SAML 2.0 identity provider (IdP) configuration.

    Stores all settings needed to generate SP metadata, initiate AuthnRequests,
    and process ACS responses.  The IdP x509 certificate is stored in clear text
    (public), while any SP signing key is Fernet-encrypted at rest.
    """

    __tablename__ = "saml_providers"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    # Human-readable name shown in the UI (e.g. "Okta Production").
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    # URL-safe slug used in route paths (/auth/saml/{slug}/...).
    slug: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)

    # --- IdP metadata ---
    # The IdP entity ID (issuer).
    idp_entity_id: Mapped[str] = mapped_column(Text, nullable=False)
    # IdP Single Sign-On service URL (HTTP-Redirect or HTTP-POST binding).
    idp_sso_url: Mapped[str] = mapped_column(Text, nullable=False)
    # IdP Single Logout service URL (optional).
    idp_slo_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    # IdP x509 certificate in PEM format (public -- used to verify signatures).
    idp_x509_cert: Mapped[str] = mapped_column(Text, nullable=False)

    # 10C-03: Multiple IdP signing certificates for cert rotation.
    # JSON list of additional X.509 certificate strings (PEM body, no headers).
    # These are used alongside idp_x509_cert when building python3-saml settings.
    idp_x509_cert_multi: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # --- SP metadata ---
    # SP entity ID.  Defaults to ``{auth_service_url}/auth/saml/{slug}/metadata``.
    sp_entity_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    # SP Assertion Consumer Service URL override (normally auto-generated).
    sp_acs_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    # SP Single Logout Service URL override (normally auto-generated).
    sp_slo_url: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Optional SP signing certificate (PEM, public part).
    sp_x509_cert: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Optional SP signing private key (Fernet-encrypted at rest).
    sp_private_key_encrypted: Mapped[bytes | None] = mapped_column(
        LargeBinary, nullable=True
    )

    # --- Attribute mapping ---
    # SAML attribute names mapping (JSON-encoded dict or simple field names).
    attr_email: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        default="urn:oid:0.9.2342.19200300.100.1.3",
    )
    attr_name: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        default="urn:oid:2.5.4.42",
    )
    attr_uid: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        default="urn:oid:0.9.2342.19200300.100.1.1",
    )
    # 10C-04: Attribute name for group membership (e.g. "groups", "memberOf").
    attr_groups: Mapped[str | None] = mapped_column(
        String(500), nullable=True, default="groups"
    )

    # --- 10C-04: Group-to-role mapping ---
    # JSON dict mapping IdP group names to local role names.
    # Example: {"IdP-Admins": "super_admin", "IdP-Users": "mailbox_user"}
    group_role_mapping: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # When True, user roles are synced from IdP groups on every login.
    # Mapped roles replace existing SAML-sourced roles; manually assigned roles
    # are preserved.
    sync_roles_on_login: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )

    # --- Flags ---
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Whether responses must be signed (recommended: True).
    want_assertions_signed: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    # Whether AuthnRequests should be signed by the SP.
    authn_requests_signed: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )

    # 10C-02: Encrypted assertion support.
    # When True, the SP metadata advertises encryption capability and
    # python3-saml will attempt to decrypt assertions using the SP private key.
    want_assertions_encrypted: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    want_name_id_encrypted: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def set_sp_private_key(self, plaintext: str) -> None:
        """Encrypt and store the SP signing private key."""
        self.sp_private_key_encrypted = encrypt_secret(plaintext)

    def get_sp_private_key(self) -> str | None:
        """Decrypt and return the SP signing private key, or None."""
        if self.sp_private_key_encrypted is None:
            return None
        return decrypt_secret(self.sp_private_key_encrypted)

    def __repr__(self) -> str:
        return f"<SamlProvider(slug={self.slug!r}, is_active={self.is_active})>"
