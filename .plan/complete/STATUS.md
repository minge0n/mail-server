# Project Status — mail-server

> **Historical snapshot only.**
> This file reflects a pre-implementation planning state and is not the current source of truth.
> Use `AGENTS.md` and active files under `.plan/` for the current project state.

**Last updated:** 2026-03-05

---

## 1. Current Phase

```
[x] Design/plan documents
[x] Plan audit (25 initial fixes + full triage of 18 audit reports, ~400+ findings)
[x] RBAC system design + full plan integration
[x] Mailbox separation + API key design
[x] i18n design (ko + en)
[ ] Implementation start  ← here
[ ] MVP complete
[ ] Full completion
```

- This section is retained as historical context and no longer describes the current repository.

---

## 2. Repository File Status

```
mail-server/
├── .gitignore
├── .python-version          # Python 3.12
├── AGENTS.md                # Project spec + agent instructions
├── README.md                # Project introduction
├── references/              # Reference materials (RFCs, etc.)
└── .plan/complete/          # Historical design documents snapshot
    ├── STATUS.md            # ← This file (status document)
    ├── README.md            # Plan index + reading guide
    └── (16 plan documents)
```

Code directories now exist in the repository; this historical file predates implementation.

---

## 3. Key Design Decisions (Immutable)

Agents must never change these decisions during implementation.

| # | Decision | Rationale |
|---|----------|-----------|
| D1 | Kafka (KRaft) — not Redis Streams | Durability, consumer groups, partition-based scaling |
| D2 | Config in DB (`server_config`) + Dashboard UI | Eliminates YAML file editing |
| D3 | Config change propagation: Kafka `config.changes` topic | All services reflect changes in real-time |
| D4 | Auth providers: 2 types only — Local + generic OIDC | Keycloak handled via OIDC settings (no dedicated adapter) |
| D5 | Dashboard is Admin/ops only | Webmail/end-user mailbox UI is out of scope |
| D6 | RBAC: AWS IAM-like (Role-Policy, Explicit Deny > Allow > Implicit Deny) | No `role: admin\|user` field |
| D7 | Python 3.12+ asyncio + uv workspace monorepo | Per-service independent containers |
| D8 | Dashboard: React + Chakra UI + TypeScript + Vite + TanStack Query | — |
| D9 | Mailbox is a first-class entity, separate from User | Personal, shared, and system types. EmailAlias points to Mailbox (not User). User creation auto-creates personal Mailbox |
| D10 | API keys for SMTP/IMAP app passwords | Format: `ms_<random 32>`, Argon2id hashed. Scoped to allowed protocols. Enables RBAC-aware SMTP/IMAP auth |
| D11 | i18n: Korean (ko) + English (en) | Dashboard via react-i18next, API via Accept-Language header, User.preferred_language field |

---

## 4. Completed Work

### 4a. Plan Documents (16 plan docs + 2 agent prompts)

All plan documents are written with consistent cross-references.

- Historical snapshot counts from the former `.plans/` layout are retained here for archival context only.

### 4b. Plan Audit — 25 Initial Fixes + Full Audit Triage (see 4f)

