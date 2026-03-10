# Phase 8 — Operations & Hardening (Dashboard + Admin API + Monitoring + Security)

> **Deliverables:** Production-ready state. Admin Dashboard, management API, monitoring, security hardening.
> **Estimated Duration:** 2 weeks
> **Prerequisites:** (full scope) Phase 7 complete
> **Parallel Tracks:** 8A / 8B / 8C can proceed concurrently

> Note: In the dashboard-first MVP, **parts of Track 8A/8B (config management focus)** are implemented before Phase 7. (See `.plan/complete/00-mvp-dashboard.md`)

---

## Parallel Track Structure

```
Phase 7 Complete
    │
    ├──→ [Track 8A] Admin Dashboard ─────── React + Chakra UI dashboard
    │
    ├──→ [Track 8B] Admin API + CLI ─────── Management API + CLI tools
    │
    └──→ [Track 8C] Monitoring + Security ── Operations / security hardening
```

8A (Dashboard) depends on 8B (API), so API endpoints must be implemented before page integration.
However, 8A project setup + layout can proceed in parallel with 8B.

---

## Track 8A: Admin Dashboard (React + Chakra UI)

### 8A-01: Project Setup
- [ ] Create `apps/dashboard/` project
  - Vite + React 18 + TypeScript
  - Chakra UI installation and theme configuration
  - ESLint + Prettier configuration
  - Vitest + React Testing Library setup
  - Dockerfile (nginx-based static file serving)
  - Add dashboard service to docker-compose (port 3000)

### 8A-02: i18n Setup (react-i18next)
- [ ] `apps/dashboard/src/i18n/index.ts`
  - Install and configure react-i18next
  - Language detection: browser language → user preference → fallback to `en`
  - Lazy-load translation files
- [ ] `apps/dashboard/src/i18n/locales/en.json` — English translation file
- [ ] `apps/dashboard/src/i18n/locales/ko.json` — Korean translation file
- [ ] Translation key structure:
  ```json
  {
    "common": { "save": "Save", "cancel": "Cancel", "delete": "Delete", ... },
    "nav": { "dashboard": "Dashboard", "domains": "Domains", "users": "Users", ... },
    "dashboard": { "title": "System Status", "serviceStatus": "Service Status", ... },
    "domains": { "title": "Domains", "addDomain": "Add Domain", ... },
    "users": { ... },
    "mailboxes": { ... },
    "aliases": { ... },
    "apiKeys": { ... },
    "filters": { ... },
    "queue": { ... },
    "settings": { ... },
    "rbac": { ... },
    "login": { ... },
    "errors": { ... }
  }
  ```
- [ ] All dashboard pages use translation keys via `useTranslation()` hook — no hardcoded UI strings

### 8A-03: API Client (TanStack Query)
- [ ] `apps/dashboard/src/api/client.ts`
  - Axios or fetch-based HTTP client
  - JWT Bearer token auto-attach (interceptor)
  - `Accept-Language` header auto-attach (from current i18n language)
  - 401 response → redirect to login page
- [ ] `apps/dashboard/src/api/hooks/`
  - TanStack Query hooks: `useUsers`, `useUser`, `useDomains`, `useMailboxes`, `useQueue`, `useApiKeys`, etc.
  - Mutation hooks: `useCreateUser`, `useUpdateConfig`, `useCreateMailbox`, `useCreateApiKey`, etc.
  - Query invalidation strategy (refetch related queries after mutation)

### 8A-04: Layout & Navigation
- [ ] `apps/dashboard/src/components/Layout.tsx`
  - Sidebar navigation (Chakra UI)
  - Top bar: logged-in user info, logout button
  - Language switcher component in header (toggles between ko/en, updates i18n language + calls API to update `User.preferred_language`)
  - Responsive design (mobile support)
- [ ] `apps/dashboard/src/App.tsx`
  - React Router configuration
  - Auth guard (redirect to login when unauthenticated)
  - RBAC-based route protection

### 8A-05: Dashboard Home (System Status)
- [ ] `apps/dashboard/src/pages/Dashboard.tsx`
  - Service status cards (SMTP, IMAP, Filter, DB, Redis, etc.)
  - Queue statistics summary (pending, deferred, failed, sent)
  - Today's mail throughput chart
  - System uptime

