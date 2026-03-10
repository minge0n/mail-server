"""Auth API routes.

Provides authentication endpoints for the mail-server platform:
- Login / refresh / logout (cookie-based refresh tokens)
- User info (GET /auth/me)
- Internal credential verification for SMTP/IMAP
- API key self-service
- OIDC OAuth2 login (Phase 5A)
- Internal RBAC permission check (Phase 5C)

See .plans/00-mvp-dashboard.md (MVP-A-04), .plans/auth-system.md,
and .plans/phase05-auth-users.md.
"""

import logging
import uuid
from collections.abc import AsyncGenerator
from typing import Annotated, Any

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from auth_service import apikey as apikey_mod
from auth_service import jwt as jwt_mod
from auth_service.providers.local import LocalProvider
from auth_service.providers.oidc import OIDCProvider
from auth_service.providers.saml import SAMLProvider
from mail_common.models.apikey import ApiKey
from mail_common.models.mailbox import Mailbox
from mail_common.models.rbac import Role, UserRole
from mail_common.models.user import User, UserStatus
from mail_common.schemas.apikey import ApiKeyCreate, ApiKeyCreateResponse, ApiKeyResponse

logger = logging.getLogger(__name__)

router = APIRouter()
security = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------------------
# Request / Response schemas
# ---------------------------------------------------------------------------


class LoginRequest(BaseModel):
    """POST /auth/login request body."""

    username: str
    password: str


