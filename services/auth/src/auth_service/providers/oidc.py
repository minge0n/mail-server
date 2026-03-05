"""Generic OIDC Provider — supports Google, GitHub, Keycloak, and any standard OIDC IdP.

Implements the Authorization Code Flow with PKCE (RFC 7636):
1. Generate authorization URL with state, nonce, code_challenge.
2. Handle callback: validate state, exchange code for tokens, verify ID token.
3. Auto-provision or link user based on email matching.

For non-standard providers (GitHub): skip ID token verification, use
/user and /user/emails API endpoints instead.

Security:
- Algorithm restriction: only RS256 and ES256 accepted; HS256 and ``none``
  are rejected (see .plans/phase05-auth-users.md batch 9 fix).
- Nonce verification is REQUIRED (not optional).
- ``redirect_uri`` validated against configured allowlist.
- ``email_verified`` must be true before auto-linking to an existing user.

See .plans/auth-system.md and .plans/phase05-auth-users.md for specification.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import logging
import secrets
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt as pyjwt
import redis.asyncio as aioredis
from jwt import PyJWKClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mail_common.models.domain import Domain
from mail_common.models.mailbox import Mailbox, MailboxType
from mail_common.models.message import ImapFolder
from mail_common.models.rbac import Role, UserRole
from mail_common.models.user import AuthProviderLink, ProviderType, User, UserStatus

logger = logging.getLogger(__name__)

# Algorithms accepted for ID token verification.
# HS256 and ``none`` are explicitly rejected (security).
ALLOWED_ALGORITHMS = ("RS256", "ES256")

# OIDC state/verifier TTL in Redis (5 minutes).
OIDC_STATE_TTL = 300

# Discovery and JWKS cache TTL (1 hour).
DISCOVERY_CACHE_TTL = 3600

# Default IMAP folders created for new users.
DEFAULT_IMAP_FOLDERS = ("INBOX", "Drafts", "Sent", "Trash", "Junk")


class OIDCProvider:
    """Generic OIDC authentication provider.

    Handles Authorization Code Flow with PKCE for any OIDC-compliant IdP.
    Non-standard providers (e.g., GitHub) are supported via manual endpoint
    configuration and ``id_token_supported=false``.

    Args:
        config: Provider configuration dict with keys:
            - ``name``: Provider display name (e.g., ``google``).
            - ``issuer_url``: OIDC issuer URL (for discovery).
            - ``client_id``: OAuth2 client ID.
            - ``client_secret``: OAuth2 client secret.
            - ``scopes``: List of OAuth2 scopes (default: ``["openid", "email", "profile"]``).
            - ``redirect_uris``: List of allowed redirect URIs.
            - ``id_token_supported``: Whether the provider returns ID tokens
              (default: ``true``; set ``false`` for GitHub).
            - Manual endpoint overrides (for non-discovery providers):
              ``authorization_endpoint``, ``token_endpoint``,
              ``userinfo_endpoint``, ``jwks_uri``.
        redis: Async Redis connection for state/cache storage.
    """

    def __init__(self, config: dict[str, Any], redis: aioredis.Redis) -> None:
        self.name: str = config["name"]
        self._client_id: str = config["client_id"]
        self._client_secret: str = config["client_secret"]
        self._issuer_url: str | None = config.get("issuer_url")
        self._scopes: list[str] = config.get("scopes", ["openid", "email", "profile"])
        self._redirect_uris: list[str] = config.get("redirect_uris", [])
        self._id_token_supported: bool = config.get("id_token_supported", True)
        self._redis = redis

        # Manual endpoint overrides (for GitHub or other non-discovery providers)
        self._manual_endpoints: dict[str, str] = {}
        for key in (
            "authorization_endpoint",
            "token_endpoint",
            "userinfo_endpoint",
            "jwks_uri",
        ):
            if key in config:
                self._manual_endpoints[key] = config[key]

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------

    async def discover(self, issuer_url: str | None = None) -> dict[str, str]:
        """Fetch OIDC discovery document and extract endpoints.

        Falls back to manual endpoint config if discovery is unavailable.
        Results are cached in Redis for 1 hour.

        Args:
            issuer_url: The issuer URL (defaults to config ``issuer_url``).

        Returns:
            Dict with ``authorization_endpoint``, ``token_endpoint``,
            ``userinfo_endpoint``, ``jwks_uri``.

        Raises:
            ValueError: If issuer_url is not configured and no manual
                endpoints are provided.
        """
        url = issuer_url or self._issuer_url

        # If manual endpoints are configured, return them directly
        if not url and self._manual_endpoints:
            return self._manual_endpoints

        if not url:
            raise ValueError(
                f"OIDC provider '{self.name}': no issuer_url configured "
                "and no manual endpoints provided"
            )

        # Check cache
        cache_key = f"oidc:discovery:{self.name}"
        try:
            cached = await self._redis.get(cache_key)
            if cached:
                return json.loads(cached)
        except Exception:
            pass

        # Fetch discovery document
        discovery_url = f"{url.rstrip('/')}/.well-known/openid-configuration"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(discovery_url)
            resp.raise_for_status()
            doc = resp.json()

        endpoints = {
            "authorization_endpoint": doc["authorization_endpoint"],
            "token_endpoint": doc["token_endpoint"],
            "userinfo_endpoint": doc.get("userinfo_endpoint", ""),
            "jwks_uri": doc.get("jwks_uri", ""),
        }

        # Cache for 1 hour
        with contextlib.suppress(Exception):
            await self._redis.set(cache_key, json.dumps(endpoints), ex=DISCOVERY_CACHE_TTL)

        return endpoints

    async def load_jwks(self, jwks_uri: str) -> PyJWKClient:
        """Create a PyJWKClient for the given JWKS URI.

        The PyJWKClient handles its own caching internally.

        Args:
            jwks_uri: The JWKS endpoint URL.

        Returns:
            A configured PyJWKClient instance.
        """
        return PyJWKClient(jwks_uri, cache_keys=True, lifespan=DISCOVERY_CACHE_TTL)

    # ------------------------------------------------------------------
    # Authorization URL
    # ------------------------------------------------------------------

    async def get_authorization_url(
        self,
        state: str | None = None,
        redirect_uri: str | None = None,
    ) -> tuple[str, str, str, str]:
        """Build the OIDC authorization URL with PKCE.

        Generates a code_verifier, code_challenge, state, and nonce.
        Stores them in Redis with a 5-minute TTL for later validation.

        Args:
            state: Optional externally-provided state parameter.
            redirect_uri: The redirect URI for the callback.

        Returns:
            Tuple of (authorization_url, state, code_verifier, nonce).

        Raises:
            ValueError: If redirect_uri is not in the configured allowlist.
        """
        if redirect_uri and self._redirect_uris and redirect_uri not in self._redirect_uris:
            raise ValueError(
                f"redirect_uri '{redirect_uri}' not in allowed list: {self._redirect_uris}"
            )

        endpoints = await self.discover()

        # Generate PKCE parameters
        code_verifier = secrets.token_urlsafe(64)
        code_challenge = _generate_code_challenge(code_verifier)

        # Generate state and nonce
        if state is None:
            state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)

        # Store in Redis for validation during callback
        state_data = {
            "code_verifier": code_verifier,
            "nonce": nonce,
            "redirect_uri": redirect_uri or "",
            "provider": self.name,
        }
        state_key = f"oidc:state:{state}"
        await self._redis.set(state_key, json.dumps(state_data), ex=OIDC_STATE_TTL)

        # Build authorization URL
        params: dict[str, str] = {
            "client_id": self._client_id,
            "response_type": "code",
            "scope": " ".join(self._scopes),
            "redirect_uri": redirect_uri or "",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }

        if self._id_token_supported:
            params["nonce"] = nonce

        auth_url = f"{endpoints['authorization_endpoint']}?{urlencode(params)}"

        return auth_url, state, code_verifier, nonce

    # ------------------------------------------------------------------
    # Callback handling
    # ------------------------------------------------------------------

    async def handle_callback(
        self,
        code: str,
        state: str,
        redirect_uri: str,
        session: AsyncSession,
        jwt_private_key: str,
        jwt_config: dict[str, Any],
    ) -> tuple[User, str]:
        """Handle the OIDC callback: exchange code, verify tokens, provision user.

        Args:
            code: The authorization code from the IdP.
            state: The state parameter from the callback.
            redirect_uri: The redirect_uri used in the authorization request.
            session: Active DB session.
            jwt_private_key: RSA private key for issuing internal JWT.
            jwt_config: Dict with ``issuer``, ``audience``, ``access_expiry``.

        Returns:
            Tuple of (User, access_token).

        Raises:
            ValueError: If state is invalid, tokens fail verification, or
                other security checks fail.
        """
        # 1. Validate state from Redis (one-time use)
        state_key = f"oidc:state:{state}"
        raw_state = await self._redis.get(state_key)
        if raw_state is None:
            raise ValueError("Invalid or expired OIDC state")

        state_data = json.loads(raw_state)
        # Delete immediately (one-time use)
        await self._redis.delete(state_key)

        code_verifier = state_data["code_verifier"]
        nonce = state_data["nonce"]

        # 2. Exchange code for tokens
        endpoints = await self.discover()
        token_data = await self._exchange_code(
            code=code,
            redirect_uri=redirect_uri,
            code_verifier=code_verifier,
            token_endpoint=endpoints["token_endpoint"],
        )

        # 3. Extract user info
        if self._id_token_supported:
            user_info = await self._verify_id_token(
                token_data=token_data,
                nonce=nonce,
                jwks_uri=endpoints.get("jwks_uri", ""),
            )
        else:
            # Non-standard provider (e.g., GitHub): use API endpoints
            access_token = token_data["access_token"]
            user_info = await self._fetch_user_info_github(access_token)

        email = user_info.get("email", "")
        name = user_info.get("name", "")
        provider_user_id = user_info.get("sub") or user_info.get("id", "")
        email_verified = user_info.get("email_verified", False)

        if not email:
            raise ValueError("OIDC provider did not return an email address")

        # 4. Provision or link user
        user = await self.provision_or_link(
            email=email,
            name=name,
            provider_name=self.name,
            provider_user_id=str(provider_user_id),
            email_verified=email_verified,
            session=session,
        )

        # 5. Issue internal JWT
        from auth_service import jwt as jwt_mod
        from auth_service.api import _get_user_roles_and_mailboxes

        role_names, mailbox_addresses = await _get_user_roles_and_mailboxes(user, session)

        access_token = jwt_mod.create_access_token(
            user_id=user.id,
            email=user.primary_email,
            roles=role_names,
            mailboxes=mailbox_addresses,
            private_key=jwt_private_key,
            expiry_seconds=jwt_config.get("access_expiry", 900),
            issuer=jwt_config.get("issuer", "mail-server-auth"),
            audience=jwt_config.get("audience", "mail-server"),
        )

        return user, access_token

    # ------------------------------------------------------------------
    # User provisioning
    # ------------------------------------------------------------------

    async def provision_or_link(
        self,
        email: str,
        name: str,
        provider_name: str,
        provider_user_id: str,
        email_verified: bool,
        session: AsyncSession,
    ) -> User:
        """Provision a new user or link to an existing one.

        Logic:
        1. Check ``auth_provider_links`` for existing link -> return user.
        2. Check ``users`` for matching ``primary_email``:
           - If found AND ``email_verified=True``: auto-link to existing user.
           - If found AND ``email_verified=False``: reject (security).
        3. If no match: create new User + personal Mailbox + default IMAP
           folders + assign ``mailbox_user`` role.

        Args:
            email: User's email from the OIDC provider.
            name: User's display name from the OIDC provider.
            provider_name: Name of the OIDC provider (e.g., ``google``).
            provider_user_id: User's ID at the OIDC provider.
            email_verified: Whether the provider has verified the email.
            session: Active DB session.

        Returns:
            The User (existing or newly created).

        Raises:
            ValueError: If auto-link is rejected due to unverified email.
        """
        # 1. Check for existing provider link
        link_stmt = select(AuthProviderLink).where(
            AuthProviderLink.provider_type == ProviderType.OIDC,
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
                    f"Cannot auto-link to existing user: OIDC provider "
                    f"'{provider_name}' did not verify the email address '{email}'. "
                    f"Auto-linking requires email_verified=true."
                )

            # Auto-link verified email to existing user
            link = AuthProviderLink(
                user_id=existing_user.id,
                provider_type=ProviderType.OIDC,
                provider_name=provider_name,
                provider_user_id=provider_user_id,
            )
            session.add(link)
            await session.flush()
            logger.info(
                "Auto-linked OIDC provider '%s' (sub=%s) to existing user %s",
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
            password_hash=None,  # OIDC users have no local password
        )
        session.add(user)
        await session.flush()

        # Create AuthProviderLink
        link = AuthProviderLink(
            user_id=user.id,
            provider_type=ProviderType.OIDC,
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
            "Provisioned new user from OIDC: provider=%s, email=%s, user_id=%s",
            provider_name,
            email,
            user.id,
        )
        return user

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    async def _exchange_code(
        self,
        code: str,
        redirect_uri: str,
        code_verifier: str,
        token_endpoint: str,
    ) -> dict[str, Any]:
        """Exchange authorization code for tokens at the token endpoint.

        Args:
            code: The authorization code.
            redirect_uri: The redirect URI used in the auth request.
            code_verifier: The PKCE code verifier.
            token_endpoint: The token endpoint URL.

        Returns:
            Token response dict with ``access_token``, ``id_token``, etc.

        Raises:
            ValueError: If the token exchange fails.
        """
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "code_verifier": code_verifier,
        }

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                token_endpoint,
                data=data,
                headers={"Accept": "application/json"},
            )

            if resp.status_code != 200:
                logger.error(
                    "OIDC token exchange failed: status=%d, body=%s",
                    resp.status_code,
                    resp.text[:500],
                )
                raise ValueError(f"Token exchange failed: HTTP {resp.status_code}")

            return resp.json()

    async def _verify_id_token(
        self,
        token_data: dict[str, Any],
        nonce: str,
        jwks_uri: str,
    ) -> dict[str, Any]:
        """Verify the ID token from the token response.

        Security checks:
        - Algorithm must be RS256 or ES256 (reject HS256 and ``none``).
        - Issuer must match configured issuer_url.
        - Audience must contain our client_id.
        - Token must not be expired.
        - Nonce must match (REQUIRED, not optional).

        Args:
            token_data: Token response containing ``id_token``.
            nonce: Expected nonce value.
            jwks_uri: The JWKS endpoint for key retrieval.

        Returns:
            Decoded ID token claims.

        Raises:
            ValueError: If ID token is missing or verification fails.
        """
        id_token = token_data.get("id_token")
        if not id_token:
            raise ValueError("No id_token in token response")

        # Check algorithm before full verification
        try:
            unverified_header = pyjwt.get_unverified_header(id_token)
        except pyjwt.exceptions.DecodeError as exc:
            raise ValueError(f"Cannot decode ID token header: {exc}") from exc

        alg = unverified_header.get("alg", "")
        if alg not in ALLOWED_ALGORITHMS:
            raise ValueError(
                f"ID token uses disallowed algorithm '{alg}'. "
                f"Only {ALLOWED_ALGORITHMS} are accepted."
            )

        # Load signing key from JWKS
        if not jwks_uri:
            raise ValueError("No jwks_uri available for ID token verification")

        jwks_client = await self.load_jwks(jwks_uri)
        signing_key = jwks_client.get_signing_key_from_jwt(id_token)

        # Verify and decode
        try:
            claims = pyjwt.decode(
                id_token,
                signing_key.key,
                algorithms=list(ALLOWED_ALGORITHMS),
                audience=self._client_id,
                issuer=self._issuer_url,
                options={"require": ["sub", "iss", "aud", "exp", "iat"]},
            )
        except pyjwt.ExpiredSignatureError as exc:
            raise ValueError("ID token has expired") from exc
        except pyjwt.InvalidTokenError as exc:
            raise ValueError(f"ID token verification failed: {exc}") from exc

        # Verify nonce (REQUIRED)
        token_nonce = claims.get("nonce")
        if token_nonce != nonce:
            raise ValueError(f"Nonce mismatch: expected '{nonce}', got '{token_nonce}'")

        return claims

    async def _fetch_user_info_github(
        self,
        access_token: str,
    ) -> dict[str, Any]:
        """Fetch user info from GitHub's /user and /user/emails endpoints.

        Used for providers where ``id_token_supported=false``.

        Args:
            access_token: The OAuth2 access token.

        Returns:
            Dict with ``email``, ``name``, ``id``, ``email_verified``.

        Raises:
            ValueError: If the GitHub API calls fail.
        """
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        }

        async with httpx.AsyncClient(timeout=10.0) as client:
            # Fetch user profile
            user_resp = await client.get(
                "https://api.github.com/user",
                headers=headers,
            )
            if user_resp.status_code != 200:
                raise ValueError(f"GitHub /user API failed: HTTP {user_resp.status_code}")

            user_data = user_resp.json()

            # Fetch emails
            emails_resp = await client.get(
                "https://api.github.com/user/emails",
                headers=headers,
            )
            if emails_resp.status_code != 200:
                raise ValueError(f"GitHub /user/emails API failed: HTTP {emails_resp.status_code}")

            emails_data = emails_resp.json()

        # Find primary verified email
        email = ""
        email_verified = False
        for entry in emails_data:
            if entry.get("primary") and entry.get("verified"):
                email = entry["email"]
                email_verified = True
                break

        # Fallback to first verified email
        if not email:
            for entry in emails_data:
                if entry.get("verified"):
                    email = entry["email"]
                    email_verified = True
                    break

        # Last resort: use the profile email
        if not email:
            email = user_data.get("email", "")
            email_verified = False

        return {
            "email": email,
            "name": user_data.get("name") or user_data.get("login", ""),
            "id": str(user_data.get("id", "")),
            "sub": str(user_data.get("id", "")),
            "email_verified": email_verified,
        }


# ---------------------------------------------------------------------------
# Utility functions
# ---------------------------------------------------------------------------


def _generate_code_challenge(code_verifier: str) -> str:
    """Generate a PKCE S256 code challenge from a code verifier.

    Args:
        code_verifier: The random code verifier string.

    Returns:
        The base64url-encoded SHA-256 hash.
    """
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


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
