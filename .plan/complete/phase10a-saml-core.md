# Phase 10A — SAML SP Core

> **Outcome:** The auth service supports SAML 2.0 SP-initiated login alongside existing Local and OIDC providers. A `SAMLProvider` class handles AuthnRequest generation, ACS (Assertion Consumer Service) callback processing, XML signature verification, and user provisioning. SP metadata is served as a public endpoint. The login page renders SAML provider buttons. User provisioning shares the same logic as OIDC (extracted to a common module).
> **Estimated duration:** 5–7 days
> **Prerequisites:** Phase 9E-01..02 complete (OIDC provider management pattern), auth service operational
> **Depends on:** None (foundational track)
> **Parallel with:** 10B and 10C can start after 10A-03 is stable
> **Blocks:** 10B (admin CRUD), 10C (enterprise features)

---

## Why This Track Exists

Enterprise customers using Okta, Azure AD/Entra ID, ADFS, or Shibboleth often require or strongly prefer SAML 2.0 over OIDC. While OIDC is technically sufficient for most IdPs, many enterprise IT departments have existing SAML infrastructure and policies that mandate SAML SP support. Without it, the mail server cannot integrate into these environments.

The existing auth architecture (Local + OIDC) is well-structured for extension:
- `ProviderType` enum already supports multiple variants
- `AuthProviderLink` model handles provider-specific user linking
- `OIDCProvider.provision_or_link()` contains reusable user creation logic
- The login page already renders dynamic provider buttons

Track 10A adds the SAML SP foundation that mirrors the OIDC pattern.

---

## Affected Files

### New Files
- `services/auth/src/auth_service/providers/saml.py` — `SAMLProvider` class
- `services/auth/src/auth_service/providers/provisioning.py` — shared user provisioning (extracted from OIDC)
- `libs/mail-common/src/mail_common/models/saml_provider.py` — `SamlProvider` DB model
- `libs/mail-common/src/mail_common/schemas/saml.py` — SAML provider Pydantic schemas

### Modified Files
- `libs/mail-common/src/mail_common/models/user.py` — add `SAML` to `ProviderType` enum
- `libs/mail-common/src/mail_common/models/__init__.py` — export `SamlProvider`
- `services/auth/src/auth_service/api.py` — add SAML route group (`/auth/saml/*`)
- `services/auth/src/auth_service/main.py` — load SAML providers on startup
- `services/auth/src/auth_service/providers/oidc.py` — extract `provision_or_link()` to shared module
- `services/auth/pyproject.toml` — add `python3-saml`, `xmlsec`, `lxml` dependencies
- `apps/dashboard/src/api/hooks/useAuth.ts` — add SAML provider types and hooks
- `apps/dashboard/src/i18n/locales/en.json` — SAML login labels
- `apps/dashboard/src/i18n/locales/ko.json` — SAML login labels
- `docker/auth/Dockerfile` — add `libxmlsec1-dev` system dependency

### Alembic Migration
- Add `SAML` to `provider_type` enum: `ALTER TYPE provider_type ADD VALUE 'saml'`
- Create `saml_providers` table

---

## 10A-01: Extend ProviderType Enum + Create SamlProvider Model

Add the SAML provider type and database model.