class TokenResponse(BaseModel):
    """Successful login / refresh response body."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int


class MeResponse(BaseModel):
    """GET /auth/me response body."""

    id: uuid.UUID
    username: str
    email: str
    display_name: str | None
    preferred_language: str
    roles: list[str]
    mailboxes: list[str]


class VerifyCredentialsRequest(BaseModel):
    """POST /internal/verify-credentials request body."""

    username: str
    credential: str
    protocol: str = Field(pattern=r"^(smtp|imap)$")
    credential_type: str = "auto"


class VerifyCredentialsResponse(BaseModel):
    """Credential verification result."""

    authenticated: bool
    user_id: str | None = None
    email: str | None = None
    roles: list[str] = []
    accessible_mailboxes: list[str] = []
    credential_type: str | None = None
    reason: str | None = None


# ---------------------------------------------------------------------------
# Dependency helpers
# ---------------------------------------------------------------------------


def _get_app_state(request: Request) -> dict[str, Any]:
    """Get shared application state from the request."""
    return {
        "session_factory": request.app.state.session_factory,
        "private_key": request.app.state.jwt_private_key,
        "public_key": request.app.state.jwt_public_key,
        "config": request.app.state.config,
    }


async def _get_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """Yield a DB session from the app session factory."""
    async with request.app.state.session_factory() as session:
        yield session


async def _get_user_roles_and_mailboxes(
    user: User,
    session: AsyncSession,
) -> tuple[list[str], list[str]]:
    """Load role names and mailbox addresses for a user.

    Returns:
        (role_names, mailbox_addresses) tuple.
    """
    # Roles
    stmt_roles = (
        select(Role.name)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user.id, Role.is_active.is_(True))
    )
    result = await session.execute(stmt_roles)
    role_names = list(result.scalars().all())

    # Mailboxes (owned by this user)
    stmt_mb = select(Mailbox.address).where(
        Mailbox.owner_id == user.id,
        Mailbox.is_active.is_(True),
    )
    result = await session.execute(stmt_mb)
    mailbox_addresses = list(result.scalars().all())

    return role_names, mailbox_addresses


async def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)] = None,
) -> User:
    """FastAPI dependency: extract and verify JWT, return the User.

    Raises:
        HTTPException: 401 if token is missing, invalid, or user not found.
    """
    if credentials is None:
        raise HTTPException(status_code=401, detail="Not authenticated")

    token = credentials.credentials
    public_key = request.app.state.jwt_public_key
    config = request.app.state.config

    payload = jwt_mod.verify_token(
        token,
        public_key,
        issuer=config.jwt_issuer,
        audience=config.jwt_audience,
    )
    if payload is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid token payload")

    async with request.app.state.session_factory() as session:
        stmt = select(User).where(User.id == uuid.UUID(user_id))
        result = await session.execute(stmt)
        user = result.scalar_one_or_none()

    if user is None or user.status != UserStatus.ACTIVE:
        raise HTTPException(status_code=401, detail="User not found or inactive")

    return user


# ---------------------------------------------------------------------------
# Auth endpoints
# ---------------------------------------------------------------------------


@router.post("/auth/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
) -> TokenResponse:
    """Authenticate with username + password, return access token + refresh cookie.

    - Access token returned in response body.
    - Refresh token set as httpOnly, Secure, SameSite=Lax cookie.
    """
    config = request.app.state.config

    async with request.app.state.session_factory() as session:
        provider = LocalProvider(session)
        user = await provider.authenticate({"username": body.username, "password": body.password})

        if user is None:
            raise HTTPException(status_code=401, detail="Invalid credentials")

        role_names, mailbox_addresses = await _get_user_roles_and_mailboxes(user, session)

        access_token = jwt_mod.create_access_token(
            user_id=user.id,
            email=user.primary_email,
            roles=role_names,
            mailboxes=mailbox_addresses,
            private_key=request.app.state.jwt_private_key,
            expiry_seconds=config.jwt_access_expiry,
            issuer=config.jwt_issuer,
            audience=config.jwt_audience,
        )

        raw_refresh = await jwt_mod.create_refresh_token(
            user_id=user.id,
            session=session,
            expiry_seconds=config.jwt_refresh_expiry,
        )

        await session.commit()

    # Set refresh token as httpOnly cookie
    response.set_cookie(
        key="refresh_token",
        value=raw_refresh,
        httponly=True,
        secure=True,
        samesite="lax",
        max_age=config.jwt_refresh_expiry,
        path="/auth",
    )

    return TokenResponse(
        access_token=access_token,
        expires_in=config.jwt_access_expiry,
    )


@router.post("/auth/refresh", response_model=TokenResponse)
async def refresh(
    request: Request,
    response: Response,
    refresh_token: Annotated[str | None, Cookie()] = None,
) -> TokenResponse:
    """Validate refresh token from cookie, issue new tokens (rotation).

    The old refresh token is revoked; a new one is issued.
    """
    if not refresh_token:
        raise HTTPException(status_code=401, detail="No refresh token")

    config = request.app.state.config

    async with request.app.state.session_factory() as session:
        refresh_record = await jwt_mod.validate_refresh_token(refresh_token, session)

        if refresh_record is None:
            raise HTTPException(status_code=401, detail="Invalid or expired refresh token")

        # Revoke old token (rotation)
        refresh_record.is_revoked = True
        await session.flush()

        # Load user
        stmt = select(User).where(User.id == refresh_record.user_id)
        result = await session.execute(stmt)
        user = result.scalar_one_or_none()

        if user is None or user.status != UserStatus.ACTIVE:
            raise HTTPException(status_code=401, detail="User not found or inactive")

        role_names, mailbox_addresses = await _get_user_roles_and_mailboxes(user, session)

        access_token = jwt_mod.create_access_token(
            user_id=user.id,
            email=user.primary_email,
            roles=role_names,
            mailboxes=mailbox_addresses,
            private_key=request.app.state.jwt_private_key,
            expiry_seconds=config.jwt_access_expiry,
            issuer=config.jwt_issuer,
            audience=config.jwt_audience,
        )

        raw_refresh = await jwt_mod.create_refresh_token(
            user_id=user.id,
            session=session,
            expiry_seconds=config.jwt_refresh_expiry,
        )

        await session.commit()

    response.set_cookie(
        key="refresh_token",
        value=raw_refresh,
        httponly=True,
        secure=True,
        samesite="lax",
        max_age=config.jwt_refresh_expiry,
        path="/auth",
    )

    return TokenResponse(
        access_token=access_token,
        expires_in=config.jwt_access_expiry,
    )


@router.post("/auth/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    user: Annotated[User, Depends(get_current_user)],
) -> None:
    """Revoke all refresh tokens for the user and clear the cookie."""
    async with request.app.state.session_factory() as session:
        await jwt_mod.revoke_all_user_tokens(user.id, session)
        await session.commit()

    response.delete_cookie(
        key="refresh_token",
        path="/auth",
        httponly=True,
        secure=True,
        samesite="lax",
    )


@router.get("/auth/me", response_model=MeResponse)
async def get_me(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
) -> MeResponse:
    """Return current user info with roles and mailboxes."""
    async with request.app.state.session_factory() as session:
        role_names, mailbox_addresses = await _get_user_roles_and_mailboxes(user, session)

    return MeResponse(
        id=user.id,
        username=user.username,
        email=user.primary_email,
        display_name=user.display_name,
        preferred_language=user.preferred_language,
        roles=role_names,
        mailboxes=mailbox_addresses,
    )


# ---------------------------------------------------------------------------
# Internal credential verification (SMTP / IMAP)
# ---------------------------------------------------------------------------


@router.post("/internal/verify-credentials", response_model=VerifyCredentialsResponse)
async def verify_credentials(
    body: VerifyCredentialsRequest,
    request: Request,
) -> VerifyCredentialsResponse:
    """Verify credentials for SMTP/IMAP authentication.

    Called by smtp-inbound, smtp-outbound, and imap services.
    If credential starts with ``ms_`` -> API key path.
    Otherwise -> password verification.
    """
    async with request.app.state.session_factory() as session:
        credential = body.credential
        protocol = body.protocol

        # Determine credential type
        cred_type = body.credential_type
        if cred_type == "auto":
            cred_type = "apikey" if credential.startswith("ms_") else "password"

        if cred_type == "apikey":
            user = await apikey_mod.verify_api_key(credential, protocol, session)
            if user is None:
                return VerifyCredentialsResponse(
                    authenticated=False,
                    reason="invalid_credential",
                )
        else:
            # Password authentication
            provider = LocalProvider(session)
            user = await provider.authenticate({"username": body.username, "password": credential})
            if user is None:
                return VerifyCredentialsResponse(
                    authenticated=False,
                    reason="invalid_credential",
                )

        # Load roles and mailboxes
        role_names, mailbox_addresses = await _get_user_roles_and_mailboxes(user, session)

        await session.commit()

    return VerifyCredentialsResponse(
        authenticated=True,
        user_id=str(user.id),
        email=user.primary_email,
        roles=role_names,
        accessible_mailboxes=mailbox_addresses,
        credential_type=cred_type,
    )


# ---------------------------------------------------------------------------
# API key self-service
# ---------------------------------------------------------------------------


@router.get("/auth/me/apikeys", response_model=list[ApiKeyResponse])
async def list_my_apikeys(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
) -> list[ApiKeyResponse]:
    """List current user's API keys (without raw key)."""
    async with request.app.state.session_factory() as session:
        stmt = select(ApiKey).where(ApiKey.user_id == user.id).order_by(ApiKey.created_at.desc())
        result = await session.execute(stmt)
        keys = result.scalars().all()

    return [ApiKeyResponse.model_validate(k) for k in keys]