| # | File | Fix |
|---|------|-----|
| 1 | `spam-filter.md` | "Redis Stream" → "Kafka topic" |
| 2 | `phase01-foundation.md` | Added RBAC models to User model |
| 3 | `phase01-foundation.md` | Added `provider_name` + unique constraint to AuthProviderLink |
| 4 | `auth-system.md` | Added `provider_name` field + unique constraint |
| 5 | `overview.md` | Fixed Phase 5 sub-track count + added Gantt P5C |
| 6 | `project-structure.md` | Removed `keycloak.py` |
| 7 | `testing-strategy.md` | Removed `test_keycloak_provider.py`, added KafkaContainer fixture |
| 8 | `docker-deploy.md` | `VITE_API_URL` → `/api` + nginx proxy |
| 9 | `docker-deploy.md` | Defined `mail-internal` Docker network |
| 10 | `docker-deploy.md` | Added env var prefix convention note |
| 11 | `docker-deploy.md` | Added `KAFKA_KRAFT_CLUSTER_ID` env var |
| 12 | `docker-deploy.md` | Added healthchecks for all services |
| 13 | `docker-deploy.md` | filter → `depends_on: kafka` |
| 14 | `docker-deploy.md` | `.env.example` plan + admin bootstrap env vars |
| 15 | `testing-strategy.md` | Keycloak → generic OIDC fix |
| 16 | `phase01-foundation.md` | `ConfigHistory` model (for Phase 8B audit trail) |
| 17 | `phase01-foundation.md` | `ServerConfigCreate/Response` schemas |
| 18 | `phase03-tls-delivery.md` | alias/catch-all → Phase 5 dependency note |
| 19 | `phase01-foundation.md` | `F1-06b: config.changes` hot-reload pattern |
| 20 | `phase01-foundation.md` | `F1-13: admin bootstrap` (env var + CLI) |
| 21 | `00-mvp-dashboard.md` | Expanded 56 → 463 lines (task IDs, test IDs, 4 tracks) |
| 22 | `AGENTS.md` | Added RBAC section, removed `role` field |
| 23 | historical `README.md` | Refreshed doc index (added agent prompts, updated line counts/stats) |
| 24 | `references/rfcs/meta/manifest.yml` | Synced manifest to local RFC library; added missing RFC entries; restored missing `rfc2971.txt` |
| 25 | `AGENTS.md` | Kafka topic name in diagram: `mail.delivery` → `mail.filtered` |

### 4c. RBAC System Integration — 8 Items Completed

| # | File | Change |
|---|------|--------|
| 1 | `rbac-system.md` | 1285 lines — full RBAC design (already existed) |
| 2 | `phase01-foundation.md` | Added RBAC models/schemas/seed data |
| 3 | `auth-system.md` | Removed `role` field, added RBAC reference |
| 4 | `phase05-auth-users.md` | Added Track 5C (RBAC Engine): 7 tasks, 28 tests |
| 5 | `overview.md` | Added Phase 5C dependency graph/Gantt/milestones |
| 6 | `phase08-ops.md` | 8A-12: RBAC management page + 5 tests |
| 7 | `00-mvp-dashboard.md` | JWT roles array, `require_any_role()`, RBAC migration strategy |
| 8 | `AGENTS.md` | Replaced permission management section with RBAC |

### 4d. Mailbox Separation + API Key Design

- **Mailbox** promoted to first-class entity, separate from User
- **EmailAlias** now references Mailbox instead of User (`EmailAlias.mailbox_id → Mailbox`)
- **ApiKey** model added for SMTP/IMAP app-specific passwords
- **RBAC extended** to cover SMTP/IMAP at the mailbox level (`mail:read`, `mail:send`, `mail:manage`, `mail:delegate`)
- **New built-in role** `mailbox_user` auto-assigned to all users
- **UserRole scope** extended to include `mailboxes` array

### 4e. i18n Design (Korean + English)

- Dashboard: react-i18next with `apps/dashboard/src/i18n/locales/{ko,en}.json`
- API: `Accept-Language` header support for localized error/validation messages
- User model: `preferred_language` field (`ko` | `en`, default: `en`)
- Language switcher in dashboard header

### 4f. Plan Audit Triage & Fix Cycle (18 audit reports, ~400+ findings)

**Audit reports:** 18 reports in `.report/plan/` from multiple AI auditors. All 18 read and triaged.

**Batches completed (1-9, 11a-11e):**

