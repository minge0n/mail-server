"""SAML 2.0 Service Provider implementation.

Wraps python3-saml to provide:
- SP metadata generation
- AuthnRequest initiation (login redirect)
- ACS (Assertion Consumer Service) response processing
- SP-initiated SLO and IdP-initiated SLO (10C-01)
- Encrypted assertion support via SP private key (10C-02)
- Multi-certificate IdP support for cert rotation (10C-03)
- Group-to-role mapping on login (10C-04)
- Debug assertion parsing for admin tooling (10C-05)
- User provisioning / linking via ``provision_or_link``

Security:
- Signature verification on SAML responses is enforced by default.
- ``want_assertions_signed`` controls whether unsigned assertions are rejected.
- ``want_assertions_encrypted`` / ``want_name_id_encrypted`` enable decryption (10C-02).
- NameID and attribute extraction follow the configured attribute mapping.

See .plans/auth-system.md for SAML specification.
"""

from __future__ import annotations

import base64
import json
import logging
import secrets
from typing import Any
from urllib.parse import urlparse
from xml.etree import ElementTree

import redis.asyncio as aioredis
from onelogin.saml2.auth import OneLogin_Saml2_Auth
from onelogin.saml2.settings import OneLogin_Saml2_Settings
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mail_common.models.domain import Domain
from mail_common.models.mailbox import Mailbox, MailboxType
from mail_common.models.message import ImapFolder
from mail_common.models.rbac import Role, UserRole
from mail_common.models.saml_provider import SamlProvider as SamlProviderModel
from mail_common.models.user import AuthProviderLink, ProviderType, User, UserStatus

logger = logging.getLogger(__name__)

# SAML session TTL in Redis (8 hours -- matches typical IdP session length).
SAML_SESSION_TTL = 8 * 3600

# Default IMAP folders created for new users.
DEFAULT_IMAP_FOLDERS = ("INBOX", "Drafts", "Sent", "Trash", "Junk")