@router.post("/auth/me/apikeys", response_model=ApiKeyCreateResponse, status_code=201)
async def create_my_apikey(
    body: ApiKeyCreate,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
) -> ApiKeyCreateResponse:
    """Create a new API key for the current user. Raw key returned once."""
    async with request.app.state.session_factory() as session:
        raw_key, api_key = await apikey_mod.generate_api_key(
            user_id=user.id,
            name=body.name,
            allowed_protocols=body.allowed_protocols,
            expires_at=body.expires_at,
            session=session,
        )
        await session.commit()

        # Refresh to get all fields populated
        await session.refresh(api_key)

    resp = ApiKeyCreateResponse.model_validate(api_key)
    resp.key = raw_key
    return resp


@router.delete("/auth/me/apikeys/{key_id}", status_code=204)
async def revoke_my_apikey(
    key_id: uuid.UUID,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
) -> None:
    """Revoke (deactivate) an API key owned by the current user."""
    async with request.app.state.session_factory() as session:
        stmt = select(ApiKey).where(
            ApiKey.id == key_id,
            ApiKey.user_id == user.id,
        )
        result = await session.execute(stmt)
        api_key = result.scalar_one_or_none()

        if api_key is None:
            raise HTTPException(status_code=404, detail="API key not found")

        api_key.is_active = False
        await session.commit()