- [ ] Add `SAML = "saml"` to `ProviderType` enum in `libs/mail-common/src/mail_common/models/user.py`
- [ ] Create `SamlProvider` model in `libs/mail-common/src/mail_common/models/saml_provider.py`:
  ```python
  class SamlProvider(Base, TimestampMixin):
      __tablename__ = "saml_providers"

      id: Mapped[uuid.UUID]  # PK
      name: Mapped[str]  # unique slug, e.g. "okta", "azure-ad"
      display_name: Mapped[str]  # human label, e.g. "Okta SSO"
      icon: Mapped[str | None]  # icon identifier for login page

      # IdP configuration
      idp_entity_id: Mapped[str]  # IdP entity ID
      idp_sso_url: Mapped[str]  # IdP SSO URL (HTTP-Redirect or HTTP-POST)
      idp_slo_url: Mapped[str | None]  # IdP SLO URL (optional, Track 10C)
      idp_x509_cert: Mapped[str]  # IdP signing certificate (PEM, no headers)
      idp_x509_cert_multi: Mapped[str | None]  # JSON array of additional certs (rotation, 10C)

      # SP configuration
      sp_entity_id: Mapped[str]  # SP entity ID (our metadata URL)
      sp_private_key_encrypted: Mapped[str | None]  # Fernet-encrypted SP signing key
      sp_x509_cert: Mapped[str | None]  # SP signing certificate (PEM)

      # Behavior
      name_id_format: Mapped[str]  # default: emailAddress
      attribute_mapping: Mapped[dict]  # JSON: {"email": "...", "display_name": "...", "groups": "..."}
      sign_requests: Mapped[bool]  # default: True
      want_assertions_signed: Mapped[bool]  # default: True
      want_assertions_encrypted: Mapped[bool]  # default: False (10C)
      allowed_clock_drift: Mapped[int]  # seconds, default: 120
      auto_create_user: Mapped[bool]  # default: True

      # Status
      is_active: Mapped[bool]  # default: True
  ```
- [ ] Create Pydantic schemas in `libs/mail-common/src/mail_common/schemas/saml.py`:
  - `SamlProviderCreate` — all required fields for creating a provider
  - `SamlProviderUpdate` — partial update (all fields optional)
  - `SamlProviderResponse` — response with `sp_private_key_encrypted` excluded
  - `SamlProviderPublicInfo` — minimal info for login page (name, display_name, icon)
- [ ] Create Alembic migration:
  - `ALTER TYPE provider_type ADD VALUE 'saml'`
  - `CREATE TABLE saml_providers (...)`
- [ ] Export `SamlProvider` from `libs/mail-common/src/mail_common/models/__init__.py`

### Pass Criteria
- Migration applies cleanly on existing database with `provider_type` enum already containing `local` and `oidc`
- `SamlProvider` model accepts all fields and persists correctly
- `AuthProviderLink` can be created with `provider_type=ProviderType.SAML`
- Schema validation rejects invalid `name_id_format` values

---

## 10A-02: Add python3-saml Dependencies

Add the SAML library and its system dependencies.

- [ ] Add to `services/auth/pyproject.toml`:
  ```toml
  [project]
  dependencies = [
      # ... existing ...
      "python3-saml>=1.16.0,<2.0.0",
      "lxml>=5.0.0",
  ]
  ```
  Note: `xmlsec` is a transitive dependency of `python3-saml` and requires `libxmlsec1-dev` at the system level.
- [ ] Update auth service Dockerfile to install system dependencies:
  ```dockerfile
  # For python3-saml XML signature verification
  RUN apt-get update && apt-get install -y --no-install-recommends \
      libxmlsec1-dev \
      libxmlsec1-openssl \
      pkg-config \
      && rm -rf /var/lib/apt/lists/*
  ```
  For Alpine-based images: `apk add xmlsec-dev xmlsec`
- [ ] Verify `python3-saml` imports work in the auth service container
- [ ] Add XXE prevention configuration for `lxml`:
  ```python
  from lxml import etree
  # Ensure defusedxml-style parsing
  parser = etree.XMLParser(resolve_entities=False, no_network=True)
  ```

### Pass Criteria
- `import onelogin.saml2` succeeds in the auth service
- Docker build completes without errors
- `xmlsec` signature verification works (test with a sample signed XML)

---

## 10A-03: Implement SAMLProvider Class

Create the core SAML SP implementation using python3-saml.

- [ ] Create `services/auth/src/auth_service/providers/saml.py` with `SAMLProvider` class:
  ```python
  class SAMLProvider:
      def __init__(self, config: SamlProviderConfig, redis: aioredis.Redis) -> None:
          ...

      def _build_saml_settings(self, request_data: dict) -> dict:
          """Build python3-saml settings dict from DB config."""
          ...

      async def get_login_url(self, request_data: dict, relay_state: str | None = None) -> str:
          """Generate AuthnRequest and return the IdP redirect URL."""
          ...

      async def handle_acs(
          self, request_data: dict, post_data: dict, session: AsyncSession,
          jwt_private_key: str, jwt_config: dict,
      ) -> tuple[User, str]:
          """Process ACS POST callback: validate assertion, provision user, issue JWT."""
          ...

      def get_metadata(self, request_data: dict) -> tuple[str, list[str]]:
          """Generate SP metadata XML."""
          ...
  ```