### 8A-06: Domains Page
- [ ] `apps/dashboard/src/pages/Domains.tsx`
  - Domain list table (name, status, DNS verification status)
  - Add domain modal
  - DNS verification execute button + result display (MX, SPF, DKIM, DMARC each)
  - Catch-all mailbox configuration

### 8A-07: Users Page
- [ ] `apps/dashboard/src/pages/Users.tsx`
  - User list table (pagination, status filter)
  - User creation form
  - User detail: edit info, password reset, deactivate
  - Connected auth provider list display
  - Preferred language display/edit (`User.preferred_language`)

### 8A-08: Mailbox Management Page
- [ ] `apps/dashboard/src/pages/Mailboxes.tsx`
  - Mailbox list table (address, type, owner, domain, quota usage, status — with pagination and filters)
  - Create shared mailbox form (address, domain, quota)
  - Mailbox detail view:
    - Type indicator (personal / shared / system)
    - Quota setting (quota_bytes) and current usage (used_bytes) with progress bar
    - Activate / deactivate toggle
    - Owner information (for personal mailboxes)
  - Deactivate mailbox action (soft disable, is_active = false)
  - Requires `mailbox:create`, `mailbox:update`, `mailbox:delete`, `mailbox:list` permissions

### 8A-09: Mailbox Delegation UI
- [ ] Delegation management within Mailbox detail page
  - List current delegates (users with access to the shared mailbox)
  - Grant access: user search → select user → assign `mail:read` / `mail:send` / `mail:manage` on `mailbox:<address>`
  - Revoke access: remove delegation
  - Delegation is implemented via RBAC: granting a user a scoped role/policy on a specific mailbox resource
  - Requires `mail:delegate` permission on the mailbox

### 8A-10: API Key Management Page
- [ ] `apps/dashboard/src/pages/ApiKeys.tsx`
  - Per-user API key management (accessible from User detail page or standalone page)
  - API key list: name, key_prefix (`ms_XXXXXXXX...`), allowed_protocols, created_at, last_used_at, expires_at, status
  - Create API key form:
    - Name (human label, e.g., "Thunderbird laptop")
    - Allowed protocols: SMTP, IMAP, or both (checkbox)
    - Optional expiry date
    - On creation: display the full key **once only** with copy-to-clipboard — key is never shown again
  - Revoke API key action (deactivate, is_active = false)
  - Admin view: admins with `apikey:admin` can view/revoke API keys for any user
  - Regular users can manage their own keys (via `mailbox_user` built-in role which includes `apikey:create`, `apikey:revoke`, `apikey:list` on own resources)

### 8A-11: Aliases Page
- [ ] `apps/dashboard/src/pages/Aliases.tsx`
  - Alias list per mailbox (aliases now point to Mailbox, not User)
  - Create / deactivate alias
  - Search by address

### 8A-12: Filters Page
- [ ] `apps/dashboard/src/pages/Filters.tsx`
  - Spam filter list (enabled/disabled, weight)
  - Per-filter enable/disable toggle
  - Weight adjustment slider
  - spam_threshold, quarantine_threshold settings

### 8A-13: Queue Page
- [ ] `apps/dashboard/src/pages/Queue.tsx`
  - Outbound queue message list (status filter, pagination)
  - Message detail (retry history, source mailbox information via from_mailbox_id)
  - Force retry / delete actions
  - Flush all deferred button

### 8A-14: Settings Page
- [ ] `apps/dashboard/src/pages/Settings.tsx`
  - **Server mode:** inbound-only / outbound-only / both (radio)
  - **Relay settings:** relay server address, port, auth credentials
  - **TLS settings:** certificate path, protocol version
  - **Mail size limits:** max message size, max recipient count
  - **Rate limits:** per-IP, per-user, per-mailbox limit values
  - Setting change → API `PUT /config/{namespace}/{key}` call → Kafka `config.changes` published

### 8A-15: Login Page
- [ ] `apps/dashboard/src/pages/Login.tsx`
  - Username + password login (calls auth service)
  - **Token storage:** Access token stored in memory only (JavaScript variable, NOT localStorage)
    — prevents XSS from stealing the token. Refresh token is in httpOnly, Secure, SameSite=Lax
    cookie (set by server, inaccessible to JS). On 401, silent refresh via `POST /auth/refresh`.
  - OIDC login buttons (display configured providers)