# ---------------------------------------------------------------------------
# OIDC OAuth2 endpoints (Phase 5A)
# ---------------------------------------------------------------------------


def _get_oidc_provider(provider_name: str, request: Request) -> OIDCProvider:
    """Load OIDC provider config from app state and return an OIDCProvider.

    Provider configurations are loaded from the ``auth.oidc_providers``
    config in the DB (via app.state) during startup.

    Args:
        provider_name: The provider slug (e.g., ``google``, ``github``).
        request: The current FastAPI request.

    Returns:
        A configured OIDCProvider instance.

    Raises:
        HTTPException: 404 if the provider is not configured.
    """
    oidc_configs: list[dict[str, Any]] = getattr(request.app.state, "oidc_providers", [])

    for cfg in oidc_configs:
        if cfg.get("name") == provider_name:
            return OIDCProvider(cfg, request.app.state.redis)

    raise HTTPException(
        status_code=404,
        detail=f"OIDC provider '{provider_name}' not configured",
    )


@router.get("/auth/oauth/providers")
async def list_oauth_providers(
    request: Request,
) -> list[dict[str, Any]]:
    """List available identity providers (OIDC + SAML) for the login page.

    Returns only public information (name, slug, type) -- never secrets
    or client IDs.  Reads from app.state.oidc_providers and
    app.state.saml_providers which are loaded from the DB on startup and
    refreshed periodically.
    """
    providers: list[dict[str, Any]] = []

    oidc_configs: list[dict[str, Any]] = getattr(request.app.state, "oidc_providers", [])
    for cfg in oidc_configs:
        providers.append({
            "slug": cfg.get("name", ""),
            "display_name": cfg.get("display_name", cfg.get("name", "")),
            "type": "oidc",
        })

    saml_configs: list[dict[str, Any]] = getattr(request.app.state, "saml_providers", [])
    for cfg in saml_configs:
        providers.append({
            "slug": cfg.get("slug", ""),
            "display_name": cfg.get("display_name", ""),
            "type": "saml",
        })

    return providers


