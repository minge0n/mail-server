# Phase 9E — OIDC Provider Management + Alias Removal

> **Outcome:** Admins can create, update, deactivate, and test OIDC providers from the dashboard. Provider configuration changes reach the auth runtime without restart. Email alias functionality is fully removed — UI, API, delivery paths, RBAC seed data, model references, i18n keys, and tests. Recipient resolution order becomes: direct mailbox → postmaster/abuse routing → catch-all → no route.
> **Estimated duration:** 3–4 days
> **Prerequisites:** Phase 8 complete (auth service with OIDC support, alias CRUD, dashboard)
> **Depends on:** 9E-01..02 (OIDC) can start immediately; 9E-03..05 (alias removal) depends on 9B, 9C, 9D-01, 9D-02
> **Parallel with:** 9E-01..02 parallel with all other tracks; 9E-03..05 is the final sequenced work

---

## Why This Track Exists

Two independent concerns are grouped here because they share a common trait: they are cleanup and completion work that can be sequenced after the structural tracks (9A–9D) land.

### OIDC Provider Management (9E-01..02)

The auth service already supports generic OIDC login flows, but provider configuration is seeded via `config.seed.yaml` and the `auth.oidc_providers` server config entry. There is no admin UI to create, update, or deactivate providers. Operators must edit the database or seed file directly. This is unacceptable for a product that manages settings via the dashboard (AGENTS.md rule: "Config via Dashboard").

### Alias Removal (9E-03..05)

Decision P9-D4 mandates alias removal. Aliases are currently wired into:

- **Admin API:** `services/api/src/admin_api/routes/aliases.py` (full CRUD + resolve endpoint)
- **Dashboard:** `apps/dashboard/src/pages/aliases.tsx`, `apps/dashboard/src/api/hooks/useAliases.ts`, navigation items, i18n keys
- **RBAC seed:** `AliasManagement` policy, `aliases:*` actions in `ReadOnly` policy, `domain_admin` role includes `AliasManagement`
- **Inbound recipient resolution:** `services/smtp-inbound/src/smtp_inbound/recipient.py` — alias chain resolution (step 2)
- **Filter delivery:** `services/filter/src/filter_service/delivery.py` — alias lookup in `_resolve_mailbox()` (step 3)
- **Models:** `EmailAlias` class in `libs/mail-common/src/mail_common/models/user.py`, `Mailbox.aliases` relationship, `Mailbox.max_aliases` column
- **User detail API:** user responses include alias counts/references
- **Schemas:** `AliasResponse` in `libs/mail-common/src/mail_common/schemas/user.py`

Alias removal is sequenced last because it touches delivery paths. The replacement routing (direct mailbox + postmaster/abuse + catch-all) must be validated first (9D-01, 9D-02).

### Migration Requirement

Alias removal is a destructive product change, not a simple code cleanup. Before any destructive
database migration or route removal is applied, implementation must include an operator-visible
migration flow with explicit sign-off.

Minimum migration requirements:
- Inventory all active aliases before removal and expose/export the inventory for admins.
- Provide a migration report that classifies each alias as one of:
  - replaced by an existing mailbox address,
  - replaceable by a new shared mailbox,
  - replaceable by catch-all or explicit domain routing,
  - no automatic replacement.
- Require an explicit admin confirmation gate before dropping alias data.
- Preserve a rollback artifact (export or snapshot) before dropping the `email_aliases` table.
- Perform deterministic recipient-cache invalidation during cutover; TTL-only expiry is not sufficient as the primary migration mechanism.

---

## Affected Files

### OIDC Provider Management

#### New Files
- `services/api/src/admin_api/routes/oidc_providers.py` — admin OIDC provider CRUD endpoints
- `libs/mail-common/src/mail_common/schemas/oidc.py` — OIDC provider request/response schemas
- `apps/dashboard/src/pages/admin/identity/OidcProviders.tsx` — OIDC provider management page
- `apps/dashboard/src/api/hooks/useOidcProviders.ts` — admin OIDC provider TanStack Query hooks