### 8A-16: RBAC Management Pages
- [ ] `apps/dashboard/src/pages/Roles.tsx`
  - Role list table (system/custom distinction, active status, policy count)
  - Role detail: included policies list, assigned user count
  - Custom role create/edit/delete (system roles shown as non-editable)
  - Attach/detach policies to roles UI
  - Mailbox-related permissions (`mail:read`, `mail:send`, `mail:manage`, `mail:delegate`, `mailbox:*` actions) visible in role editor
- [ ] `apps/dashboard/src/pages/Policies.tsx`
  - Policy list (system/custom distinction, linked role count)
  - Policy detail: JSON document viewer
  - Custom policy creation: guided UI (action dropdown with mail/mailbox/apikey actions → resource input supporting `mailbox:<addr>` patterns → effect select)
  - JSON direct edit mode (for advanced users)
- [ ] Users page extension (`pages/Users.tsx`)
  - "Roles" tab in user detail
  - Role assign/unassign UI (scope input — including domain and mailbox selection)
  - Effective permissions preview (including mail and mailbox permissions)
- [ ] RBAC Simulator (`pages/RbacSimulator.tsx`)
  - Select user → action dropdown (includes mail:read, mail:send, mailbox:create, apikey:create, etc.) → resource input → "Simulate" button
  - Result: allow/deny + matched policy/role display
- [ ] Permission-based UI branching
  - On login, fetch `GET /rbac/effective-permissions` for current user's permissions
  - Dynamically show/hide sidebar menu items based on permissions
  - Pages without edit permission displayed in read-only mode

### Tests (Track 8A)
| ID | Type | Target | Verification |
|----|------|--------|--------------|
| 8A-T01 | unit | API Client | JWT token auto-attach |
| 8A-T02 | unit | API Client | 401 response → login redirect |
| 8A-T03 | unit | API Client | Accept-Language header matches current i18n locale |
| 8A-T04 | unit | Dashboard | Service status cards render (mock data) |
| 8A-T05 | unit | Domains | Domain list rendering + DNS status display |
| 8A-T06 | unit | Users | User list pagination |
| 8A-T07 | unit | Users | User creation form validation |
| 8A-T08 | unit | Mailboxes | Mailbox list rendering with type/quota/status columns |
| 8A-T09 | unit | Mailboxes | Create shared mailbox form → API call with correct payload |
| 8A-T10 | unit | Mailboxes | Quota usage progress bar renders correctly |
| 8A-T11 | unit | Mailboxes | Deactivate mailbox → API call |
| 8A-T12 | unit | Delegation | Delegate list rendering for shared mailbox |
| 8A-T13 | unit | Delegation | Grant delegation → API call with user + permissions |
| 8A-T14 | unit | Delegation | Revoke delegation → API call |
| 8A-T15 | unit | ApiKeys | API key list rendering (prefix, protocols, status) |
| 8A-T16 | unit | ApiKeys | Create API key → full key shown once with copy button |
| 8A-T17 | unit | ApiKeys | Revoke API key → API call |
| 8A-T18 | unit | ApiKeys | Admin can view other user's API keys |
| 8A-T19 | unit | Aliases | Alias create/deactivate actions |
| 8A-T20 | unit | Filters | Filter weight change → API call |
| 8A-T21 | unit | Queue | Queue message list + filter |
| 8A-T22 | unit | Settings | Server mode change → API call |
| 8A-T23 | unit | Login | Login form submit → token stored |
| 8A-T24 | unit | Layout | Sidebar navigation rendering |
| 8A-T25 | unit | i18n | Language switcher toggles between ko and en |
| 8A-T26 | unit | i18n | Page renders with correct translation keys (en) |
| 8A-T27 | unit | i18n | Page renders with correct translation keys (ko) |
| 8A-T28 | unit | i18n | Missing translation key → fallback to en |
| 8A-T29 | unit | Roles | Role list rendering (system/custom distinction) |
| 8A-T30 | unit | Roles | Role editor includes mailbox-related permissions |
| 8A-T31 | unit | Policies | Policy creation form — action select → JSON generation (including mailbox/apikey actions) |
| 8A-T32 | unit | Users/RBAC | User role assignment → API call |
| 8A-T33 | unit | RbacSimulator | Simulation result rendering (allow/deny + rationale) |
| 8A-T34 | unit | Permission | effective-permissions controls menu show/hide |