- [ ] `_build_saml_settings()` constructs the python3-saml settings dict:
  ```python
  {
      "strict": True,
      "debug": False,
      "sp": {
          "entityId": sp_entity_id,
          "assertionConsumerService": {"url": acs_url, "binding": "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"},
          "singleLogoutService": {"url": slo_url, "binding": "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"},
          "NameIDFormat": name_id_format,
          "x509cert": sp_cert,
          "privateKey": sp_private_key,
      },
      "idp": {
          "entityId": idp_entity_id,
          "singleSignOnService": {"url": idp_sso_url, "binding": "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"},
          "singleLogoutService": {"url": idp_slo_url, "binding": "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"},
          "x509cert": idp_x509_cert,
      },
      "security": {
          "authnRequestsSigned": sign_requests,
          "wantAssertionsSigned": want_assertions_signed,
          "wantAssertionsEncrypted": want_assertions_encrypted,
          "allowedClockDrift": allowed_clock_drift,
          "wantNameId": True,
          "wantNameIdEncrypted": False,
          "requestedAuthnContext": False,
      },
  }
  ```
- [ ] `get_login_url()`:
  - Creates `OneLogin_Saml2_Auth` instance
  - Calls `auth.login(return_to=relay_state)` to generate AuthnRequest
  - Stores `request_id` in Redis with 5-minute TTL (for InResponseTo validation)
  - Returns the redirect URL
- [ ] `handle_acs()`:
  - Creates `OneLogin_Saml2_Auth` instance with POST data
  - Calls `auth.process_response()`
  - Validates: no errors, assertion signed (if required), audience restriction, time validity
  - Validates `InResponseTo` against stored request_id in Redis (one-time use)
  - Extracts NameID and attributes using `attribute_mapping`
  - Calls shared `provision_or_link()` (from 10A-04)
  - Issues JWT + refresh token
  - Returns `(User, access_token)`
- [ ] `get_metadata()`:
  - Creates `OneLogin_Saml2_Settings` instance
  - Returns `(metadata_xml, errors)` via `settings.get_sp_metadata()` and `settings.validate_metadata()`
- [ ] SP signing key decryption using Fernet (same pattern as DKIM):
  ```python
  def _decrypt_sp_key(encrypted_pem: str) -> str:
      fernet = _get_fernet()  # reuse from dkim.py or extract to shared util
      return fernet.decrypt(encrypted_pem.encode()).decode()
  ```

### Pass Criteria
- `SAMLProvider` instantiates from a `SamlProvider` DB record
- `get_login_url()` returns a valid redirect URL with AuthnRequest
- `handle_acs()` processes a valid SAML response and returns a user + JWT
- `handle_acs()` rejects unsigned assertions when `want_assertions_signed=True`
- `handle_acs()` rejects expired assertions
- `handle_acs()` rejects assertions with wrong audience
- `handle_acs()` rejects replayed assertions (InResponseTo already consumed)
- `get_metadata()` returns valid SAML 2.0 SP metadata XML

---

## 10A-04: Extract Shared User Provisioning

Extract the user provisioning logic from `OIDCProvider` into a shared module used by both OIDC and SAML.

- [ ] Create `services/auth/src/auth_service/providers/provisioning.py`:
  ```python
  async def provision_or_link(
      *,
      email: str,
      name: str,
      provider_type: ProviderType,
      provider_name: str,
      provider_user_id: str,
      email_verified: bool,
      session: AsyncSession,
  ) -> User:
      """Provision a new user or link to an existing one.

      Logic:
      1. Check auth_provider_links for existing link → return user.
      2. Check users for matching primary_email:
         - Found + email_verified=True → auto-link.
         - Found + email_verified=False → reject.
      3. No match → create User + Domain + Mailbox + IMAP folders + mailbox_user role.
      """
  ```
