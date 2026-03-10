# MVP Plan — Admin Dashboard First

> **Deliverable:** Admin Dashboard can view/change server settings, and changes propagate via Kafka.
> **Est. duration:** 2 weeks (starts after Phase 1 completion)
> **Prerequisites:** Phase 1 (Foundation) — DB, Kafka, Redis infrastructure running
> **Parallel tracks:** MVP-A / MVP-B / MVP-C can proceed concurrently (MVP-C starts after MVP-B API skeleton)

---

## Goals

- Manage settings via **Admin Dashboard UI** instead of editing files (YAML) directly.
- Server mode (**inbound-only / outbound-only / both**) must be changeable from the dashboard.
- All external IdPs including Keycloak are handled by **a single generic OIDC implementation**.
- (Important) **No webmail/mailbox UI**. The dashboard provides operations/administration UI only.

## Key Decisions (failsafe + extensibility)

- Message queue: **Apache Kafka** instead of Redis Streams
  - Advantages: durability (disk), replay, consumer group scaling, fault recovery
- Config storage: **PostgreSQL table (`server_config`)** instead of files
- Config change propagation: Kafka topic **`config.changes`**

---

## Parallel Track Structure

```
Phase 1 complete (DB + Kafka + Redis running)
    │
    ├──→ [Track MVP-A] Auth Minimal ──── Local login + JWT issuance + API key auth (admin only)
    │
    ├──→ [Track MVP-B] Admin API ─────── Config CRUD + Health + Kafka events + Mailbox list + API key CRUD
    │         │
    │         └──→ [Track MVP-C] Dashboard ── React + Chakra UI settings UI + i18n setup
    │              (Can start after MVP-B API skeleton, or begin with mockups)
    │
    └──→ [Track MVP-D] Admin Bootstrap ── Initial admin user creation + personal Mailbox + mailbox_user role
```

MVP-A (Auth) and MVP-B (API) can be developed independently.
MVP-C (Dashboard) integrates after MVP-B API spec is finalized, but layout/mockups can proceed in parallel.
MVP-D (Bootstrap) depends on MVP-A.

---

## Track MVP-A: Auth Minimal (Local auth only)

> Implements the **minimum subset** of the auth service defined in Phase 2B.

### MVP-A-01: Auth Service Skeleton
- [ ] `services/auth/pyproject.toml` — mail-common + fastapi + uvicorn + argon2-cffi + pyjwt
- [ ] `services/auth/src/auth_service/main.py`
  - FastAPI + uvicorn startup
  - DB connection check, Kafka connection check
  - SIGTERM graceful shutdown
- [ ] `services/auth/Dockerfile` (based on Phase 1 Dockerfile template)

### MVP-A-02: Local Provider (Minimal)
- [ ] `services/auth/src/auth_service/providers/local.py`
  - `hash_password(plain) → str` (Argon2id)
  - `verify_password(plain, hash) → bool`
  - Query user by username from DB → verify password
- [ ] UserProvider Protocol is defined in Phase 2B, but MVP directly calls LocalProvider only

### MVP-A-03: JWT Issuance/Verification
- [ ] `services/auth/src/auth_service/jwt.py`
  - `create_access_token(user) → str`
    - Payload: sub (user_id), email, roles (array of assigned role names), mailboxes (list of accessible mailbox addresses), aud ("mail-server"), iss ("mail-server-auth"), exp, iat
    - Algorithm: **RS256** (asymmetric — private key signs, public key verifies)
    - Access token expiry: **15 minutes**
  - `create_refresh_token(user) → str`
    - Opaque token (UUID), stored in DB: user_id, token_hash, expires_at, is_revoked
    - Refresh token expiry: **7 days**
    - Returned as **httpOnly, Secure, SameSite=Lax cookie** (not in response body)
  - `verify_token(token) → TokenPayload | None`
    - Signature verification (RS256 public key), expiry check, issuer check, audience check
  - `get_current_user(token) → User` — for FastAPI Depends