#### Modified Files
- `services/api/src/admin_api/main.py` — register OIDC provider router
- `services/auth/src/auth_service/api.py` — runtime provider reload endpoint or mechanism
- `apps/dashboard/src/i18n/locales/en.json` — OIDC provider management labels
- `apps/dashboard/src/i18n/locales/ko.json` — OIDC provider management labels

### Alias Removal

#### Files to Delete
- `services/api/src/admin_api/routes/aliases.py`
- `apps/dashboard/src/pages/aliases.tsx`
- `apps/dashboard/src/api/hooks/useAliases.ts`

#### Files to Modify
- `services/api/src/admin_api/main.py` — remove alias router registration
- `services/smtp-inbound/src/smtp_inbound/recipient.py` — remove alias chain resolution
- `services/filter/src/filter_service/delivery.py` — remove alias lookup from `_resolve_mailbox()`
- `libs/mail-common/src/mail_common/models/user.py` — remove `EmailAlias` class
- `libs/mail-common/src/mail_common/models/mailbox.py` — remove `aliases` relationship, remove `max_aliases` column
- `libs/mail-common/src/mail_common/models/__init__.py` — remove `EmailAlias` export
- `libs/mail-common/src/mail_common/schemas/user.py` — remove `AliasResponse` schema
- `services/auth/src/auth_service/bootstrap.py` — remove `AliasManagement` policy, remove `aliases:*` from `ReadOnly` and `domain_admin`
- `services/api/src/admin_api/routes/users.py` — remove alias references from user detail responses
- `apps/dashboard/src/app.tsx` — remove alias route
- `apps/dashboard/src/components/layout.tsx` — remove alias navigation item (if not already removed by 9B)
- `apps/dashboard/src/i18n/locales/en.json` — remove alias-related keys
- `apps/dashboard/src/i18n/locales/ko.json` — remove alias-related keys
- `config.seed.yaml` — remove alias-related seed entries (if any)

#### Alembic Migration
- New migration to drop `email_aliases` table and remove `max_aliases` column from `mailboxes`

---

## 9E-01: Add Admin OIDC Provider CRUD API

Create admin endpoints for managing OIDC provider configurations.

- [ ] Create `services/api/src/admin_api/routes/oidc_providers.py` with endpoints:
  - `GET /oidc-providers` — list all configured providers
    - Response: list of providers with `id`, `name`, `display_name`, `issuer_url`, `client_id`, `is_active`, `created_at`, `updated_at`
    - `client_secret` is NEVER returned (masked as `"***"`)
  - `POST /oidc-providers` — create a new provider
    - Request body:
      ```json
      {
        "name": "google",
        "display_name": "Google",
        "issuer_url": "https://accounts.google.com",
        "client_id": "xxx.apps.googleusercontent.com",
        "client_secret": "GOCSPX-xxx",
        "scopes": ["openid", "email", "profile"],
        "icon": "google",
        "auto_create_user": true
      }
      ```
    - Validates `issuer_url` by fetching `/.well-known/openid-configuration` (discovery test)
    - Stores `client_secret` encrypted (reuse Fernet pattern from DKIM key encryption)
    - Returns created provider (secret masked)
  - `PATCH /oidc-providers/{id}` — update provider fields
    - Partial update: only provided fields are changed
    - `client_secret` can be updated (re-encrypted) or left unchanged if not provided
  - `DELETE /oidc-providers/{id}` — deactivate provider (soft delete: `is_active=False`)
  - `POST /oidc-providers/{id}/test-discovery` — test OIDC discovery for an existing provider
    - Fetches `/.well-known/openid-configuration` and returns parsed endpoints
    - Does not modify the provider
- [ ] Create Pydantic schemas in `libs/mail-common/src/mail_common/schemas/oidc.py`:
  - `OidcProviderCreate`, `OidcProviderUpdate`, `OidcProviderResponse`, `OidcDiscoveryResult`