- [ ] Move the implementation from `OIDCProvider.provision_or_link()` to the shared function
- [ ] Update `OIDCProvider.handle_callback()` to call the shared function:
  ```python
  from auth_service.providers.provisioning import provision_or_link
  user = await provision_or_link(
      email=email, name=name,
      provider_type=ProviderType.OIDC,
      provider_name=self.name,
      provider_user_id=str(provider_user_id),
      email_verified=email_verified,
      session=session,
  )
  ```
- [ ] Update `SAMLProvider.handle_acs()` to call the same shared function with `provider_type=ProviderType.SAML`
- [ ] Ensure the shared function handles the `auto_create_user` flag:
  - If `auto_create_user=False` and no existing user/link → raise `ValueError("User auto-creation disabled for this provider")`
- [ ] Verify all existing OIDC tests still pass after the extraction

### Pass Criteria
- `provision_or_link()` creates a new user with mailbox + IMAP folders + `mailbox_user` role
- `provision_or_link()` auto-links to existing user when email matches and `email_verified=True`
- `provision_or_link()` rejects auto-link when `email_verified=False`
- `provision_or_link()` returns existing user when `AuthProviderLink` already exists
- `provision_or_link()` respects `auto_create_user=False`
- OIDC login flow still works after extraction (no regression)

---

## 10A-05: Add SAML Auth Routes

Wire the SAML endpoints into the auth service API.

- [ ] Add SAML routes to `services/auth/src/auth_service/api.py`:
  - `GET /auth/saml/providers` — list active SAML providers (public, no auth):
    ```python
    @router.get("/auth/saml/providers", response_model=list[SamlProviderPublicInfo])
    async def list_saml_providers(request: Request) -> list[SamlProviderPublicInfo]:
        ...
    ```
  - `GET /auth/saml/{provider}/login` — start SP-initiated login:
    - Load `SamlProvider` from DB by name
    - Instantiate `SAMLProvider`
    - Call `get_login_url()` with `relay_state` (optional, for post-login redirect)
    - Return `RedirectResponse` to the IdP SSO URL
  - `POST /auth/saml/{provider}/acs` — Assertion Consumer Service:
    - Receives form POST from IdP (SAMLResponse + RelayState)
    - Load `SamlProvider` from DB by name
    - Instantiate `SAMLProvider`
    - Call `handle_acs()` with POST data
    - On success: set refresh cookie and complete authentication using the same browser-token
      handoff model as existing Local/OIDC login flows
    - On error: redirect to login page with error info
  - `GET /auth/saml/{provider}/metadata` — SP metadata (public, no auth):
    - Load `SamlProvider` from DB by name
    - Call `get_metadata()`
    - Return XML response with `Content-Type: application/xml`
- [ ] Build `request_data` dict for python3-saml from FastAPI request:
  ```python
  def _build_request_data(request: Request) -> dict:
      return {
          "https": "on" if request.url.scheme == "https" else "off",
          "http_host": request.headers.get("host", ""),
          "script_name": request.url.path,
          "get_data": dict(request.query_params),
          "post_data": {},  # filled for ACS
      }
  ```
- [ ] Add helper `_get_saml_provider()` (mirrors `_get_oidc_provider()`):
  ```python
  async def _get_saml_provider(provider_name: str, request: Request) -> SAMLProvider:
      async with request.app.state.session_factory() as session:
          stmt = select(SamlProvider).where(
              SamlProvider.name == provider_name,
              SamlProvider.is_active.is_(True),
          )
          result = await session.execute(stmt)
          db_provider = result.scalar_one_or_none()
      if db_provider is None:
          raise HTTPException(404, f"SAML provider '{provider_name}' not configured")
      return SAMLProvider(db_provider, request.app.state.redis)
  ```