---

## Track 8B: Admin API & CLI Tools

### 8B-01: API i18n Middleware
- [ ] `services/api/src/admin_api/middleware/i18n.py`
  - Parse `Accept-Language` header (e.g., `ko`, `en`, `ko-KR,ko;q=0.9,en;q=0.8`)
  - Determine locale: Accept-Language → user's `preferred_language` → fallback `en`
  - Inject resolved locale into request context
  - All error/validation messages use localized message catalogs
- [ ] `services/api/src/admin_api/i18n/messages/en.json` — English error messages
- [ ] `services/api/src/admin_api/i18n/messages/ko.json` — Korean error messages
- [ ] Error response format:
  ```json
  {
    "error": {
      "code": "USER_NOT_FOUND",
      "message": "User not found.",
      "message_ko": "사용자를 찾을 수 없습니다."
    }
  }
  ```
  (The `message` field is localized based on the resolved locale)

### 8B-02: Admin API — Users
- [ ] `services/api/src/admin_api/routes/users.py` extension
  - `GET /users` — user list (pagination, filter: status, domain)
  - `GET /users/{id}` — user detail (aliases, mailboxes, auth providers included)
  - `POST /users` — create user (auto-creates personal Mailbox)
  - `PATCH /users/{id}` — update user (display_name, status, preferred_language)
  - `DELETE /users/{id}` — deactivate user (soft delete)
  - `POST /users/{id}/reset-password` — password reset

### 8B-03: Admin API — Mailboxes
- [ ] `services/api/src/admin_api/routes/mailboxes.py`
  - `POST /mailboxes` — create mailbox (shared/system types; personal mailboxes are auto-created with user)
    - Request body: `{ "address": "info@example.com", "domain_id": "...", "type": "shared", "quota_bytes": 1073741824 }`
    - Requires `mailbox:create` permission
  - `GET /mailboxes` — list mailboxes (pagination, filter: type, domain, is_active)
    - Requires `mailbox:list` permission
  - `GET /mailboxes/{id}` — mailbox detail (owner, quota, usage, delegates, alias count)
  - `PATCH /mailboxes/{id}` — update mailbox (quota_bytes, is_active)
    - Requires `mailbox:update` permission
  - `DELETE /mailboxes/{id}` — deactivate mailbox (soft disable, set is_active = false)
    - Requires `mailbox:delete` permission

### 8B-04: Admin API — Mailbox Delegation
- [ ] `services/api/src/admin_api/routes/mailboxes.py` (delegation sub-routes)
  - `GET /mailboxes/{id}/delegates` — list users with access to this mailbox
  - `POST /mailboxes/{id}/delegates` — grant user access
    - Request body: `{ "user_id": "...", "permissions": ["mail:read", "mail:send"] }`
    - Creates scoped RBAC assignment for the user on `mailbox:<address>`
    - Requires `mail:delegate` permission on the mailbox
  - `DELETE /mailboxes/{id}/delegates/{userId}` — revoke user access
    - Removes scoped RBAC assignment
    - Requires `mail:delegate` permission on the mailbox

### 8B-05: Admin API — API Keys (Admin View)
- [ ] `services/api/src/admin_api/routes/apikeys.py`
  - `GET /users/{id}/apikeys` — list API keys for a user (admin view)
    - Returns: name, key_prefix, allowed_protocols, created_at, last_used_at, expires_at, is_active
    - Requires `apikey:admin` permission (or own user with `apikey:list`)
  - `DELETE /users/{id}/apikeys/{keyId}` — revoke API key (admin action)
    - Sets is_active = false
    - Requires `apikey:admin` permission (or own user with `apikey:revoke`)
  - Self-service endpoints (for the authenticated user):
    - `POST /me/apikeys` — create own API key
      - Request body: `{ "name": "Thunderbird", "allowed_protocols": ["smtp", "imap"], "expires_at": "..." }`
      - Response includes full key (`ms_<random32>`) — shown only once
      - Requires `apikey:create` (included in `mailbox_user` role)
    - `GET /me/apikeys` — list own API keys
    - `DELETE /me/apikeys/{keyId}` — revoke own API key