- [ ] Store provider configurations in a new `oidc_providers` table (or extend `server_config` — prefer dedicated table for structured data):
  ```
  OidcProvider:
    id: UUID
    name: str (unique, slug-like, e.g. "google", "keycloak-corp")
    display_name: str
    issuer_url: str
    client_id: str
    client_secret_encrypted: str (Fernet)
    scopes: list[str] (JSON)
    icon: str | None
    auto_create_user: bool (default true)
    is_active: bool
    created_at, updated_at
  ```
- [ ] Create model in `libs/mail-common/src/mail_common/models/oidc_provider.py`
- [ ] Create Alembic migration for the new table
- [ ] Register router in `admin_api/main.py`
- [ ] All endpoints require `require_dashboard_access` (admin-only)

### Pass Criteria
- `POST /oidc-providers` with valid Google issuer URL → provider created, discovery succeeds
- `POST /oidc-providers` with invalid issuer URL → 422 with discovery failure message
- `GET /oidc-providers` returns list with `client_secret` masked
- `PATCH /oidc-providers/{id}` updates display name without changing secret
- `DELETE /oidc-providers/{id}` sets `is_active=False`
- `POST /oidc-providers/{id}/test-discovery` returns parsed OIDC endpoints

---

## 9E-02: Ensure Auth Runtime Loads Provider Configuration

Ensure that OIDC provider changes made via the admin API are reflected in the auth service's runtime behavior without requiring a restart.

- [ ] **Audit current provider loading:** The auth service currently reads `auth.oidc_providers` from `server_config` at startup. Changes to this config entry may not reach `app.state` or the OIDC handler registry.
- [ ] **Implement runtime reload mechanism** (choose one):
  - **Option A (Kafka):** On provider create/update/delete, publish to `config.changes` topic with type `oidc.provider.changed`. Auth service consumer reloads provider registry from DB.
  - **Option B (Polling):** Auth service periodically polls the `oidc_providers` table (e.g., every 60s) and refreshes its in-memory provider map.
  - **Recommended:** Option A (consistent with existing config change propagation pattern)
- [ ] **Update auth OIDC handler** to read from the `oidc_providers` table instead of (or in addition to) `server_config`:
  - On startup: load all active providers from `oidc_providers` table
  - On `config.changes` event: reload provider registry
  - Provider registry maps `name → { issuer_url, client_id, decrypted_client_secret, scopes, ... }`
- [ ] **Update login provider listing** (`GET /auth/oauth/providers`) to read from the provider registry (which now reflects DB state)
- [ ] **Ensure client secret decryption** works at runtime (Fernet key must be available to auth service)

### Pass Criteria
- Create a new OIDC provider via admin API → within 10 seconds, `GET /auth/oauth/providers` includes the new provider
- Deactivate a provider via admin API → provider disappears from login listing
- Update a provider's `display_name` → change reflected in login listing
- Auth service restart → all active providers loaded from DB

---

## 9E-03: Remove Alias UI and API Surfaces

Remove all alias-related frontend and API code. This is sequenced after 9B/9C/9D to ensure no remaining UI depends on aliases.

- [ ] **Delete files:**
  - `services/api/src/admin_api/routes/aliases.py`
  - `apps/dashboard/src/pages/aliases.tsx`
  - `apps/dashboard/src/api/hooks/useAliases.ts`
- [ ] **Remove alias router registration** from `services/api/src/admin_api/main.py`:
  - Remove `from admin_api.routes.aliases import router as aliases_router, mailbox_aliases_router`
  - Remove `app.include_router(aliases_router)` and `app.include_router(mailbox_aliases_router)`
- [ ] **Remove alias route** from `apps/dashboard/src/app.tsx`
- [ ] **Remove alias navigation item** from admin navigation (if not already removed by 9B-07)
- [ ] **Remove alias-related i18n keys** from `en.json` and `ko.json`:
  - `aliases.*` namespace
  - Any references to aliases in `nav.*`, `common.*`, etc.
- [ ] **Remove alias references from user detail API** in `services/api/src/admin_api/routes/users.py`:
  - Remove alias count or alias list from user detail response