### Pass Criteria
- `GET /auth/saml/providers` returns active SAML providers (name, display_name, icon)
- `GET /auth/saml/{provider}/login` redirects to IdP SSO URL with valid AuthnRequest
- `POST /auth/saml/{provider}/acs` processes valid assertion → JWT + redirect to dashboard
- `POST /auth/saml/{provider}/acs` with invalid assertion → redirect to login with error
- `GET /auth/saml/{provider}/metadata` returns valid XML with correct ACS URL and entity ID
- Unknown provider name → 404

Token handoff rule:
- SAML must not invent a parallel client auth model. Final browser authentication must use the same
  access-token-in-memory plus httpOnly refresh-cookie pattern already used by the dashboard.
- If a callback page or one-time exchange token is needed, it should be shared with other SSO flows
  rather than introducing a SAML-only fragment token contract.

---

## 10A-06: Load SAML Providers on Startup

Ensure the auth service loads SAML provider configurations from the database on startup.

- [ ] Update `main.py` lifespan to load SAML providers:
  ```python
  # After RBAC seed and config seed...
  async with session_factory() as session:
      stmt = select(SamlProvider).where(SamlProvider.is_active.is_(True))
      result = await session.execute(stmt)
      saml_providers = list(result.scalars().all())
      app.state.saml_providers = saml_providers
      logger.info("Loaded %d active SAML providers", len(saml_providers))
  ```
- [ ] Add Kafka `config.changes` consumer for SAML provider updates (mirrors OIDC pattern from 9E-02):
  - On event type `saml.provider.changed` → reload SAML providers from DB
  - Update `app.state.saml_providers` in-place
- [ ] Update `list_saml_providers()` endpoint to read from `app.state.saml_providers` for fast listing (avoid DB query per request)
- [ ] Ensure `_get_saml_provider()` falls back to DB query if `app.state` cache is stale

### Pass Criteria
- Auth service startup loads all active SAML providers from DB
- `GET /auth/saml/providers` returns providers without a DB query (from app state)
- Kafka `saml.provider.changed` event triggers provider reload
- New provider created via admin API → appears in provider listing within 10 seconds

---

## 10A-07: Add SAML Buttons to Login Page

Render SAML provider buttons on the dashboard login page alongside OIDC buttons.

- [ ] Update `apps/dashboard/src/api/hooks/useAuth.ts`:
  - Add `SamlProviderInfo` interface (mirrors `OIDCProviderInfo`):
    ```typescript
    export interface SamlProviderInfo {
      name: string;
      display_name: string;
      icon: string | null;
    }
    ```
  - Add `useSamlProviders()` hook:
    ```typescript
    export function useSamlProviders() {
      return useQuery<SamlProviderInfo[]>({
        queryKey: ["samlProviders"],
        queryFn: async () => {
          const { data } = await axios.get<SamlProviderInfo[]>("/auth/saml/providers");
          return data;
        },
        staleTime: 5 * 60 * 1000,
        retry: false,
      });
    }
    ```
  - Add `useSamlLogin()` hook:
    ```typescript
    export function useSamlLogin() {
      return useMutation({
        mutationFn: async (providerName: string) => {
          // SAML login is a full-page redirect (not API call + redirect)
          window.location.href = `/auth/saml/${providerName}/login`;
        },
      });
    }
    ```
- [ ] Update login page to render SAML buttons:
  - Fetch both OIDC and SAML providers
  - Render in a unified "SSO Login" section with provider-specific icons
  - SAML buttons trigger `useSamlLogin()` (full-page redirect to SP login endpoint)
  - OIDC buttons continue using `useOidcLogin()` (API call → redirect)
- [ ] Add i18n keys:
  - `en.json`: `"auth.saml.login": "Sign in with {{provider}}"`, `"auth.saml.providers": "SAML Providers"`
  - `ko.json`: `"auth.saml.login": "{{provider}}(으)로 로그인"`, `"auth.saml.providers": "SAML 제공자"`
- [ ] Handle SAML callback errors in the login page:
  - SAML ACS redirects to `/?error=saml_error&provider=...&message=...` on failure
  - Reuse existing `extractOidcError()` pattern, generalize to `extractSsoError()`