class SAMLProvider:
    """SAML 2.0 SP built on top of python3-saml (OneLogin).

    Each instance corresponds to a single ``SamlProvider`` DB row.

    Args:
        model: The ORM ``SamlProvider`` row with IdP/SP settings.
        auth_service_url: The external base URL of the auth service
            (e.g. ``https://auth.example.com``).  Used to derive SP
            entity ID, ACS URL, and metadata URL when not overridden.
        redis: Async Redis connection for SAML session/state tracking (10C-01).
    """

    def __init__(
        self,
        model: SamlProviderModel,
        auth_service_url: str,
        redis: aioredis.Redis | None = None,
    ) -> None:
        self.model = model
        self.slug = model.slug
        self._auth_service_url = auth_service_url.rstrip("/")
        self._redis = redis

    # ------------------------------------------------------------------
    # python3-saml settings dict
    # ------------------------------------------------------------------

    def _build_settings(self) -> dict[str, Any]:
        """Build the settings dict consumed by ``OneLogin_Saml2_Auth``.

        Derives SP URLs from ``auth_service_url`` when not explicitly
        configured on the model.

        Handles:
        - Multi-cert support (10C-03): builds ``x509certMulti`` in IdP settings
        - Encrypted assertions (10C-02): sets ``wantNameIdEncrypted``,
          ``wantAssertionsEncrypted``, and provides SP private key for decryption
        - SP signing key/cert for AuthnRequest signing and SLO
        """
        m = self.model
        base = self._auth_service_url

        sp_entity_id = m.sp_entity_id or f"{base}/auth/saml/{m.slug}/metadata"
        sp_acs_url = m.sp_acs_url or f"{base}/auth/saml/{m.slug}/acs"
        sp_slo_url = m.sp_slo_url or f"{base}/auth/saml/{m.slug}/slo/callback"

        # Strip PEM headers from certificates for python3-saml
        idp_cert = _strip_pem_headers(m.idp_x509_cert)

        sp_section: dict[str, Any] = {
            "entityId": sp_entity_id,
            "assertionConsumerService": {
                "url": sp_acs_url,
                "binding": "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST",
            },
            "singleLogoutService": {
                "url": sp_slo_url,
                "binding": "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST",
            },
            "NameIDFormat": "urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress",
        }

        # SP signing cert + key (optional -- required for encrypted assertions)
        if m.sp_x509_cert:
            sp_section["x509cert"] = _strip_pem_headers(m.sp_x509_cert)
        sp_private_key = m.get_sp_private_key()
        if sp_private_key:
            sp_section["privateKey"] = _strip_pem_headers(sp_private_key)

        # 10C-02: Warn if encrypted assertions enabled without SP private key
        if (m.want_assertions_encrypted or m.want_name_id_encrypted) and not sp_private_key:
            logger.warning(
                "SAML provider %s has encrypted assertions enabled "
                "but no SP private key configured -- decryption will fail",
                m.slug,
            )

        idp_section: dict[str, Any] = {
            "entityId": m.idp_entity_id,
            "singleSignOnService": {
                "url": m.idp_sso_url,
                "binding": "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect",
            },
            "x509cert": idp_cert,
        }

        if m.idp_slo_url:
            idp_section["singleLogoutService"] = {
                "url": m.idp_slo_url,
                "binding": "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect",
            }

        # 10C-03: Multi-cert support for IdP certificate rotation.
        # python3-saml uses ``x509certMulti`` with ``signing`` and ``encryption``
        # lists.  The primary cert from ``idp_x509_cert`` is always included
        # as the first signing cert.
        if m.idp_x509_cert_multi:
            multi_data = m.idp_x509_cert_multi
            signing_certs: list[str] = []
            encryption_certs: list[str] = []

            if isinstance(multi_data, dict):
                signing_certs = [
                    _strip_pem_headers(c) for c in multi_data.get("signing", [])
                ]
                encryption_certs = [
                    _strip_pem_headers(c) for c in multi_data.get("encryption", [])
                ]
            elif isinstance(multi_data, list):
                # Simple list: treat all as signing certs
                signing_certs = [_strip_pem_headers(c) for c in multi_data]

            if signing_certs or encryption_certs:
                # Primary cert always first in signing list
                all_signing = [idp_cert] + [
                    c for c in signing_certs if c != idp_cert
                ]
                idp_section["x509certMulti"] = {
                    "signing": all_signing,
                    "encryption": encryption_certs,
                }

        security: dict[str, Any] = {
            "authnRequestsSigned": m.authn_requests_signed,
            "wantAssertionsSigned": m.want_assertions_signed,
            # 10C-02: Encrypted assertion settings
            "wantAssertionsEncrypted": m.want_assertions_encrypted,
            "wantNameIdEncrypted": m.want_name_id_encrypted,
            "wantNameId": True,
            "signMetadata": False,
        }

        settings: dict[str, Any] = {
            "strict": True,
            "debug": False,
            "sp": sp_section,
            "idp": idp_section,
            "security": security,
        }

        return settings

    # ------------------------------------------------------------------
    # Public API -- SSO
    # ------------------------------------------------------------------

    def get_metadata(self) -> str:
        """Generate SP metadata XML.

        Returns:
            XML string suitable for serving at the metadata endpoint.

        Raises:
            ValueError: If the generated metadata is invalid.
        """
        settings = self._build_settings()
        saml_cfg = OneLogin_Saml2_Settings(settings=settings, sp_validation_only=True)
        metadata = saml_cfg.get_sp_metadata()
        errors = saml_cfg.validate_metadata(metadata)
        if errors:
            raise ValueError(f"SP metadata validation errors: {errors}")
        return metadata

    def prepare_request_from_url(
        self,
        url: str,
        post_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Build the ``request`` dict that python3-saml expects.

        Args:
            url: The full request URL (for GET) or the ACS URL (for POST).
            post_data: Form-encoded POST data (for ACS callback).

        Returns:
            Dict with ``https``, ``http_host``, ``server_port``,
            ``script_name``, ``get_data``, ``post_data``.
        """
        parsed = urlparse(url)
        is_https = parsed.scheme == "https"
        port = parsed.port or (443 if is_https else 80)

        return {
            "https": "on" if is_https else "off",
            "http_host": parsed.hostname or "",
            "server_port": str(port),
            "script_name": parsed.path,
            "get_data": {},
            "post_data": post_data or {},
        }

    def get_login_url(self, return_to: str | None = None) -> tuple[str, str]:
        """Build the SAML AuthnRequest redirect URL.

        Args:
            return_to: Optional URL to redirect to after ACS completes.

        Returns:
            Tuple of (redirect_url, request_id).
        """
        settings = self._build_settings()

        # Use the ACS URL as the base for building the request context
        acs_url = settings["sp"]["assertionConsumerService"]["url"]
        req = self.prepare_request_from_url(acs_url)

        auth = OneLogin_Saml2_Auth(req, old_settings=settings)
        redirect_url = auth.login(return_to=return_to or "")
        request_id = auth.get_last_request_id()

        return redirect_url, request_id

    async def process_acs_response(
        self,
        post_data: dict[str, Any],
        request_url: str,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Process the ACS POST response from the IdP.

        Validates the SAML response, decrypts if needed (10C-02),
        extracts user attributes, and returns a normalized user-info dict.

        Args:
            post_data: The form POST data containing ``SAMLResponse``.
            request_url: The full URL of the ACS endpoint being POSTed to.
            request_id: Optional AuthnRequest ID for InResponseTo validation.

        Returns:
            Dict with ``email``, ``name``, ``uid``, ``name_id``,
            ``session_index``, ``groups``, ``attributes``.

        Raises:
            ValueError: If the SAML response is invalid or signature
                verification fails.
        """
        settings = self._build_settings()
        req = self.prepare_request_from_url(request_url, post_data=post_data)

        auth = OneLogin_Saml2_Auth(req, old_settings=settings)
        auth.process_response(request_id=request_id)

        errors = auth.get_errors()
        if errors:
            reason = auth.get_last_error_reason() or ", ".join(errors)
            logger.warning(
                "SAML ACS validation failed for %s: %s",
                self.slug,
                reason,
            )
            raise ValueError(f"SAML response validation failed: {reason}")

        if not auth.is_authenticated():
            raise ValueError("SAML response indicates authentication failure")

        # Extract attributes
        attributes = auth.get_attributes()
        name_id = auth.get_nameid()
        session_index = auth.get_session_index()

        m = self.model
        email = _first_attr(attributes, m.attr_email) or name_id
        display_name = _first_attr(attributes, m.attr_name) or ""
        uid = _first_attr(attributes, m.attr_uid) or name_id

        # 10C-04: Extract groups from attributes
        groups: list[str] = []
        if m.attr_groups:
            groups = attributes.get(m.attr_groups, [])

        return {
            "email": email,
            "name": display_name,
            "uid": uid,
            "name_id": name_id,
            "session_index": session_index,
            "groups": groups,
            "attributes": attributes,
        }

    # ------------------------------------------------------------------
    # SLO (10C-01)
    # ------------------------------------------------------------------

    def get_slo_url(
        self,
        name_id: str,
        session_index: str | None = None,
        return_to: str | None = None,
    ) -> str:
        """Generate an SP-initiated SLO redirect URL.

        Args:
            name_id: The NameID from the original SAML assertion.
            session_index: The SessionIndex from the original assertion.
            return_to: Optional URL to redirect after SLO completes.

        Returns:
            The URL to redirect the user's browser to for IdP logout.

        Raises:
            ValueError: If the IdP does not support SLO.
        """
        if not self.model.idp_slo_url:
            raise ValueError(
                f"SAML provider '{self.slug}' does not have an SLO URL configured"
            )

        settings = self._build_settings()
        slo_url = settings["sp"]["singleLogoutService"]["url"]
        req = self.prepare_request_from_url(slo_url)

        auth = OneLogin_Saml2_Auth(req, old_settings=settings)
        return auth.logout(
            name_id=name_id,
            session_index=session_index,
            return_to=return_to or "",
        )

    def process_slo_response(
        self,
        get_data: dict[str, str] | None = None,
        post_data: dict[str, str] | None = None,
        request_url: str = "",
    ) -> None:
        """Process an SLO callback (LogoutResponse or LogoutRequest from IdP).

        Validates the SLO message from the IdP. Session cleanup is handled
        by the caller via ``delete_saml_session``.

        Args:
            get_data: Query parameters (for HTTP-Redirect binding).
            post_data: Form POST data (for HTTP-POST binding).
            request_url: The full URL of the SLO callback endpoint.

        Raises:
            ValueError: If the SLO response/request is invalid.
        """
        settings = self._build_settings()
        slo_url = settings["sp"]["singleLogoutService"]["url"]

        parsed = urlparse(request_url or slo_url)
        is_https = parsed.scheme == "https"
        port = parsed.port or (443 if is_https else 80)

        req = {
            "https": "on" if is_https else "off",
            "http_host": parsed.hostname or "",
            "server_port": str(port),
            "script_name": parsed.path,
            "get_data": get_data or {},
            "post_data": post_data or {},
        }

        auth = OneLogin_Saml2_Auth(req, old_settings=settings)

        # process_slo handles both LogoutResponse and LogoutRequest
        def _noop_delete_session() -> None:
            pass

        auth.process_slo(
            keep_local_session=False,
            delete_session_cb=_noop_delete_session,
        )

        errors = auth.get_errors()
        if errors:
            reason = auth.get_last_error_reason() or "; ".join(errors)
            raise ValueError(f"SAML SLO processing failed: {reason}")

    # ------------------------------------------------------------------
    # SAML session tracking in Redis (10C-01)
    # ------------------------------------------------------------------

    async def store_saml_session(
        self,
        user_id: str,
        name_id: str,
        session_index: str | None,
    ) -> str:
        """Store a SAML session in Redis for later SLO.

        Args:
            user_id: The local user UUID string.
            name_id: The SAML NameID.
            session_index: The SAML SessionIndex.

        Returns:
            The Redis key for the SAML session.
        """
        if self._redis is None:
            logger.warning("Redis not available -- SAML session not stored")
            return ""

        session_key = f"saml:session:{self.slug}:{user_id}"
        session_data = {
            "name_id": name_id,
            "session_index": session_index or "",
            "provider_slug": self.slug,
        }
        await self._redis.set(
            session_key,
            json.dumps(session_data),
            ex=SAML_SESSION_TTL,
        )

        # Reverse mapping: NameID -> user_id (for IdP-initiated SLO)
        reverse_key = f"saml:nameid:{self.slug}:{name_id}"
        await self._redis.set(reverse_key, user_id, ex=SAML_SESSION_TTL)

        logger.debug(
            "Stored SAML session: user=%s, provider=%s, name_id=%s",
            user_id,
            self.slug,
            name_id,
        )
        return session_key

    async def get_saml_session(self, user_id: str) -> dict[str, str] | None:
        """Retrieve a stored SAML session for a user.

        Returns:
            Dict with ``name_id``, ``session_index``, ``provider_slug``
            or None if no session found.
        """
        if self._redis is None:
            return None

        session_key = f"saml:session:{self.slug}:{user_id}"
        raw = await self._redis.get(session_key)
        if raw is None:
            return None
        return json.loads(raw)

    async def delete_saml_session(self, user_id: str) -> None:
        """Remove a SAML session from Redis."""
        if self._redis is None:
            return

        session_key = f"saml:session:{self.slug}:{user_id}"
        raw = await self._redis.get(session_key)
        if raw:
            data = json.loads(raw)
            name_id = data.get("name_id", "")
            if name_id:
                reverse_key = f"saml:nameid:{self.slug}:{name_id}"
                await self._redis.delete(reverse_key)
        await self._redis.delete(session_key)

    async def get_user_id_by_name_id(self, name_id: str) -> str | None:
        """Look up user_id by SAML NameID (for IdP-initiated SLO).

        Returns:
            The user_id string or None if not found.
        """
        if self._redis is None:
            return None

        reverse_key = f"saml:nameid:{self.slug}:{name_id}"
        result = await self._redis.get(reverse_key)
        if isinstance(result, bytes):
            return result.decode("utf-8")
        return result

    # ------------------------------------------------------------------
    # 10C-04: Group-to-role mapping
    # ------------------------------------------------------------------

    async def sync_user_roles(
        self,
        user: User,
        groups: list[str],
        session: AsyncSession,
    ) -> list[str]:
        """Sync user roles based on IdP group membership.

        Maps IdP groups to local roles using ``group_role_mapping``.
        Only modifies roles that are in the mapping; manually assigned
        roles (not in the mapping values) are preserved.

        Args:
            user: The User model instance.
            groups: List of group names from the SAML assertion.
            session: Active DB session.

        Returns:
            List of role names assigned via SAML group mapping after sync.
        """
        m = self.model

        if not m.sync_roles_on_login or not m.group_role_mapping:
            return []

        mapping: dict[str, str] = m.group_role_mapping
        # All role names that this mapping could manage
        mappable_role_names = set(mapping.values())

        # Determine desired roles from current group membership
        desired_role_names: set[str] = set()
        for group in groups:
            role_name = mapping.get(group)
            if role_name:
                desired_role_names.add(role_name)

        if not mappable_role_names:
            return []

        # Load all mappable Role objects from DB
        role_stmt = select(Role).where(
            Role.name.in_(mappable_role_names),
            Role.is_active.is_(True),
        )
        role_result = await session.execute(role_stmt)
        role_map: dict[str, Role] = {r.name: r for r in role_result.scalars().all()}

        # Load user's current UserRole entries with their Role objects
        current_roles_stmt = (
            select(UserRole, Role)
            .join(Role, UserRole.role_id == Role.id)
            .where(UserRole.user_id == user.id)
        )
        current_result = await session.execute(current_roles_stmt)
        current_pairs = list(current_result.all())

        # Build map of role_name -> UserRole for mappable roles only
        current_mappable: dict[str, UserRole] = {}
        for ur, role in current_pairs:
            if role.name in mappable_role_names:
                current_mappable[role.name] = ur

        # Remove roles that are mappable but not in desired set
        for role_name, user_role in current_mappable.items():
            if role_name not in desired_role_names:
                await session.delete(user_role)
                logger.info(
                    "SAML group sync: removed role '%s' from user %s",
                    role_name,
                    user.id,
                )

        # Add roles that are desired but not currently assigned
        assigned_roles: list[str] = []
        for role_name in desired_role_names:
            if role_name in current_mappable:
                assigned_roles.append(role_name)
                continue
            role = role_map.get(role_name)
            if role is None:
                logger.warning(
                    "SAML group sync: role '%s' not found in DB, skipping",
                    role_name,
                )
                continue
            new_ur = UserRole(
                user_id=user.id,
                role_id=role.id,
                scope=None,
            )
            session.add(new_ur)
            assigned_roles.append(role_name)
            logger.info(
                "SAML group sync: assigned role '%s' to user %s",
                role_name,
                user.id,
            )

        await session.flush()
        return assigned_roles

    # ------------------------------------------------------------------
    # User provisioning
    # ------------------------------------------------------------------

    async def provision_or_link(
        self,
        email: str,
        name: str,
        provider_user_id: str,
        session: AsyncSession,
    ) -> User:
        """Provision a new user or link to an existing one via SAML.

        Logic mirrors OIDCProvider.provision_or_link but uses ProviderType.SAML.
        SAML assertions are trusted (email considered verified by IdP).

        Args:
            email: User's email from the SAML assertion.
            name: User's display name.
            provider_user_id: NameID or uid attribute from the IdP.
            session: Active DB session.

        Returns:
            The User (existing or newly created).

        Raises:
            ValueError: If user account is suspended/deleted.
        """
        # 1. Check for existing provider link
        link_stmt = select(AuthProviderLink).where(
            AuthProviderLink.provider_type == ProviderType.SAML,
            AuthProviderLink.provider_name == self.slug,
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

        # 2. Check for existing user with matching email (auto-link)
        user_stmt = select(User).where(User.primary_email == email)
        user_result = await session.execute(user_stmt)
        existing_user = user_result.scalar_one_or_none()

        if existing_user is not None:
            link = AuthProviderLink(
                user_id=existing_user.id,
                provider_type=ProviderType.SAML,
                provider_name=self.slug,
                provider_user_id=provider_user_id,
            )
            session.add(link)
            await session.flush()
            logger.info(
                "Auto-linked SAML provider '%s' (uid=%s) to existing user %s",
                self.slug,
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
            password_hash=None,  # SAML users have no local password
        )
        session.add(user)
        await session.flush()

        # AuthProviderLink
        link = AuthProviderLink(
            user_id=user.id,
            provider_type=ProviderType.SAML,
            provider_name=self.slug,
            provider_user_id=provider_user_id,
        )
        session.add(link)

        # Domain
        domain_name = email.rsplit("@", 1)[1]
        domain_stmt = select(Domain).where(Domain.name == domain_name)
        domain_result = await session.execute(domain_stmt)
        domain = domain_result.scalar_one_or_none()
        if domain is None:
            domain = Domain(name=domain_name, is_active=True)
            session.add(domain)
            await session.flush()

        # Personal mailbox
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

        # Default IMAP folders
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
            "Provisioned new user from SAML: provider=%s, email=%s, user_id=%s",
            self.slug,
            email,
            user.id,
        )
        return user


# ---------------------------------------------------------------------------
# 10C-05: Debug assertion parsing
# ---------------------------------------------------------------------------


def parse_saml_response_debug(
    saml_response_b64: str,
    provider: SamlProviderModel | None = None,
    auth_service_url: str = "",
) -> dict[str, Any]:
    """Parse a base64-encoded SAML response for debugging purposes.

    Does NOT validate signatures or time constraints -- purely for
    human-readable inspection of the XML structure and attributes.

    If a ``provider`` with an SP private key is supplied, encrypted
    assertions will be attempted for decryption.

    Args:
        saml_response_b64: Base64-encoded SAML Response XML.
        provider: Optional SamlProvider model (for decryption attempt).
        auth_service_url: Base URL (needed if provider is given for settings).

    Returns:
        A dict with parsed assertion details including ``raw_xml``,
        ``issuer``, ``name_id``, ``attributes``, ``conditions``,
        ``is_encrypted``, etc.
    """
    try:
        xml_bytes = base64.b64decode(saml_response_b64)
    except Exception as exc:
        return {"error": f"Failed to base64-decode: {exc}"}

    xml_str = xml_bytes.decode("utf-8", errors="replace")

    result: dict[str, Any] = {
        "raw_xml": xml_str,
        "parsed": {},
        "attributes": {},
        "name_id": None,
        "issuer": None,
        "conditions": None,
        "is_encrypted": False,
    }

    try:
        ns = {
            "saml": "urn:oasis:names:tc:SAML:2.0:assertion",
            "samlp": "urn:oasis:names:tc:SAML:2.0:protocol",
            "xenc": "http://www.w3.org/2001/04/xmlenc#",
        }

        root = ElementTree.fromstring(xml_str)
        result["parsed"]["root_tag"] = root.tag

        # Check for encrypted assertion
        encrypted_assertions = root.findall(".//saml:EncryptedAssertion", ns)
        if encrypted_assertions:
            result["is_encrypted"] = True
            result["parsed"]["encrypted_assertion_count"] = len(
                encrypted_assertions
            )

            # Try to decrypt if SP private key is available
            if provider is not None:
                sp_key = provider.get_sp_private_key()
                if sp_key:
                    try:
                        from onelogin.saml2.utils import OneLogin_Saml2_Utils

                        enc_data = encrypted_assertions[0].find(
                            "xenc:EncryptedData", ns
                        )
                        if enc_data is not None:
                            decrypted = OneLogin_Saml2_Utils.decrypt_element(
                                enc_data, sp_key
                            )
                            if decrypted is not None:
                                result["parsed"]["decrypted_assertion"] = (
                                    ElementTree.tostring(
                                        decrypted, encoding="unicode"
                                    )
                                )
                    except Exception as dec_exc:
                        result["parsed"]["decryption_error"] = str(dec_exc)

        # Issuer
        issuer = root.find(".//saml:Issuer", ns)
        if issuer is not None and issuer.text:
            result["issuer"] = issuer.text

        # Status
        status_code = root.find(".//samlp:Status/samlp:StatusCode", ns)
        if status_code is not None:
            result["parsed"]["status_code"] = status_code.get("Value", "")

        # Process unencrypted assertion
        assertion = root.find(".//saml:Assertion", ns)
        if assertion is not None:
            _parse_assertion_element(assertion, result, ns)

    except ElementTree.ParseError as parse_exc:
        result["error"] = f"XML parse error: {parse_exc}"

    return result


def _parse_assertion_element(
    assertion: ElementTree.Element,
    result: dict[str, Any],
    ns: dict[str, str],
) -> None:
    """Extract details from an unencrypted SAML Assertion element."""
    # NameID
    name_id_el = assertion.find(".//saml:Subject/saml:NameID", ns)
    if name_id_el is not None:
        result["name_id"] = {
            "value": name_id_el.text,
            "format": name_id_el.get("Format", ""),
        }

    # Conditions
    conditions_el = assertion.find(".//saml:Conditions", ns)
    if conditions_el is not None:
        result["conditions"] = {
            "not_before": conditions_el.get("NotBefore", ""),
            "not_on_or_after": conditions_el.get("NotOnOrAfter", ""),
        }

    # Attributes
    attr_stmts = assertion.findall(
        ".//saml:AttributeStatement/saml:Attribute", ns
    )
    for attr in attr_stmts:
        attr_name = attr.get("Name", "unknown")
        values = [
            v.text or "" for v in attr.findall("saml:AttributeValue", ns)
        ]
        result["attributes"][attr_name] = values

    # SessionIndex
    authn_stmt = assertion.find(".//saml:AuthnStatement", ns)
    if authn_stmt is not None:
        result["parsed"]["session_index"] = authn_stmt.get(
            "SessionIndex", ""
        )
        result["parsed"]["authn_instant"] = authn_stmt.get(
            "AuthnInstant", ""
        )


# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------


def _strip_pem_headers(pem_text: str) -> str:
    """Remove PEM header/footer lines and whitespace.

    python3-saml expects raw base64-encoded certificate/key bodies
    without ``-----BEGIN ...-----`` / ``-----END ...-----`` lines.

    Args:
        pem_text: PEM-formatted string.

    Returns:
        Base64 body only (no headers, no newlines).
    """
    lines = pem_text.strip().splitlines()
    body_lines = [
        line.strip()
        for line in lines
        if not line.strip().startswith("-----")
    ]
    return "".join(body_lines)


def _first_attr(attributes: dict[str, list[str]], key: str) -> str:
    """Return the first value for an attribute key, or empty string."""
    values = attributes.get(key, [])
    return values[0] if values else ""


def _derive_username(email: str) -> str:
    """Derive a unique username from an email address with a random suffix."""
    local = email.split("@")[0]
    suffix = secrets.token_hex(2)
    return f"{local}_{suffix}"