- [ ] **Remove `AliasResponse` schema** from `libs/mail-common/src/mail_common/schemas/user.py`
- [ ] **Mark historical alias behaviors as superseded** in the relevant pre-Phase-9 documents or add deprecation notes where those docs are retained for history

### Pass Criteria
- No alias-related routes are registered in the API
- No alias pages, hooks, or navigation items exist in the dashboard
- No alias-related i18n keys remain
- API user detail response does not reference aliases
- Application compiles and starts without alias-related imports

---

## 9E-04: Remove Alias-Based Resolution from Delivery Paths

Remove alias lookup from inbound recipient resolution and filter delivery. The routing order becomes: direct mailbox → postmaster/abuse routing (9D-03) → catch-all → no route.

- [ ] **Modify `resolve_recipient()`** in `services/smtp-inbound/src/smtp_inbound/recipient.py`:
  - Remove step 2 (alias chain resolution): delete the call to `_resolve_alias_chain()`
  - Remove the `_resolve_alias_chain()` function entirely
  - Remove `MAX_ALIAS_DEPTH` constant
  - Remove `from mail_common.models.user import EmailAlias` import
  - Final resolution order:
    1. Direct mailbox address match
    2. Postmaster/abuse routing (added by 9D-03)
    3. Domain catch-all
    4. No route → return `None`
- [ ] **Modify `_resolve_mailbox()`** in `services/filter/src/filter_service/delivery.py`:
  - Remove step 3 (alias lookup): delete the `EmailAlias` query block
  - Remove `from mail_common.models.user import EmailAlias` import
  - Final resolution order:
    1. By mailbox_id (preferred)
    2. By address (exact match)
    3. Return `None` (catch-all is handled upstream by smtp-inbound)
- [ ] **Invalidate recipient cache** entries that may contain alias-resolved results:
  - Add a mandatory one-time cache invalidation for alias-derived recipient cache keys during cutover
  - TTL expiry is only a secondary safety net, not the migration strategy

### Pass Criteria
- Inbound mail to a direct mailbox address → delivered (unchanged)
- Inbound mail to `postmaster@domain` with routing configured → delivered to configured mailbox
- Inbound mail to unknown address with catch-all → delivered to catch-all mailbox
- Inbound mail to unknown address without catch-all → no route (SMTP 550)
- No alias-related code remains in recipient resolution or delivery paths
- Former alias addresses that are not mailboxes → no route (expected behavior after alias removal)

---

## 9E-05: Remove Alias Model, RBAC References, and Database Table

Final cleanup: remove the `EmailAlias` model, RBAC seed references, and the database table.

- [ ] **Remove `EmailAlias` class** from `libs/mail-common/src/mail_common/models/user.py`
- [ ] **Remove `aliases` relationship** from `Mailbox` model in `libs/mail-common/src/mail_common/models/mailbox.py`
- [ ] **Remove `max_aliases` column** from `Mailbox` model
- [ ] **Remove `EmailAlias` export** from `libs/mail-common/src/mail_common/models/__init__.py`
- [ ] **Update RBAC seed data** in `services/auth/src/auth_service/bootstrap.py`:
  - Remove `AliasManagement` policy from `BUILTIN_POLICIES`
  - Remove `"AliasManagement"` from `domain_admin` role's policy list in `BUILTIN_ROLES`
  - Remove `"aliases:read"` and `"aliases:list"` from `ReadOnly` policy's actions
- [ ] **Create Alembic migration:**
  - Drop `email_aliases` table
  - Drop `max_aliases` column from `mailboxes` table
  - Note: this migration is destructive. Include a mandatory data preservation/export step before drop
- [ ] **Update `config.seed.yaml`** if it contains alias-related entries
- [ ] **Clean up tests:**
  - Remove alias-specific test files
  - Update integration tests that create aliases as part of setup
  - Ensure no test imports `EmailAlias` or alias-related schemas