### 8B-06: Admin API — Queue
- [ ] `services/api/src/admin_api/routes/queue.py`
  - `GET /queue/stats` — queue statistics (count by status, oldest entry, etc.)
  - `GET /queue/messages` — queue message list (pagination, status filter)
    - Includes `from_mailbox_id` and resolved mailbox address in response
    - Requires `mailbox:list` permission to view queue across all mailboxes
  - `GET /queue/messages/{id}` — message detail (retry history included)
  - `POST /queue/messages/{id}/retry` — force retry
  - `DELETE /queue/messages/{id}` — delete from queue
  - `POST /queue/flush` — flush all deferred to immediate retry

### 8B-07: Admin API — Health
- [ ] `services/api/src/admin_api/routes/health.py` extension
  - `GET /health` — full system status
    ```json
    {
      "status": "healthy",
      "services": {
        "postgres": {"status": "up", "latency_ms": 2},
        "redis": {"status": "up", "latency_ms": 1},
        "smtp_inbound": {"status": "up", "connections": 5},
        "smtp_outbound": {"status": "up", "queue_size": 12},
        "imap": {"status": "up", "sessions": 3},
        "filter": {"status": "up", "processed_today": 142}
      },
      "uptime": "3d 14h 22m"
    }
    ```
  - `GET /health/ready` — k8s readiness probe (simple 200/503)
  - `GET /health/live` — k8s liveness probe

### 8B-08: Admin API — Config
- [ ] `services/api/src/admin_api/routes/config.py` — config management
  - `GET /config/{namespace}` — query config by namespace (e.g., `server`, `aliases`, `filters`)
  - `PUT /config/{namespace}/{key}` — update config value
  - Config stored in PostgreSQL `server_config` table
  - On change, publish event to Kafka `config.changes` topic → services reflect in real-time
  - Store config change history (who, when, from what value to what value)
  - Core API called by Dashboard

### 8B-09: Auth / Permissions
- [ ] Admin API auth: JWT Bearer token
  - `Authorization: Bearer <jwt>`
  - Verify RBAC permissions from token (no simple role enum — use RBAC policy evaluation)
- [ ] Permission enforcement:
  - All endpoints protected by RBAC middleware
  - Each endpoint declares required action (e.g., `users:create`, `mailbox:list`, `config:update`)
  - Middleware evaluates user's effective permissions against required action + resource
- [ ] `/internal/*` endpoints accessible only within Docker network (blocked at API Gateway)

### 8B-10: CLI Tools
- [ ] `mail-server hash-password`
  - Interactive: enter password → output Argon2id hash
  - `--password` option for non-interactive use
- [ ] `mail-server generate-dkim --domain <domain> --selector <selector>`
  - RSA key pair generation → file save + DNS TXT record value output
- [ ] `mail-server check-dns --domain <domain>`
  - Check MX, SPF, DKIM, DMARC, PTR records
  - PASS/FAIL output per item
  - Improvement suggestions (record value examples)
- [ ] `mail-server create-user --username <name> --email <email>`
  - Interactive password input
  - Create user directly in DB (works without API server)
  - Auto-creates personal Mailbox for the user
- [ ] `mail-server create-mailbox --address <address> --type <shared|system> [--quota <bytes>]`
  - Create shared or system mailbox directly in DB
- [ ] `mail-server list-mailboxes [--domain <domain>] [--type <type>]`
  - List mailboxes with optional filters
- [ ] `mail-server create-apikey --user <user_id> --name <label> [--protocols smtp,imap] [--expires <date>]`
  - Generate API key for a user
  - Output full key (`ms_<random32>`) — displayed once
- [ ] `mail-server queue-status`
  - Queue statistics output (pending, deferred, failed, sent counts)
- [ ] `mail-server migrate`
  - Run Alembic migration (upgrade head)