| Batch | Scope | Files Changed | Key Fixes |
|-------|-------|---------------|-----------|
| 1 | SMTP Critical | `phase02-core-services.md` | Port 25 state machine (unauthenticated MAIL FROM), SASL PLAIN 3-field (RFC 4616), EHLO extension list, 530 response code, EHLO-after-STARTTLS reset |
| 2 | IMAP Critical+Major | `phase04-client-access.md` | IMAP4rev2 dual-mode (ENABLE, `\Recent` conditional), STATUS/APPEND/ENABLE commands, NAMESPACE slot order (RFC 2342), MOVE no `\Deleted` (RFC 6851), UID EXPUNGE (RFC 4315), SASL PLAIN 3-field |
| 3 | Security Critical | `phase06-email-security.md` | SPF expanded (HELO fallback, `ptr`/`exists`, `redirect=`, 10-DNS-lookup + void limit), DKIM rejects rsa-sha1 (RFC 8301), DMARC rewritten (Organizational Domain + PSL, aspf/adkim, subdomain policy, pct=, Auth-Results stripping) |
| 4 | RBAC Critical+Major | `rbac-system.md` | Two-pass evaluation (deny ignores scope, allow checks scope), variable syntax standardized (`${own_mailboxes}`, `${user.id}`, `${user.primary_email}`), fail-closed scope matching, domain_admin escalation prevention, effective-permissions endpoint |
| 5 | Infrastructure Critical | `phase01-foundation.md`, `docker-deploy.md` | FK ON DELETE table (18 FKs), 17 DB indexes, Kafka topic config (partitions, retention, schemas), config.changes broadcast pattern, Docker network fix, health checks (Python urllib), Redis password, REDIS_URL |
| 6 | Auth/JWT Critical | `phase02-core-services.md`, `auth-system.md`, `00-mvp-dashboard.md` | HS256→RS256, JWT 24hr→15min, refresh token flow (httpOnly cookie, rotation), aud/iss claims, localStorage→in-memory, CSRF protection, silent refresh |
| 7 | SMTP Major | `phase03-tls-delivery.md` | Received header (RFC 5321 §4.4), Return-Path header, Auth-Results stripping, postmaster@/abuse@ auto-creation |
| 9 | Auth/OIDC Major | `phase05-auth-users.md`, `auth-system.md` | GitHub OAuth2 handling (no ID token, /user/emails), algorithm restriction (reject none/HS*), OIDC nonce verification (REQUIRED not optional), redirect_uri allowlist validation, email_verified check before auto-link |
| RBAC seed | Variable fix | `phase01-foundation.md`, `phase02-core-services.md` | `${own}` → `${own_mailboxes}` and `${user.id}:*` across all seed data references |
| 11a | Phase 7 Major | `phase07-advanced.md` | Retry 17hr→5.5 days (RFC 5321 §4.5.4.1), DSN null envelope sender (MAIL FROM:<>), DSN required fields (Arrival-Date, Last-Attempt-Date, Original-Recipient, Enhanced Status Codes), alias loop detection (max depth 10), quota enforcement on delivery, MIME-Version header, RFC 2047 encoded-word handling, SMTP PIPELINING (RFC 2920) |
| 11b | Redis Pub/Sub | `phase03-tls-delivery.md`, `phase07-advanced.md`, `project-structure.md` | Standardized channel format to `mailbox:{mailbox_id}:new` across all docs |
| 11c | MVP/Infra | `00-mvp-dashboard.md`, `phase01-foundation.md`, `docker-deploy.md` | `require_any_role()`→`require_dashboard_access()` (admin-only enforcement), removed runtime `/config/seed` endpoint, config.example.yaml→seed reference doc, port 465 added, nginx `/auth/` proxy rule |
| 11d | Filter/Ops | `spam-filter.md`, `phase08-ops.md` | Per-filter execution timeout (asyncio.wait_for, 10s default), sensitive data masking in logs (passwords, API keys, OIDC tokens, SASL credentials) |
| 11e | Cross-doc drift | `phase05-auth-users.md`, `phase04-client-access.md`, `auth-system.md` | API key admin permission `apikey:list`→`apikey:admin`, alias limit model `User.max_aliases`→`Mailbox.max_aliases`, unified `/internal/verify-credentials` (removed `/internal/verify-apikey`) |