### Pass Criteria
- `EmailAlias` class does not exist in the codebase
- `Mailbox` model has no `aliases` relationship or `max_aliases` column
- RBAC seed data contains no alias-related policies or actions
- Alembic migration drops `email_aliases` table cleanly
- Alias inventory/export and explicit admin sign-off occur before destructive cleanup
- `grep -r "EmailAlias\|email_aliases\|alias_address\|max_aliases\|AliasManagement\|aliases:" --include="*.py" --include="*.ts" --include="*.json"` returns zero results (excluding migration files and this plan)
- All existing tests pass after cleanup

---

## Tests

| ID | Type | Target | Assertion |
|----|------|--------|-----------|
| 9E-T01 | unit | OIDC API | `POST /oidc-providers` with valid issuer → provider created |
| 9E-T02 | unit | OIDC API | `POST /oidc-providers` with invalid issuer → 422 |
| 9E-T03 | unit | OIDC API | `GET /oidc-providers` returns list with `client_secret` masked |
| 9E-T04 | unit | OIDC API | `PATCH /oidc-providers/{id}` updates display name |
| 9E-T05 | unit | OIDC API | `DELETE /oidc-providers/{id}` sets `is_active=False` |
| 9E-T06 | unit | OIDC API | `POST /oidc-providers/{id}/test-discovery` returns parsed endpoints |
| 9E-T07 | unit | OIDC schema | `client_secret` field excluded from response serialization |
| 9E-T08 | integ | Auth runtime | new provider created → appears in `GET /auth/oauth/providers` within 10s |
| 9E-T09 | integ | Auth runtime | provider deactivated → disappears from login listing |
| 9E-T10 | integ | Auth runtime | auth service restart → all active providers loaded from DB |
| 9E-T11 | unit | Alias removal | no alias routes registered in API app |
| 9E-T12 | unit | Alias removal | no alias navigation items in dashboard |
| 9E-T13 | unit | Recipient | alias chain resolution function does not exist |
| 9E-T14 | unit | Recipient | `resolve_recipient()` does not import `EmailAlias` |
| 9E-T15 | unit | Delivery | `_resolve_mailbox()` does not import `EmailAlias` |
| 9E-T16 | unit | Recipient | direct mailbox → delivered |
| 9E-T17 | unit | Recipient | unknown address with catch-all → catch-all mailbox |
| 9E-T18 | unit | Recipient | unknown address without catch-all → None |
| 9E-T19 | unit | RBAC seed | `AliasManagement` policy does not exist in seed data |
| 9E-T20 | unit | RBAC seed | `ReadOnly` policy does not contain `aliases:read` or `aliases:list` |
| 9E-T21 | unit | Model | `EmailAlias` class does not exist in models |
| 9E-T22 | unit | Model | `Mailbox` model has no `aliases` relationship |
| 9E-T23 | unit | Model | `Mailbox` model has no `max_aliases` column |
| 9E-T24 | e2e | Full | no alias navigation, pages, or API endpoints remain accessible |
| 9E-T25 | e2e | OIDC | newly created provider appears in login page provider buttons |

---

## Acceptance Criteria

- [ ] `GET /oidc-providers` returns configured providers with secrets masked
- [ ] `POST /oidc-providers` creates a provider with OIDC discovery validation
- [ ] `PATCH /oidc-providers/{id}` updates provider without exposing secrets
- [ ] `DELETE /oidc-providers/{id}` deactivates provider
- [ ] Provider configuration changes reach auth runtime without restart
- [ ] Login page provider listing reflects active provider state
- [ ] Admin dashboard has OIDC Providers page under Identity section
- [ ] No alias routes are registered in the API
- [ ] No alias pages, hooks, or navigation items exist in the dashboard
- [ ] No alias-related i18n keys remain in translation files
- [ ] Recipient resolution order is: direct mailbox → postmaster/abuse → catch-all → no route
- [ ] `EmailAlias` model class does not exist
- [ ] `Mailbox` model has no `aliases` relationship or `max_aliases` column
- [ ] RBAC seed data contains no alias-related policies or actions
- [ ] `email_aliases` table is dropped via migration
- [ ] All 25 tests pass