### MVP-A-04: Auth API Endpoints (Minimal)
- [ ] `services/auth/src/auth_service/api.py`
  - `POST /auth/login`
    - Request: `{"username": "...", "password": "..."}`
    - Response body: `{"access_token": "...", "token_type": "bearer", "expires_in": 900}`
    - Also sets `refresh_token` as **httpOnly, Secure, SameSite=Lax** cookie
    - Failure: 401 Unauthorized
    - No role=admin check here (role is included in token; caller checks)
  - `POST /auth/refresh`
    - Reads refresh token from httpOnly cookie
    - Validates: exists in DB, not expired, not revoked
    - Issues new access token + new refresh token (rotation — old refresh token revoked)
    - Response body: `{"access_token": "...", "token_type": "bearer", "expires_in": 900}`
    - Sets new refresh token as httpOnly cookie
    - Invalid/expired refresh token → 401 (client must re-login)
  - `POST /auth/logout`
    - Revokes all refresh tokens for the user
    - Clears the refresh token cookie
    - Response: 204 No Content
  - `GET /auth/me`
    - Requires JWT Bearer auth
    - Response: `{"id": "uuid", "username": "...", "email": "...", "roles": [...], "mailboxes": [...]}`
  - `GET /health` — 200 OK + DB connection status
  - `POST /internal/verify-credentials` — Called by SMTP/IMAP for auth (internal)
    - If password starts with `ms_`, treat as API key lookup instead of password check

### MVP-A-05: API Key Generation & Authentication (Basic)
- [ ] `services/auth/src/auth_service/apikey.py`
  - `generate_api_key(user_id, name, allowed_protocols) → (raw_key, ApiKey)`
    - Format: `ms_<random 32 chars>`
    - Store: Argon2id hash of full key, `key_prefix` = first 8 chars
  - `verify_api_key(raw_key) → ApiKey | None`
    - Lookup by prefix → verify hash → check `is_active` and `expires_at`
  - Integration with `/internal/verify-credentials`: if password starts with `ms_`, delegate to API key verification + check `allowed_protocols` against requested protocol (SMTP or IMAP)

---

## Track MVP-B: Admin API (Config Management)

### MVP-B-01: API Service Skeleton
- [ ] `services/api/pyproject.toml` — mail-common + fastapi + uvicorn + aiokafka
- [ ] `services/api/src/admin_api/main.py`
  - FastAPI + uvicorn, port 8080
  - DB + Kafka + Redis connections
  - Auth service URL config (`AUTH_SERVICE_URL`)
- [ ] `services/api/Dockerfile`

### MVP-B-02: Auth Middleware
- [ ] `services/api/src/admin_api/deps.py`
  - `get_current_user()` — Extract JWT from Authorization Bearer header → verify via auth service or local verification
  - `require_dashboard_access()` — Check that JWT's roles array contains at least one
    admin-level role (`super_admin`, `domain_admin`, `operator`, or `auditor`).
    Return 403 if the user only has `mailbox_user` or no roles.
    **Rationale:** Dashboard is admin-only (AGENTS.md rule). Since all users auto-receive
    `mailbox_user`, checking for non-empty roles is insufficient — must check for
    admin-level roles specifically.
  - Apply `Depends(require_dashboard_access)` to all Admin API endpoints
  - **In MVP, only check admin role possession** — fine-grained permission checks (PolicyEngine) come in Phase 5C
  - After Phase 5C: `require_dashboard_access()` → `require_permission(action, resource)` transition

### MVP-B-03: Config CRUD API
- [ ] `services/api/src/admin_api/routes/config.py`
  - `GET /config/{namespace}` — List settings by namespace
    - Response: `[{"key": "mode", "value": "both", "updated_at": "..."}]`
  - `GET /config/{namespace}/{key}` — Get single setting
    - Response: `{"namespace": "server", "key": "mode", "value": "both", "updated_at": "..."}`
    - 404: Setting not found
  - `PUT /config/{namespace}/{key}` — Update setting
    - Request: `{"value": "inbound-only"}`
    - Processing:
      1. DB `server_config` table UPDATE (INSERT if missing — upsert)
      2. Publish event to Kafka `config.changes` topic
         ```json
         {
           "namespace": "server",
           "key": "mode",
           "old_value": "both",
           "new_value": "inbound-only",
           "changed_by": "admin-uuid",
           "timestamp": "2026-01-01T00:00:00Z"
         }
         ```
      3. Response: 200 + updated setting
    - Validation: Check if namespace/key combo is a known setting (optional — flexible initially)
  - ~~`POST /config/seed` — Force-load seed data from config.seed.yaml (admin use)~~
    **Removed:** Runtime seed loading violates the no-YAML-config rule. Seed data is loaded
    only once at first boot when DB is empty (handled by auth service startup in MVP-D).
    If re-seeding is needed, use the CLI: `python -m admin_api seed --force`.