**Summary statistics:**
- 18 audit reports read (all)
- ~400+ findings triaged
- 15 plan files edited
- Batches completed: 1-7, 9, 11a-11e (Batch 8/10 had no actionable items after dedup)

### 4g. Plan Fix Round — 2026-03-05 (Source: .report/plan/plan-verification-opencode.md)

**Audit report:** 1 report (OpenCode / Gene Hartley), 16 findings (0 Critical, 12 Major, 3 Minor, 1 Suggestion in gap analysis).

| # | Finding ID(s) | File(s) | Fix | Status |
|---|--------------|---------|-----|--------|
| 1 | F-001 | `IMPLEMENTATION-PROMPT.md` | JWT algorithm `HS256` → `RS256` in MVP-A track (aligns with auth-system.md, 00-mvp-dashboard.md, phase02) | FIX |
| 2 | F-002 | `IMPLEMENTATION-PROMPT.md` | Admin bootstrap env vars `ADMIN_EMAIL`/`ADMIN_PASSWORD` → `MAIL_ADMIN_EMAIL`/`MAIL_ADMIN_PASSWORD` (aligns with 00-mvp-dashboard.md, phase01, docker-deploy.md) | FIX |
| 3 | F-003 | `phase01-foundation.md` | Removed `max_aliases` from User model; added `max_aliases` to Mailbox model (aligns with auth-system.md Mailbox definition and batch 11e fix) | FIX |
| 4 | F-004 | `phase02-core-services.md` | `/internal/verify-credentials` request shape updated to `{username, credential, protocol, credential_type}` (aligns with auth-system.md canonical contract) | FIX |
| 5 | F-005 | `phase01-foundation.md` | `MailMessage` schema: `recipients` changed from `list[str]` to `list[dict]` with mailbox_id/folder; `raw_ref`→`raw` (base64); `raw_size`→`size` (aligns with phase03 3B-01) | FIX |
| 6 | F-006, F-016 | `phase01-foundation.md`, `project-structure.md` | `mail.filtered` consumer group removed (`delivery-group` → audit/replay only); added note clarifying filter stores directly to DB; updated project-structure.md inter-service table | FIX |
| 7 | F-007 | `phase03-tls-delivery.md` | REJECT handling: removed incorrect "SMTP session returns 550" claim; clarified that rejection is post-acceptance (async via Kafka), stored as rejected + optional bounce DSN | FIX |
| 8 | F-008 | `phase03-tls-delivery.md` | Added bare `RCPT TO:<Postmaster>` (no domain) handling per RFC 5321 §4.5.1; added test 3B-T16b | FIX |
| 9 | F-009 | `phase04-client-access.md` | Added non-synchronizing literal `{n+}` parsing to IMAP parser spec (LITERAL+, RFC 7888); added test 4A-T02b | FIX |
| 10 | F-010 | `phase08-ops.md` | Login page token storage: replaced ambiguous "httpOnly cookie or localStorage" with in-memory access token + httpOnly refresh cookie model (aligns with MVP-C-02) | FIX |
| 11 | F-011 | `docker-deploy.md` | Dashboard nginx `/auth/` proxy: `auth:8000` → `auth:8081` (matches auth service port in compose) | FIX |
| 12 | F-012 | `docker-deploy.md` | Filter healthcheck: replaced `http://localhost:8082/health` (no HTTP server) with heartbeat file-based check (`/tmp/filter-healthy` recency) | FIX |
| 13 | F-013 | `testing-strategy.md` | RBAC test fixture: `${user.primary_email}` → `${own_mailboxes}`, removed `condition` block, `apikey:*` → `apikey:${user.id}:*` (aligns with rbac-system.md) | FIX |
| 14 | F-014 | `auth-system.md` | API key verification: changed from user-email-based lookup + iterate all keys to prefix-based lookup (`key_prefix` first 8 chars) + hash verify (aligns with phase05 5D-03) | FIX |
| 15 | F-015 | — | RFC 2342 missing from local RFC library — not a plan document issue | DEFERRED |
| 16 | F-016 | — | Duplicate of F-006 (same `mail.filtered` consumer group issue) | DUPLICATE |