### Tests (Track 8B)
| ID | Type | Target | Verification |
|----|------|--------|--------------|
| 8B-T01 | unit | API | GET /users pagination (offset, limit) |
| 8B-T02 | unit | API | GET /users status filter |
| 8B-T03 | unit | API | Queue statistics computation logic |
| 8B-T04 | unit | auth | RBAC-permitted token → endpoint access allowed |
| 8B-T05 | unit | auth | Unpermitted token → other user's info access → 403 |
| 8B-T06 | unit | auth | No token → 401 |
| 8B-T07 | unit | CLI | hash-password → valid Argon2id hash |
| 8B-T08 | unit | CLI | check-dns → per-record check results (mock DNS) |
| 8B-T09 | unit | Config | GET /config/{namespace} → config retrieval |
| 8B-T10 | unit | Config | PUT /config/{namespace}/{key} → config update + Kafka event published |
| 8B-T11 | unit | i18n | Accept-Language: ko → error messages in Korean |
| 8B-T12 | unit | i18n | Accept-Language: en → error messages in English |
| 8B-T13 | unit | i18n | No Accept-Language → fallback to en |
| 8B-T14 | unit | Mailboxes | POST /mailboxes → shared mailbox created |
| 8B-T15 | unit | Mailboxes | GET /mailboxes → list with pagination and type filter |
| 8B-T16 | unit | Mailboxes | PATCH /mailboxes/:id → quota updated |
| 8B-T17 | unit | Mailboxes | DELETE /mailboxes/:id → is_active set to false |
| 8B-T18 | unit | Delegation | POST /mailboxes/:id/delegates → RBAC assignment created |
| 8B-T19 | unit | Delegation | DELETE /mailboxes/:id/delegates/:userId → RBAC assignment removed |
| 8B-T20 | unit | ApiKeys | GET /users/:id/apikeys → key list (admin) |
| 8B-T21 | unit | ApiKeys | POST /me/apikeys → key created, full key returned once |
| 8B-T22 | unit | ApiKeys | DELETE /me/apikeys/:keyId → key deactivated |
| 8B-T23 | unit | CLI | create-mailbox → mailbox row in DB |
| 8B-T24 | unit | CLI | create-apikey → key generated and hash stored |
| 8B-T25 | integ | API | CRUD full flow: user create → query → update → deactivate |
| 8B-T26 | integ | API | User create → personal mailbox auto-created |
| 8B-T27 | integ | API | Queue operations: flush → all deferred become pending |
| 8B-T28 | integ | Health | /health → all service statuses included |
| 8B-T29 | integ | Config | Config change → Kafka config.changes event received |
| 8B-T30 | integ | Mailboxes | Mailbox CRUD full flow: create shared → list → update quota → deactivate |
| 8B-T31 | integ | Delegation | Grant delegate → user can SELECT mailbox via IMAP |
| 8B-T32 | integ | ApiKeys | Create API key → authenticate SMTP with key → success |

---

## Track 8C: Monitoring & Security Hardening

### 8C-01: Structured Logging Enhancement
- [ ] Apply consistent JSON log format across all services
  ```json
  {
    "timestamp": "2026-01-01T00:00:00Z",
    "level": "info",
    "service": "smtp-inbound",
    "session_id": "abc-123",
    "correlation_id": "xyz-789",
    "event": "message_received",
    "sender": "user@example.com",
    "recipients": ["me@mydomain.com"],
    "mailbox_id": "uuid-of-target-mailbox",
    "size": 1234,
    "duration_ms": 56
  }
  ```
- [ ] correlation_id: trace full processing lifecycle of a single mail
  - SMTP receive → filter → store → IMAP fetch all share the same ID
- [ ] Runtime log level change (via Redis Pub/Sub signal)

### 8C-01b: Sensitive Data Masking in Logs
- [ ] All services MUST mask sensitive data before logging:
  - **Passwords:** Never log plaintext passwords. Log `"credential": "***"` instead.
  - **API keys:** Log only the prefix (first 8 chars): `"apikey": "ms_a1b2c***"`
  - **SASL credentials:** Mask the base64 payload in AUTH PLAIN/LOGIN: `"sasl_data": "***"`
  - **OIDC tokens:** Never log access_token, refresh_token, or id_token values.
    Log token type and expiry only: `"token_type": "Bearer", "expires_in": 3600`
  - **JWT tokens:** Log only the header (alg, typ) and claims (sub, exp, iss), never the signature
  - **Session cookies:** Never log cookie values. Log cookie name and presence only.
  - **Client secrets:** Never log OIDC client_secret values.