### MVP-B-04: Health API
- [ ] `services/api/src/admin_api/routes/health.py`
  - `GET /health` — Simple 200 OK
  - `GET /health/detail` — Infrastructure status (PostgreSQL, Redis, Kafka connection check)
    ```json
    {
      "status": "healthy",
      "postgres": {"status": "up", "latency_ms": 2},
      "redis": {"status": "up", "latency_ms": 1},
      "kafka": {"status": "up"}
    }
    ```

### MVP-B-05: Basic Mailbox List Endpoint
- [ ] `services/api/src/admin_api/routes/mailboxes.py`
  - `GET /mailboxes` — List all mailboxes (admin view)
    - Response: `[{"id": "uuid", "address": "...", "type": "personal", "owner_id": "...", "is_active": true}]`
    - Supports query params: `?type=personal|shared|system`, `?domain=example.com`

### MVP-B-06: API Key CRUD for Self
- [ ] `services/api/src/admin_api/routes/apikeys.py`
  - API key self-service endpoints are canonically located under the **auth service** at `/auth/me/apikeys`
    (see `auth-system.md` and `phase05-auth-users.md` 5D-05). The Admin API proxies these
    endpoints to the auth service for dashboard convenience.
  - `POST /me/apikeys` → proxies to `POST /auth/me/apikeys` — Create a new API key for the current user
    - Request: `{"name": "Thunderbird laptop", "allowed_protocols": ["smtp", "imap"], "expires_at": null}`
    - Response: `{"id": "uuid", "name": "...", "key": "ms_...", "key_prefix": "ms_abcde", "allowed_protocols": [...], "created_at": "..."}`
    - **The raw key is only returned once at creation time**
  - `GET /me/apikeys` → proxies to `GET /auth/me/apikeys` — List current user's API keys (without raw key)
    - Response: `[{"id": "uuid", "name": "...", "key_prefix": "ms_abcde", "allowed_protocols": [...], "last_used_at": "...", "is_active": true}]`
  - `DELETE /me/apikeys/{id}` → proxies to `DELETE /auth/me/apikeys/{id}` — Revoke an API key

---

## Track MVP-C: Admin Dashboard (React + Chakra UI)

### MVP-C-01: Project Setup
- [ ] `apps/dashboard/package.json`
  - dependencies: react, react-dom, react-router-dom, @chakra-ui/react, @tanstack/react-query, axios, react-i18next, i18next
  - devDependencies: vite, typescript, @types/react, vitest, @testing-library/react, eslint, prettier
- [ ] `apps/dashboard/vite.config.ts`
  - React plugin, proxy config (dev: `/api` → `http://localhost:8080`)
- [ ] `apps/dashboard/tsconfig.json` — strict mode
- [ ] `apps/dashboard/src/main.tsx` — Chakra Provider + QueryClientProvider + RouterProvider + I18nProvider
- [ ] `apps/dashboard/Dockerfile`
  - Build: `pnpm run build` → static file output
  - Serve: nginx:alpine, `VITE_API_URL=/api` injected at build time
  - nginx.conf: `location /api/ { proxy_pass http://api:8080/; }`

### MVP-C-02: API Client
- [ ] `apps/dashboard/src/api/client.ts`
  - Create Axios instance, baseURL: `import.meta.env.VITE_API_URL`
  - **Token storage:** Access token stored in memory only (JavaScript variable, NOT localStorage)
    — prevents XSS from stealing the token. Refresh token is in httpOnly cookie (inaccessible to JS).
  - Request interceptor: Attach in-memory access token as `Authorization: Bearer` header
  - Response interceptor: On 401 → attempt silent refresh via `POST /auth/refresh` (cookie-based)
    → if refresh succeeds, retry the original request with new access token
    → if refresh fails, redirect to `/login`
  - **CSRF protection:** API service sets a `CSRF-Token` cookie (non-httpOnly, SameSite=Lax).
    All state-changing requests (POST/PUT/PATCH/DELETE) must include `X-CSRF-Token` header
    with the cookie value. API service validates the header matches the cookie.