@router.get("/auth/oauth/{provider}/authorize")
async def oauth_authorize(
    provider: str,
    request: Request,
    redirect_uri: str | None = None,
) -> dict[str, str]:
    """Start OIDC login flow: return the authorization URL.

    The client should redirect the user's browser to the returned URL.

    Query params:
        redirect_uri: Optional override for the callback redirect URI.
    """
    oidc = _get_oidc_provider(provider, request)
    config = request.app.state.config

    # Determine redirect_uri
    if redirect_uri is None:
        # Default: construct from the auth service's own URL
        redirect_uri = f"{config.auth_service_url}/auth/oauth/{provider}/callback"

    try:
        auth_url, state, _, _ = await oidc.get_authorization_url(
            redirect_uri=redirect_uri,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {"authorization_url": auth_url, "state": state}


@router.get("/auth/oauth/{provider}/callback")
async def oauth_callback(
    provider: str,
    request: Request,
    response: Response,
    code: str = "",
    state: str = "",
    error: str | None = None,
    error_description: str | None = None,
) -> RedirectResponse:
    """Handle OIDC callback: exchange code, provision/link user, issue JWT.

    On success, sets refresh token cookie and redirects to dashboard with
    access token as a URL fragment (hash parameter).

    On error, redirects to dashboard login page with error info.
    """
    # Handle IdP errors
    if error:
        logger.warning("OIDC callback error from %s: %s — %s", provider, error, error_description)
        return RedirectResponse(
            url=f"/?error=oidc_error&provider={provider}&message={error_description or error}",
            status_code=302,
        )

    if not code or not state:
        raise HTTPException(status_code=400, detail="Missing code or state parameter")

    oidc = _get_oidc_provider(provider, request)
    config = request.app.state.config
    redirect_uri = f"{config.auth_service_url}/auth/oauth/{provider}/callback"

    try:
        async with request.app.state.session_factory() as session:
            user, access_token = await oidc.handle_callback(
                code=code,
                state=state,
                redirect_uri=redirect_uri,
                session=session,
                jwt_private_key=request.app.state.jwt_private_key,
                jwt_config={
                    "issuer": config.jwt_issuer,
                    "audience": config.jwt_audience,
                    "access_expiry": config.jwt_access_expiry,
                },
            )

            # Create refresh token
            raw_refresh = await jwt_mod.create_refresh_token(
                user_id=user.id,
                session=session,
                expiry_seconds=config.jwt_refresh_expiry,
            )

            await session.commit()

    except ValueError as exc:
        logger.warning("OIDC callback failed for %s: %s", provider, exc)
        return RedirectResponse(
            url=f"/?error=oidc_failed&provider={provider}&message={str(exc)}",
            status_code=302,
        )

    # Redirect to dashboard with access token in fragment
    # The dashboard reads the token from the hash and stores it in memory
    redirect = RedirectResponse(
        url=f"/#access_token={access_token}",
        status_code=302,
    )

    # Set refresh token cookie
    redirect.set_cookie(
        key="refresh_token",
        value=raw_refresh,
        httponly=True,
        secure=True,
        samesite="lax",
        max_age=config.jwt_refresh_expiry,
        path="/auth",
    )

    return redirect


# ---------------------------------------------------------------------------
# SAML endpoints (Phase 10A)
# ---------------------------------------------------------------------------


def _get_saml_provider(slug: str, request: Request) -> SAMLProvider:
    """Look up a SAML provider by slug from app state.

    Args:
        slug: The SAML provider slug (e.g. ``okta``, ``azure-ad``).
        request: The current FastAPI request.

    Returns:
        A configured SAMLProvider instance.

    Raises:
        HTTPException: 404 if the provider is not found or inactive.
    """
    saml_configs: list[dict[str, Any]] = getattr(request.app.state, "saml_providers", [])

    for cfg in saml_configs:
        if cfg.get("slug") == slug:
            return cfg["_provider"]

    raise HTTPException(
        status_code=404,
        detail=f"SAML provider '{slug}' not configured",
    )


@router.get("/auth/saml/{slug}/metadata")
async def saml_metadata(
    slug: str,
    request: Request,
) -> Response:
    """Return SP metadata XML for the given SAML provider.

    The metadata endpoint is public so IdP administrators can import it.
    """
    provider = _get_saml_provider(slug, request)
    try:
        metadata_xml = provider.get_metadata()
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return Response(content=metadata_xml, media_type="application/xml")


@router.get("/auth/saml/{slug}/login")
async def saml_login(
    slug: str,
    request: Request,
    return_to: str | None = None,
) -> RedirectResponse:
    """Initiate a SAML login flow by redirecting to the IdP.

    Query params:
        return_to: Optional URL to redirect to after successful ACS.
    """
    provider = _get_saml_provider(slug, request)

    try:
        redirect_url, request_id = provider.get_login_url(return_to=return_to)
    except Exception as exc:
        logger.error("SAML login initiation failed for %s: %s", slug, exc)
        raise HTTPException(status_code=500, detail="Failed to initiate SAML login") from exc

    # Store the request_id in Redis so we can validate InResponseTo in ACS
    redis = request.app.state.redis
    await redis.set(f"saml:request_id:{request_id}", slug, ex=300)

    return RedirectResponse(url=redirect_url, status_code=302)


@router.post("/auth/saml/{slug}/acs")
async def saml_acs(
    slug: str,
    request: Request,
) -> RedirectResponse:
    """SAML Assertion Consumer Service (ACS) endpoint.

    Receives the IdP's POST-binding SAML response, validates it,
    provisions/links the user, issues JWT tokens, and redirects to
    the dashboard.

    Also handles:
    - SAML session storage in Redis for SLO (10C-01)
    - Group-to-role mapping sync on login (10C-04)
    """
    provider = _get_saml_provider(slug, request)
    config = request.app.state.config

    # Parse form data
    form_data = await request.form()
    post_data = {k: v for k, v in form_data.items()}

    # Build the ACS URL that the IdP posted to
    acs_url = f"{config.auth_service_url}/auth/saml/{slug}/acs"

    try:
        user_info = await provider.process_acs_response(
            post_data=post_data,
            request_url=acs_url,
        )
    except ValueError as exc:
        logger.warning("SAML ACS failed for %s: %s", slug, exc)
        return RedirectResponse(
            url=f"/?error=saml_failed&provider={slug}&message={str(exc)}",
            status_code=302,
        )

    email = user_info.get("email", "")
    name = user_info.get("name", "")
    uid = user_info.get("uid", "")
    name_id = user_info.get("name_id", "")
    session_index = user_info.get("session_index", "")
    groups: list[str] = user_info.get("groups", [])

    if not email:
        return RedirectResponse(
            url=f"/?error=saml_failed&provider={slug}&message=No email in SAML response",
            status_code=302,
        )

    # Provision or link user and handle group-to-role mapping
    try:
        async with request.app.state.session_factory() as session:
            # Use the SAMLProvider's own provisioning method
            user = await provider.provision_or_link(
                email=email,
                name=name,
                provider_user_id=uid or email,
                session=session,
            )

            # 10C-04: Sync roles from IdP groups on login
            if groups and provider.model.sync_roles_on_login:
                await provider.sync_user_roles(
                    user=user,
                    groups=groups,
                    session=session,
                )

            # Issue tokens
            role_names, mailbox_addresses = await _get_user_roles_and_mailboxes(user, session)

            access_token = jwt_mod.create_access_token(
                user_id=user.id,
                email=user.primary_email,
                roles=role_names,
                mailboxes=mailbox_addresses,
                private_key=request.app.state.jwt_private_key,
                expiry_seconds=config.jwt_access_expiry,
                issuer=config.jwt_issuer,
                audience=config.jwt_audience,
            )

            raw_refresh = await jwt_mod.create_refresh_token(
                user_id=user.id,
                session=session,
                expiry_seconds=config.jwt_refresh_expiry,
            )

            await session.commit()

            # 10C-01: Store SAML session in Redis for later SLO
            await provider.store_saml_session(
                user_id=str(user.id),
                name_id=name_id or email,
                session_index=session_index,
            )

    except ValueError as exc:
        logger.warning("SAML user provisioning failed for %s: %s", slug, exc)
        return RedirectResponse(
            url=f"/?error=saml_failed&provider={slug}&message={str(exc)}",
            status_code=302,
        )

    # Redirect to dashboard with access token in fragment
    redirect = RedirectResponse(
        url=f"/#access_token={access_token}",
        status_code=302,
    )

    redirect.set_cookie(
        key="refresh_token",
        value=raw_refresh,
        httponly=True,
        secure=True,
        samesite="lax",
        max_age=config.jwt_refresh_expiry,
        path="/auth",
    )

    return redirect


# ---------------------------------------------------------------------------
# SAML SLO endpoints (Phase 10C-01)
# ---------------------------------------------------------------------------


@router.get("/auth/saml/{slug}/slo")
async def saml_slo_initiate(
    slug: str,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
) -> RedirectResponse:
    """SP-initiated SAML Single Logout (10C-01).

    Looks up the user's SAML session from Redis, builds a LogoutRequest,
    and redirects the user to the IdP's SLO endpoint.

    Requires the user to be authenticated (JWT Bearer token).
    """
    provider = _get_saml_provider(slug, request)

    # Retrieve the stored SAML session from Redis
    saml_session = await provider.get_saml_session(str(user.id))
    if saml_session is None:
        raise HTTPException(
            status_code=400,
            detail="No active SAML session found for this user and provider",
        )

    name_id = saml_session.get("name_id", "")
    session_index = saml_session.get("session_index") or None

    if not name_id:
        raise HTTPException(
            status_code=400,
            detail="SAML session missing NameID — cannot initiate SLO",
        )

    try:
        slo_redirect_url = provider.get_slo_url(
            name_id=name_id,
            session_index=session_index,
            return_to=f"{request.app.state.config.auth_service_url}/auth/saml/{slug}/slo/callback",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Revoke local refresh tokens
    async with request.app.state.session_factory() as session:
        await jwt_mod.revoke_all_user_tokens(user.id, session)
        await session.commit()

    # Clean up SAML session from Redis
    await provider.delete_saml_session(str(user.id))

    logger.info(
        "SP-initiated SLO for user %s via SAML provider %s",
        user.id,
        slug,
    )

    return RedirectResponse(url=slo_redirect_url, status_code=302)


@router.post("/auth/saml/{slug}/slo/callback")
async def saml_slo_callback(
    slug: str,
    request: Request,
) -> RedirectResponse:
    """Handle SAML SLO callback (LogoutResponse from IdP) via POST binding (10C-01).

    The IdP posts back a LogoutResponse after processing the SP-initiated
    LogoutRequest.  This endpoint validates the response and redirects the
    user to the login page.

    Also handles IdP-initiated LogoutRequest (back-channel or front-channel).
    """
    provider = _get_saml_provider(slug, request)

    # Parse form data
    form_data = await request.form()
    post_data = {k: str(v) for k, v in form_data.items()}

    # Parse query parameters (for HTTP-Redirect binding)
    get_data = dict(request.query_params)

    config = request.app.state.config
    callback_url = f"{config.auth_service_url}/auth/saml/{slug}/slo/callback"

    try:
        provider.process_slo_response(
            get_data=get_data if get_data else None,
            post_data=post_data if post_data else None,
            request_url=callback_url,
        )
    except ValueError as exc:
        logger.warning("SAML SLO callback failed for %s: %s", slug, exc)
        # Even on validation failure, redirect to login (SLO is best-effort)

    # If this was IdP-initiated, try to find and clean up the user session
    # by looking at the SAMLRequest (LogoutRequest) NameID
    saml_request_b64 = post_data.get("SAMLRequest") or get_data.get("SAMLRequest")
    if saml_request_b64:
        # IdP-initiated: try to extract NameID and clean up
        try:
            import base64
            from xml.etree import ElementTree

            xml_bytes = base64.b64decode(saml_request_b64)
            xml_str = xml_bytes.decode("utf-8", errors="replace")
            ns = {"saml": "urn:oasis:names:tc:SAML:2.0:assertion"}
            root = ElementTree.fromstring(xml_str)
            name_id_el = root.find(".//saml:NameID", ns)
            if name_id_el is not None and name_id_el.text:
                user_id = await provider.get_user_id_by_name_id(name_id_el.text)
                if user_id:
                    async with request.app.state.session_factory() as session:
                        await jwt_mod.revoke_all_user_tokens(
                            uuid.UUID(user_id), session
                        )
                        await session.commit()
                    await provider.delete_saml_session(user_id)
                    logger.info(
                        "IdP-initiated SLO: cleaned up session for user %s via %s",
                        user_id,
                        slug,
                    )
        except Exception:
            logger.exception("Failed to process IdP-initiated SLO for %s", slug)

    # Clear refresh token cookie and redirect to login
    redirect = RedirectResponse(url="/?logout=saml", status_code=302)
    redirect.delete_cookie(
        key="refresh_token",
        path="/auth",
        httponly=True,
        secure=True,
        samesite="lax",
    )

    return redirect


# ---------------------------------------------------------------------------
# Internal RBAC permission check (Phase 5C)
# ---------------------------------------------------------------------------


class CheckPermissionRequest(BaseModel):
    """POST /internal/check-permission request body."""

    user_id: uuid.UUID
    action: str
    resource: str


class CheckPermissionResponse(BaseModel):
    """POST /internal/check-permission response body."""

    allowed: bool
    reason: str
    matched_policy: str | None = None
    matched_role: str | None = None


@router.post("/internal/check-permission", response_model=CheckPermissionResponse)
async def check_permission(
    body: CheckPermissionRequest,
    request: Request,
) -> CheckPermissionResponse:
    """Internal endpoint for SMTP/IMAP services to check RBAC permissions.

    Used by smtp-inbound/outbound to check ``mail:send`` on
    ``mailbox:<from-address>``, and by imap to check ``mail:read``
    on ``mailbox:<address>``.

    This endpoint is NOT authenticated (internal network only).
    """
    from auth_service.rbac.engine import PolicyEngine

    engine = PolicyEngine(
        session_factory=request.app.state.session_factory,
        redis=request.app.state.redis,
    )

    decision = await engine.evaluate_detailed(
        user_id=body.user_id,
        action=body.action,
        resource=body.resource,
    )

    return CheckPermissionResponse(
        allowed=decision.allowed,
        reason=decision.reason,
        matched_policy=decision.matched_policy,
        matched_role=decision.matched_role,
    )