**Summary:**
- 16 findings triaged
- FIX: 14, DUPLICATE: 1, DEFERRED: 1
- 10 plan files edited: `IMPLEMENTATION-PROMPT.md`, `phase01-foundation.md`, `phase02-core-services.md`, `phase03-tls-delivery.md`, `phase04-client-access.md`, `phase08-ops.md`, `docker-deploy.md`, `project-structure.md`, `testing-strategy.md`, `auth-system.md`

### 4h. Plan Fix Round — 2026-03-05 (Source: .report/plan/plan-verification-gpt-5-2-codex.md)

**Audit report:** 1 report (gpt-5.2-codex / Gene Hartley), 12 findings (0 Critical, 9 Major, 3 Minor) + 5 gap analysis items.

| # | Finding ID | Severity | File(s) | Fix | Status |
|---|-----------|----------|---------|-----|--------|
| 1 | F-001 | Major | `IMPLEMENTATION-PROMPT.md` | User model: `email`+`is_active` → `username`, `primary_email`, `status` (aligns with phase01, auth-system) | FIX |
| 2 | F-002 | Major | `rbac-system.md`, `phase08-ops.md` | Removed `max_aliases` from User model diff, 8B-02 PATCH, and `users:update` action description (alias limits are per-Mailbox) | FIX |
| 3 | F-003 | Major | `spam-filter.md` | `IncomingMessage.recipients` → `list[dict]` with per-recipient `{address, mailbox_id, folder}`; `PipelineResult.mailbox_id` → `recipients: list[dict]`; removed redundant `resolved_mailboxes` from `FilterContext` | FIX |
| 4 | F-004 | Major | `phase02-core-services.md`, `phase04-client-access.md` | Removed PIPELINING from Phase 2 EHLO and Phase 4B EHLO (port 587 + 465); added notes pointing to Phase 7 Track 7D-05 | FIX |
| 5 | F-005 | Major | `phase04-client-access.md` | Removed IDLE and UNSELECT from connection banner, CAPABILITY response, and SELECTED state command list; added notes pointing to Phase 7A | FIX |
| 6 | F-006 | Major | `phase04-client-access.md`, `phase07-advanced.md` | Added basic SEARCH (4A-09) to Phase 4 with core search keys (RFC 3501 §6.4.4); added 8 unit tests + 1 integration test; updated Phase 7A-02 to note Phase 4 has basic SEARCH | FIX |
| 7 | F-007 | Major | `spam-filter.md` | REJECT semantics: removed "550 response" claim; clarified async rejection model (message stored as rejected, optional bounce DSN; references Phase 3) | FIX |
| 8 | F-008 | Major | — | DSN fields (Original-Recipient/Original-Envelope-Id) already marked "SHOULD when available"; full EHLO DSN extension is implementation scope | DEFERRED |
| 9 | F-009 | Major | `00-mvp-dashboard.md` | API key self-service: clarified canonical location is `/auth/me/apikeys` under auth service; Admin API proxies for dashboard convenience | FIX |
| 10 | F-010 | Minor | `phase02-core-services.md`, `phase04-client-access.md` | Added AUTH sequencing rules (RFC 4954 §4): 503 for AUTH during transaction, 503 for repeated AUTH | FIX |
| 11 | F-011 | Minor | `README.md` | Phase 5 track count: `A∥B∥C` → `A∥B∥C∥D` | FIX |
| 12 | F-012 | Minor | `project-structure.md` | Model naming: `Message, MailboxMessage` → `ImapFolderMessage` (aligns with phase01) | FIX |

**Gap analysis triage (all DEFERRED):**