- [ ] `apps/dashboard/src/api/hooks/useAuth.ts`
  - `useLogin()` — mutation: POST /auth/login → store access token in memory, refresh token set as httpOnly cookie by server
  - `useCurrentUser()` — query: GET /auth/me → current user info
  - `useLogout()` — mutation: POST /auth/logout → clear in-memory token + clear query cache + redirect to /login
- [ ] `apps/dashboard/src/api/hooks/useConfig.ts`
  - `useConfigNamespace(namespace)` — query: GET /config/{namespace}
  - `useUpdateConfig()` — mutation: PUT /config/{namespace}/{key} + query invalidation

### MVP-C-03: Layout & Routing
- [ ] `apps/dashboard/src/components/Layout.tsx`
  - Chakra UI: Sidebar + main content
  - Sidebar menu: Dashboard (home), Settings (MVP minimum)
  - Top bar: user email display, logout button, language switcher (ko/en)
- [ ] `apps/dashboard/src/App.tsx`
  - React Router setup
  - `/login` — unauthenticated access allowed
  - `/*` — auth guard (`useCurrentUser` check, redirect to `/login` if unauthenticated)
  - Admin role check (access denied page if not admin)

### MVP-C-04: Login Page
- [ ] `apps/dashboard/src/pages/Login.tsx`
  - Form: username + password
  - Submit → `useLogin()` call → access token stored in memory, refresh token set as httpOnly cookie → redirect to `/` on success
  - Show error message on failure (invalid credentials)
  - On page load: attempt silent refresh (if refresh cookie exists) → auto-login without re-entering credentials
  - (Future) OIDC login buttons: dynamically display OIDC providers from GET /config/auth
    - MVP initially has local login only, no OIDC buttons

### MVP-C-05: Settings Page
- [ ] `apps/dashboard/src/pages/Settings.tsx`
  - **Server mode section:**
    - Load current settings with `useConfigNamespace("server")`
    - Radio group: inbound-only / outbound-only / both
    - Save button → `useUpdateConfig()` call → success toast
  - **Mail settings section:**
    - max_message_size (number input)
    - max_recipients_per_message (number input)
  - **Filter settings section:**
    - spam_threshold (slider or number input)
    - quarantine_threshold (slider or number input)
  - Each section can be saved independently (per namespace/key)

### MVP-C-06: Dashboard Home (Minimal)
- [ ] `apps/dashboard/src/pages/Dashboard.tsx`
  - Query system status via `GET /health/detail`
  - Infrastructure status cards: PostgreSQL, Redis, Kafka — each showing up/down + latency
  - (Subsequent Phase 8 adds mail throughput charts, queue statistics, etc.)

### MVP-C-07: API Key Management Card (User Profile)
- [ ] `apps/dashboard/src/pages/Profile.tsx` (or section within user settings)
  - List current user's API keys (name, prefix, protocols, last used, active status)
  - Create new API key: name input + protocol checkboxes (SMTP, IMAP) + optional expiry
  - Show raw key once after creation with copy-to-clipboard
  - Revoke button per key with confirmation dialog

### MVP-C-08: i18n Setup
- [ ] `apps/dashboard/src/i18n/config.ts`
  - i18next initialization: detection via localStorage/browser, fallback to `en`
  - Load translation resources from `locales/en.json` and `locales/ko.json`
- [ ] `apps/dashboard/src/i18n/locales/en.json` — English translations (all UI strings)
- [ ] `apps/dashboard/src/i18n/locales/ko.json` — Korean translations (all UI strings)
- [ ] Language switcher in Layout header (toggle between ko / en)
- [ ] All hardcoded UI strings replaced with `t('key')` calls

---

## Track MVP-D: Admin Bootstrap (Initial admin user)

### MVP-D-01: Environment Variable-Based Auto-Creation
- [ ] On auth service startup, if `users` table is empty:
  - Read from `MAIL_ADMIN_EMAIL` + `MAIL_ADMIN_PASSWORD` env vars
  - If env vars not set → warning log + skip (dashboard login impossible)
  - Create User: status=active, Argon2id hash
  - Auto-register domain: extract domain from `MAIL_ADMIN_EMAIL` → add to `domains` table
  - **Auto-create personal Mailbox**: `address` = admin email, `type` = personal, `owner_id` = created user
  - **Assign roles**: `super_admin` (global) + `mailbox_user` (auto-assigned for own mailbox access)