- [ ] Implementation: shared `mask_sensitive()` utility in `libs/mail-common/src/mail_common/logging.py`
  - Accepts a dict and returns a copy with sensitive fields masked
  - Field detection: match against a configurable denylist of field names
    (`password`, `credential`, `secret`, `token`, `key`, `authorization`, `cookie`)
  - Applied automatically in the structured logging formatter

### 8C-02: Metrics Collection
- [ ] Per-service internal counter collection:
  - **SMTP Inbound:** connection count, message count, rejection count, byte count, average processing time
  - **SMTP Outbound:** send count, success/failure/retry, queue length, average send time
  - **IMAP:** active session count, FETCH count, IDLE session count
  - **Filter:** processed count, spam verdict count, average filter time
  - **Auth:** login attempt count, success/failure, per-provider stats
- [ ] **Mailbox-level metrics:**
  - Storage used (used_bytes) per mailbox
  - Message count per mailbox
  - Last activity timestamp per mailbox
  - Exposed via `GET /mailboxes/{id}` detail and `GET /metrics` endpoint
- [ ] Exposure method (one or more):
  - `/metrics` endpoint (Prometheus format)
  - JSON log periodic output (30-second interval)
  - Store metrics in Redis (query via API)

### 8C-03: Rate Limiting
- [ ] SMTP Inbound:
  - Per-IP connection limit (default 10/min)
  - Per-IP message limit (default 30/min)
  - Global concurrent connection limit (default 100)
  - On limit exceeded: `421 Too many connections` or `452 Too many recipients`
- [ ] SMTP Outbound:
  - Per-user send limit (default 100/hour)
  - **Per-mailbox send limit** (default 200/hour) — shared mailboxes may have higher limits
  - On limit exceeded: `452 Too many messages`
  - Rate limit key: `rate:smtp:mailbox:{address}:messages`
- [ ] IMAP:
  - Per-IP auth failure limit (5 failures / 5 min)
  - On exceeded: temporary block (15 min)
- [ ] Implementation: Redis INCR + EXPIRE (sliding window)
  ```
  rate:smtp:ip:1.2.3.4:connections → INCR, EXPIRE 60
  rate:smtp:ip:1.2.3.4:messages → INCR, EXPIRE 60
  rate:smtp:user:{user_id}:messages → INCR, EXPIRE 3600
  rate:smtp:mailbox:{address}:messages → INCR, EXPIRE 3600
  rate:imap:ip:1.2.3.4:auth_failures → INCR, EXPIRE 300
  ```
- [ ] All limit values configurable via config

### 8C-04: Security Hardening
- [ ] Open Relay prevention:
  - SMTP Inbound (25): accept only managed domain recipients
  - SMTP Outbound (587): AUTH required, only authenticated user's mailbox addresses allowed in FROM
- [ ] TLS hardening:
  - Remove weak protocols (SSLv3, TLS 1.0, 1.1)
  - Allow only strong cipher suites
  - HSTS header (Admin API)
- [ ] Header sanitization:
  - Strip internal IPs from Received headers (on outbound)
  - Minimize server version info exposure
- [ ] Size limits:
  - Max message size (default 25MB, configurable)
  - Max recipient count (default 100, configurable)
  - Max header size (default 64KB)
- [ ] SMTP Smuggling prevention:
  - Reject `\n.\n` (LF-only DATA termination)
  - Require `\r\n.\r\n` (CRLF)
- [ ] **API key security:**
  - API key rotation recommendation: warn when key is older than 90 days (configurable)
  - Key expiry enforcement: expired keys (past `expires_at`) are rejected at auth time
  - Revoked key cleanup: periodic job to purge long-inactive revoked keys from DB

### 8C-05: Graceful Shutdown Enhancement
- [ ] On SIGTERM for all services:
  - Stop accepting new connections
  - Wait for existing connections to complete (30-second timeout)
  - Clean up DB/Redis connections
  - Exit code 0