| # | Gap | Reason |
|---|-----|--------|
| G-1 | DSN extension (ORCPT/ENVID/NOTIFY, RFC 3461) | Feature addition, not plan error; plan already uses "SHOULD when available" |
| G-2 | SMTP line/command length limits (RFC 5321 §4.5.3) | Implementation-level concern; plan doesn't contradict RFC |
| G-3 | SMTPUTF8 / internationalized email (RFC 6531/6855) | Feature gap; Korean i18n is for dashboard/API, not email addresses |
| G-4 | IMAP QUOTA extension (RFC 9208) | Feature addition; quota enforcement is server-side, clients function without it |
| G-5 | Local RFC library gaps (RFC 2342, 7888, 8301) | Reference maintenance, not plan correctness |

**Summary:**
- 12 findings triaged: FIX 11, DEFERRED 1
- 5 gap analysis items triaged: all DEFERRED
- 8 plan files edited: `IMPLEMENTATION-PROMPT.md`, `rbac-system.md`, `phase08-ops.md`, `spam-filter.md`, `phase02-core-services.md`, `phase04-client-access.md`, `phase07-advanced.md`, `00-mvp-dashboard.md`, `README.md`, `project-structure.md`

---

## 5. Implementation Order (for Agents)

When implementation instructions are given, follow this order.

### Phase 0: MVP (Dashboard First)

**Start with `00-mvp-dashboard.md`.**

MVP extracts only the minimum pieces needed for the Dashboard from the full Phase 1-8.
4 parallel tracks:

| Track | Content | Corresponding Phase |
|-------|---------|-------------------|
| **MVP-A** | Auth Minimal (Local login + JWT) | Phase 2B subset |
| **MVP-B** | Admin API (config CRUD + health) | Phase 8B subset |
| **MVP-C** | Admin Dashboard (React + Chakra UI + i18n) | Phase 8A subset |
| **MVP-D** | Admin Bootstrap (initial admin creation) | Phase 1 subset |

MVP code is **extended** in subsequent Phases (not rewritten).

**Important for MVP**: Mailbox model must be included in Phase 1 DB models. API key management can be deferred to Phase 5. i18n scaffolding (react-i18next setup + language switcher) should be part of MVP-C.

### Phase 1-8: Full Implementation

After MVP, follow the Phase order in `overview.md`.
Parallel tracks (A/B/C) within each Phase can run concurrently.

```
Implementation order:
  MVP → P1 → P2(A∥B∥C) → P3 → P4(A∥B) → P5(A∥B∥C) → P6(A∥B∥C) → P7(A∥B∥C) → P8(A∥B∥C)
```

### Documents to Read Before Starting Each Phase

| Task | Required Reading |
|------|-----------------|
| MVP implementation | `STATUS.md` → `00-mvp-dashboard.md` → `project-structure.md` |
| Phase 1 | `phase01-foundation.md` → `docker-deploy.md` → `testing-strategy.md` |
| Phase 2 | `phase02-core-services.md` → `auth-system.md` |
| Phase 3 | `phase03-tls-delivery.md` |
| Phase 4 | `phase04-client-access.md` |
| Phase 5 | `phase05-auth-users.md` → `rbac-system.md` → `auth-system.md` (includes Mailbox RBAC + API keys) |
| Phase 6 | `phase06-email-security.md` → `spam-filter.md` |
| Phase 7 | `phase07-advanced.md` |
| Phase 8 | `phase08-ops.md` → `rbac-system.md` (includes Mailbox admin pages + API key management UI) |

---

## 6. Warnings

1. **No code without user permission.** Do not write code without explicit permission.
2. **No YAML config.** Settings are DB + Dashboard UI. `config.seed.yaml` is for initial seeding only.
3. **No dedicated adapters like `keycloak.py`.** Keycloak is handled via generic OIDC settings only.
4. **No `role: admin|user` field.** All permissions use RBAC (Role-Policy).
5. **Dashboard is Admin-only.** Do not build webmail/end-user mailbox UI.
6. **Do not use Chakra UI MCP tools** (per user instruction).
7. **Mailbox is separate from User.** EmailAlias → Mailbox (not User). Personal mailbox auto-created on user creation.
8. **API keys use `ms_` prefix.** If SMTP/IMAP password starts with `ms_`, treat as API key auth.