- [ ] Skip if users already exist (idempotent)

### MVP-D-02: CLI Command (Manual Bootstrap)
- [ ] `docker compose exec auth python -m auth_service create-admin`
  - `--email admin@domain.com` (required)
  - `--password` (optional; interactive prompt if omitted)
  - Create admin user directly in DB
  - Auto-create personal Mailbox + assign `super_admin` and `mailbox_user` roles
  - If user with that email already exists → error message + exit

---

## Data Model (MVP Minimum)

### server_config Table
- `id`: UUID
- `namespace`: str — e.g., `server`, `smtp`, `imap`, `filter`, `auth`, `relay`
- `key`: str — e.g., `mode`, `max_message_size`, `spam_threshold`
- `value`: JSON — value (string, number, object, etc.)
- `updated_at`: timestamp
- `updated_by`: UUID FK → users (nullable)
- unique constraint: (namespace, key)

### Mailbox Model
- `id`: UUID
- `address`: str (unique, e.g., `info@example.com`)
- `domain_id`: FK → Domain
- `owner_id`: FK → User (nullable — shared mailboxes have no owner)
- `type`: `personal` | `shared` | `system`
- `quota_bytes`: int (0 = unlimited)
- `used_bytes`: int (default 0)
- `is_active`: bool
- `created_at`, `updated_at`: timestamps

### ApiKey Model
- `id`: UUID
- `user_id`: FK → User
- `name`: str (human label, e.g., "Thunderbird laptop")
- `key_prefix`: str (first 8 chars for display, e.g., `ms_abcde`)
- `hashed_key`: str (Argon2id)
- `allowed_protocols`: list[str] (e.g., `["smtp", "imap"]`, default both)
- `expires_at`: datetime | None
- `last_used_at`: datetime | None
- `is_active`: bool
- `created_at`: datetime

### Recommended Minimum Config Keys

| namespace | key | value example | description |
|-----------|-----|---------------|-------------|
| `server` | `mode` | `"both"` | inbound-only / outbound-only / both |
| `server` | `hostname` | `"mail.mydomain.com"` | Server hostname |
| `server` | `max_message_size` | `26214400` | Max message size (bytes, default 25MB) |
| `server` | `max_recipients` | `100` | Max recipients per message |
| `filter` | `spam_threshold` | `5.0` | Spam verdict threshold |
| `filter` | `quarantine_threshold` | `3.0` | Quarantine threshold |
| `auth` | `local_enabled` | `true` | Local auth enabled |
| `auth` | `oidc_providers` | `[{"name":"google",...}]` | OIDC provider list |

### JWT Payload

```json
{
  "sub": "user-uuid",
  "email": "admin@example.com",
  "roles": ["super_admin", "mailbox_user"],
  "mailboxes": ["admin@example.com"],
  "aud": "mail-server",
  "iss": "mail-server-auth",
  "exp": 1735690500,
  "iat": 1735689600
}
```

- Algorithm: **RS256** (asymmetric — auth service signs, other services verify with public key)
- Access token expiry: **15 minutes** (short-lived, stored in memory only on client)
- Refresh token: **7 days** (opaque UUID, stored in DB, delivered as httpOnly cookie)
- `roles`: array of assigned role names (from UserRole join)
- `mailboxes`: list of mailbox addresses the user has access to (from Mailbox ownership + RBAC grants)

---

## Tests