### Pass Criteria
- Login page shows SAML provider buttons when SAML providers are configured
- Login page shows no SAML section when no SAML providers exist
- Clicking a SAML button redirects to `/auth/saml/{provider}/login`
- SAML callback error displays on the login page
- Labels render in both `ko` and `en`

---

## Tests

| ID | Type | Target | Assertion |
|----|------|--------|-----------|
| 10A-T01 | unit | ProviderType | `ProviderType.SAML` exists with value `"saml"` |
| 10A-T02 | unit | SamlProvider model | all fields persist and return correctly |
| 10A-T03 | unit | SamlProvider model | `name` uniqueness constraint enforced |
| 10A-T04 | unit | AuthProviderLink | link with `provider_type=SAML` persists |
| 10A-T05 | unit | SAMLProvider | `_build_saml_settings()` produces valid python3-saml settings dict |
| 10A-T06 | unit | SAMLProvider | `get_login_url()` returns URL containing AuthnRequest |
| 10A-T07 | unit | SAMLProvider | `get_login_url()` stores request_id in Redis with TTL |
| 10A-T08 | unit | SAMLProvider | `handle_acs()` with valid signed assertion → returns user + JWT |
| 10A-T09 | unit | SAMLProvider | `handle_acs()` rejects unsigned assertion when `want_assertions_signed=True` |
| 10A-T10 | unit | SAMLProvider | `handle_acs()` rejects expired assertion (NotOnOrAfter) |
| 10A-T11 | unit | SAMLProvider | `handle_acs()` rejects wrong audience (SP entity ID mismatch) |
| 10A-T12 | unit | SAMLProvider | `handle_acs()` rejects replayed assertion (InResponseTo already consumed) |
| 10A-T13 | unit | SAMLProvider | `handle_acs()` respects `allowed_clock_drift` for time validation |
| 10A-T14 | unit | SAMLProvider | `get_metadata()` returns valid XML with ACS URL and entity ID |
| 10A-T15 | unit | provisioning | `provision_or_link()` creates new user with mailbox + IMAP folders + role |
| 10A-T16 | unit | provisioning | `provision_or_link()` auto-links existing user when email verified |
| 10A-T17 | unit | provisioning | `provision_or_link()` rejects auto-link when email not verified |
| 10A-T18 | unit | provisioning | `provision_or_link()` returns existing user when link exists |
| 10A-T19 | unit | provisioning | `provision_or_link()` rejects when `auto_create_user=False` and no existing user |
| 10A-T20 | unit | API | `GET /auth/saml/providers` returns active providers |
| 10A-T21 | unit | API | `GET /auth/saml/{provider}/metadata` returns valid XML |
| 10A-T22 | unit | API | unknown SAML provider → 404 |
| 10A-T23 | unit | Login page | SAML buttons render when providers configured |
| 10A-T24 | unit | i18n | SAML login labels render in ko and en |
| 10A-T25 | integ | Full flow | SP-initiated login → IdP redirect → ACS callback → JWT issued → dashboard redirect |

---

## Acceptance Criteria

- [ ] `ProviderType.SAML` exists and Alembic migration applies cleanly
- [ ] `saml_providers` table stores provider configurations
- [ ] `python3-saml` imports work in the auth service container
- [ ] `SAMLProvider` class handles AuthnRequest generation and ACS processing
- [ ] SP metadata endpoint returns valid SAML 2.0 XML
- [ ] ACS endpoint validates: XML signature, audience, time, InResponseTo
- [ ] ACS endpoint rejects: unsigned assertions, expired assertions, wrong audience, replayed assertions
- [ ] User provisioning is shared between OIDC and SAML (no duplication)
- [ ] `auto_create_user=False` prevents new user creation
- [ ] SAML providers load from DB on startup
- [ ] Kafka `saml.provider.changed` triggers runtime reload
- [ ] Login page renders SAML buttons alongside OIDC buttons
- [ ] SAML callback errors display on the login page
- [ ] OIDC login flow has no regressions after provisioning extraction
- [ ] All 25 tests pass