### Tests (Track 8C)
| ID | Type | Target | Verification |
|----|------|--------|--------------|
| 8C-T01 | unit | logging | JSON log output format validation |
| 8C-T02 | unit | logging | correlation_id propagation |
| 8C-T03 | unit | metrics | Counter increment + query |
| 8C-T04 | unit | metrics | Mailbox-level storage metric accuracy |
| 8C-T05 | unit | Rate Limit | Per-IP connection limit → reject on exceeded |
| 8C-T06 | unit | Rate Limit | Sliding window expiry → allow again |
| 8C-T07 | unit | Rate Limit | Per-user send limit |
| 8C-T08 | unit | Rate Limit | Per-mailbox send limit |
| 8C-T09 | unit | Rate Limit | Auth failure count → temporary block |
| 8C-T10 | unit | security | Non-managed domain RCPT TO → `550 Relay denied` |
| 8C-T11 | unit | security | Send attempt without AUTH → `530` |
| 8C-T12 | unit | security | Message size exceeded → `552` |
| 8C-T13 | unit | security | SMTP Smuggling: `\n.\n` → rejected |
| 8C-T14 | unit | security | Expired API key → auth rejected |
| 8C-T15 | unit | security | Revoked API key → auth rejected |
| 8C-T16 | integ | Rate Limit | Redis-based rate limit: limit → wait → allow |
| 8C-T17 | integ | Shutdown | SIGTERM → in-progress sessions complete → clean exit |
| 8C-T18 | integ | metrics | Mail processed → counters incremented |
| 8C-T19 | integ | metrics | Mailbox storage metric updated after mail delivery |
| 8C-T20 | e2e | full | Production scenario: receive + send + IMAP + filter full flow |

---

## Acceptance Criteria

- [ ] Admin Dashboard: Access `http://localhost:3000` in browser → login → view system status
- [ ] Admin Dashboard: Add domain → DNS verification → create user (+ auto mailbox) → create alias — full flow works
- [ ] Admin Dashboard: Mailbox management — create shared mailbox, set quota, view usage, deactivate
- [ ] Admin Dashboard: API key management — create key (shown once), list keys, revoke key
- [ ] Admin Dashboard: Mailbox delegation — grant/revoke user access to shared mailbox
- [ ] Admin Dashboard: Settings page — change server mode → Kafka event published → service reflects
- [ ] Admin Dashboard: Language switcher — toggle between Korean and English, all UI text updates
- [ ] Admin Dashboard: All pages use i18n translation keys — no hardcoded strings
- [ ] Admin API: JWT auth + RBAC for user/queue/domain/config/mailbox/apikey CRUD operations
- [ ] Admin API: `PUT /config/{namespace}/{key}` → DB save + Kafka `config.changes` published
- [ ] Admin API: `Accept-Language: ko` → error messages in Korean
- [ ] Admin API: Mailbox CRUD — POST/GET/PATCH/DELETE /mailboxes endpoints work
- [ ] Admin API: Delegation — POST/DELETE /mailboxes/:id/delegates endpoints work
- [ ] Admin API: API key admin — GET/DELETE /users/:id/apikeys endpoints work
- [ ] Admin API: RBAC enforces permissions — unpermitted user gets 403
- [ ] CLI: `mail-server check-dns --domain example.com` → PASS/FAIL output
- [ ] CLI: `mail-server create-mailbox` → mailbox created in DB
- [ ] CLI: `mail-server create-apikey` → key generated and displayed once
- [ ] Rate Limiting: Same IP 10+ connections → 421 rejection
- [ ] Rate Limiting: Mailbox outbound rate limit enforced
- [ ] Open Relay prevention: relay attempt to non-managed domain → 550 rejection
- [ ] API key expiry enforcement: expired key → auth failure
- [ ] Structured JSON logs + correlation_id traces full mail processing flow
- [ ] SIGTERM → graceful shutdown (in-progress sessions complete before exit)
- [ ] `pytest` all tests pass (unit + integration + e2e)
- [ ] `vitest` Dashboard tests pass (including mailbox management, API key management, i18n switching tests)
- [ ] Docker Compose full stack startup → all services healthy (dashboard included)