### Track MVP-A Tests
| ID | Type | Target | Verification |
|----|------|--------|--------------|
| MVP-A-T01 | unit | `local.py` | Argon2 hash → verification succeeds |
| MVP-A-T02 | unit | `local.py` | Wrong password → verification fails |
| MVP-A-T03 | unit | `jwt.py` | Token created (RS256) → verified with public key → payload correct (sub, roles, mailboxes, aud, iss, exp) |
| MVP-A-T04 | unit | `jwt.py` | Expired token → verification fails |
| MVP-A-T05 | unit | `jwt.py` | Invalid signature → verification fails |
| MVP-A-T06 | unit | `jwt.py` | Wrong audience → verification fails |
| MVP-A-T07 | integ | API | POST /auth/login success → access token in body + refresh token in httpOnly cookie |
| MVP-A-T08 | integ | API | POST /auth/login wrong password → 401 |
| MVP-A-T09 | integ | API | POST /auth/refresh with valid cookie → new access token + rotated refresh token |
| MVP-A-T10 | integ | API | POST /auth/refresh with expired cookie → 401 |
| MVP-A-T11 | integ | API | POST /auth/refresh with revoked token → 401 |
| MVP-A-T12 | integ | API | POST /auth/logout → refresh token revoked + cookie cleared |
| MVP-A-T13 | integ | API | GET /auth/me → JWT auth → user info returned |
| MVP-A-T14 | integ | API | GET /auth/me → no token → 401 |
| MVP-A-T10 | unit | `apikey.py` | Generate API key → format starts with `ms_`, length correct |
| MVP-A-T11 | unit | `apikey.py` | Verify API key → hash match → returns ApiKey |
| MVP-A-T12 | unit | `apikey.py` | Verify expired API key → returns None |
| MVP-A-T13 | integ | API | `/internal/verify-credentials` with `ms_` prefix password → API key auth flow |

### Track MVP-B Tests
| ID | Type | Target | Verification |
|----|------|--------|--------------|
| MVP-B-T01 | unit | Config | GET /config/{namespace} → settings list returned |
| MVP-B-T02 | unit | Config | GET /config/{namespace}/{key} → single setting returned |
| MVP-B-T03 | unit | Config | GET /config/{namespace}/{key} missing key → 404 |
| MVP-B-T04 | unit | Config | PUT /config/{namespace}/{key} → DB upsert + 200 |
| MVP-B-T05 | unit | Auth MW | No JWT → 401 |
| MVP-B-T06 | unit | Auth MW | Empty roles array → 403 (admin only) |
| MVP-B-T07 | integ | Config | PUT → DB value changed + Kafka event received |
| MVP-B-T08 | integ | Config | After seed, GET → seed data returned |
| MVP-B-T09 | integ | Health | GET /health/detail → includes PostgreSQL, Redis, Kafka status |
| MVP-B-T10 | integ | Mailbox | GET /mailboxes → returns list with personal mailbox |
| MVP-B-T11 | unit | API Key | POST /me/apikeys → key created, raw key returned once |
| MVP-B-T12 | unit | API Key | GET /me/apikeys → list without raw keys |
| MVP-B-T13 | unit | API Key | DELETE /me/apikeys/{id} → key revoked |

### Track MVP-C Tests (Vitest + React Testing Library)
| ID | Type | Target | Verification |
|----|------|--------|--------------|
| MVP-C-T01 | unit | Login | Login form renders, validation (empty fields → error) |
| MVP-C-T02 | unit | Login | Login success → access token stored in memory (not localStorage) + redirect (mock API) |
| MVP-C-T03 | unit | Login | Login failure → error message displayed |
| MVP-C-T04 | unit | Login | Page load with valid refresh cookie → silent refresh → auto-login |
| MVP-C-T04 | unit | Settings | Server mode radio group renders + reflects current value |
| MVP-C-T05 | unit | Settings | Mode change → save → API call confirmed (mock) |
| MVP-C-T06 | unit | Settings | Number input validation (negative, 0, very large values) |
| MVP-C-T07 | unit | Layout | Sidebar renders + navigation links + language switcher |
| MVP-C-T08 | unit | Auth Guard | Unauthenticated → redirect to /login |
| MVP-C-T09 | unit | Dashboard | Infrastructure status cards render (mock health data) |
| MVP-C-T11 | unit | API Client | 401 response → silent refresh attempted → retry original request |
| MVP-C-T12 | unit | API Client | 401 + refresh fails → redirect to /login |
| MVP-C-T13 | unit | API Client | State-changing requests include X-CSRF-Token header |
| MVP-C-T11 | unit | API Keys | API key list renders, create button works (mock) |
| MVP-C-T12 | unit | API Keys | Raw key shown once after creation with copy button |
| MVP-C-T13 | unit | i18n | Language switcher toggles between ko/en, UI strings update |

### Track MVP-D Tests
| ID | Type | Target | Verification |
|----|------|--------|--------------|
| MVP-D-T01 | integ | Bootstrap | Empty DB + env vars set → auth starts → admin user + super_admin role + mailbox_user role + personal Mailbox auto-created |
| MVP-D-T02 | integ | Bootstrap | Users already exist → auth starts → no additional user created (idempotent) |
| MVP-D-T03 | integ | Bootstrap | Env vars not set + empty DB → warning log + no users |
| MVP-D-T04 | integ | CLI | create-admin command → user created + personal Mailbox + roles assigned → login works |
| MVP-D-T05 | integ | CLI | create-admin duplicate email → error message |

---

## E2E Scenarios

| ID | Scenario | Verification |
|----|----------|--------------|
| MVP-E2E-01 | Initial boot | `docker compose up` → seed data loaded → admin user created → dashboard login works |
| MVP-E2E-02 | Config change | Dashboard login → Settings → server mode "inbound-only" → save → DB confirmed + Kafka event confirmed |
| MVP-E2E-03 | Config view | Dashboard login → Settings → current mode shows "inbound-only" (previous change reflected) |
| MVP-E2E-04 | Auth failure | Login with wrong password → error message → dashboard access denied |
| MVP-E2E-05 | Token expiry | Access token expires after 15min → silent refresh via cookie → session continues |
| MVP-E2E-06 | Refresh expiry | Refresh token expires after 7 days → redirect to login |

---

## Phase Mapping (MVP tracks to formal Phases)

| MVP Track | Corresponding Phase | Description |
|-----------|-------------------|-------------|
| MVP-A | Phase 2B (Auth Core) subset | LocalProvider + JWT + basic API key auth only. Protocol/OIDC in Phase 2B/5A. |
| MVP-B | Phase 8B (Admin API) subset | Config CRUD + Health + basic mailbox list + API key self-management. User/queue/domain APIs in Phase 8B. |
| MVP-C | Phase 8A (Dashboard) subset | Login + Settings + Dashboard home + API key card + i18n setup. Remaining pages in Phase 8A. |
| MVP-D | Phase 1 (Foundation) addition | Admin bootstrap implementation defined in F1-13. |

MVP code is **extended** (not rewritten) when transitioning to formal Phases.

### RBAC Strategy in MVP
- RBAC DB models (Role, Policy, UserRole, etc.) and built-in role/policy seeds are created in Phase 1
- MVP uses **built-in roles only** (no custom role/policy management UI)
- Admin bootstrap: `super_admin` role auto-assigned + `mailbox_user` role auto-assigned for own mailbox access
- Permission check: `require_dashboard_access()` — checks for admin-level roles
  (`super_admin`, `domain_admin`, `operator`, `auditor`); `mailbox_user`-only users are
  rejected with 403. Fine-grained permission checks come in Phase 5C.
- After Phase 5C: `require_dashboard_access()` → `require_permission(action, resource)` (PolicyEngine) transition
- Detailed historical design: `.plan/complete/rbac-system.md`

---

## Acceptance Criteria (= MVP completion criteria)

- [ ] `docker compose up -d` → all services running (postgres, redis, kafka, auth, api, dashboard)
- [ ] Admin user auto-created (env var based) with personal Mailbox and mailbox_user role
- [ ] `http://localhost:3000` → dashboard login page displayed
- [ ] Login with admin credentials → JWT issued → enter dashboard home
- [ ] Settings page: change server mode to "inbound-only" → save
  - PostgreSQL `server_config` table shows `server.mode = "inbound-only"`
  - Kafka `config.changes` topic has event published (verify via kafka-console-consumer)
- [ ] Settings page refresh → changed mode ("inbound-only") persists
- [ ] Login with wrong password → error message + dashboard access denied
- [ ] User with only `mailbox_user` role used for Admin API call → 403 Forbidden (admin-only)
- [ ] API key created via dashboard → can be used for SMTP/IMAP auth via `/internal/verify-credentials`
- [ ] Language switcher toggles dashboard between English and Korean
- [ ] `pytest -m unit` (auth + api) → all pass
- [ ] `pytest -m integration` (auth + api) → all pass
- [ ] `npx vitest run` (dashboard) → all pass
- [ ] Keycloak operates as a standard OIDC provider setting (name/issuer_url) with no dedicated implementation
