# AGENTS.md — mail-server

## Project Overview

A self-hosted mail server platform built on Python asyncio.
Uses a microservice architecture with SMTP inbound/outbound, IMAP, auth, and spam filter as independent services.
Deployed via Docker Compose with per-service independent scaling.

## Current State

- Core services (SMTP inbound/outbound, IMAP, auth, filter, API, dashboard) are implemented. See `.plan/STATUS.md` for the list of completed features and file locations.
- Enhancement plan documents are in `.plan/` — these cover security hardening, ARC, TLS-RPT, certificate management, and DNS tooling (Phases 1-5). Original foundational design plans were completed and removed after implementation.
- **Code files exist.** Further implementation begins only after user permission.

---

## Core Design Principles

1. **Scalable** — Per-service independent scaling, Kafka-based message pipeline
2. **Extensible** — Spam filter plugins, auth provider extensions
3. **Provider-agnostic auth** — Local + generic OIDC + generic SAML 2.0 SP support
4. **All-in-one** — Complete mail solution managing both incoming and outgoing
5. **Config via Dashboard** — Settings managed via Admin Dashboard (React), stored in DB instead of YAML files
6. **i18n** — Dashboard supports Korean (ko) and English (en); API returns localized error messages via `Accept-Language` header

## Absolute Rules

Agents must never violate the rules below.

| Rule | Description |
|------|-------------|
| **No code without user permission** | Do not write code without explicit permission |
| **No YAML config** | Settings are DB + Dashboard UI. `config.seed.yaml` is for initial seeding only |
| **No `keycloak.py`** | Keycloak is handled via generic OIDC settings. Do not create dedicated adapters/files |
| **No `role: admin\|user` field** | All permissions use RBAC (Role-Policy). No simple role enum |
| **Admin UI and Portal must stay separate** | Admin work lives under `/admin/*`; mailbox self-service lives under `/portal/*`; do not merge them into one mixed UI |
| **No webmail client** | Do not build full mailbox compose/read webmail functionality |
| **No IdP-specific SAML adapters** | Okta, Entra ID, ADFS, Shibboleth, OneLogin, etc. must use the same generic SAML provider implementation |
| **No Chakra UI MCP tools** | Do not use Chakra UI MCP tools (per user instruction) |

---

## Architecture

```
                    ┌──────────────────────────────────────────────────────┐
                    │                  Docker Compose                      │
                    │                                                      │
 Port 25 ──────────→│ smtp-inbound ─→ Kafka [mail.inbound] ─→ filter     │
                    │                                            │         │
 Port 587 ─────────→│ smtp-outbound ←─ Kafka [mail.outbound] ←──┘         │
 Port 465 ─────────→│ (implicit TLS)                             │         │
                    │      ↑                                     │         │
                    │      └── Kafka [mail.filtered] ────────────┘         │
                    │                                            ↓         │
 Port 993 ─────────→│ imap ────────────────────────────→ PostgreSQL       │
                    │                                            ↑         │
 Port 3000 ────────→│ dashboard (Admin ERP + User Portal)       │         │
                    │      ↓                                     │         │
 Port 8080 ────────→│ api ──────→ auth ──────────────────────────┘         │
                    │              │                                        │
                    │              ├── Local (Argon2)                       │
                    │              ├── OIDC (Google, Keycloak, GitHub, ...) │
                    │              ├── SAML (Okta, Entra ID, ADFS, ...)     │
                    │              └── API Keys (SMTP/IMAP app passwords)  │
                    │                                                      │
                    │  Kafka (message pipeline)   Redis (cache + Pub/Sub)  │
                    └──────────────────────────────────────────────────────┘
```

## Service List

| Service | Role | Port | Scaling |
|---------|------|------|---------|
| `smtp-inbound` | Receive external mail, initial validation | 25 | Horizontal (stateless) |
| `smtp-outbound` | Send mail, queue processing, retries | 587, 465 | Horizontal (Kafka consumer) |
| `imap` | Mail client access | 993 | Horizontal (session-based) |
| `auth` | User authentication/management, OIDC integration | Internal | Horizontal (stateless) |
| `filter` | Spam filter pipeline | Internal | Horizontal (Kafka consumer) |
| `api` | Admin REST API (dashboard backend) | 8080 | Horizontal (stateless) |
| `dashboard` | Admin ERP + mailbox self-service portal (React + Chakra UI) | 3000 | Static file serving |

## Tech Stack

### Backend
- **Language:** Python 3.12+, asyncio
- **Package management:** uv (workspace monorepo)
- **Database:** PostgreSQL 16+ (asyncpg, SQLAlchemy 2.0 async)
- **Message broker:** Apache Kafka (KRaft mode, aiokafka)
- **Cache / Pub/Sub:** Redis 7+ (cache, rate limiting, IMAP IDLE notifications)
- **Auth:** Argon2id (local), generic OIDC, generic SAML 2.0 SP, API keys
- **API framework:** FastAPI + Uvicorn
- **ORM:** SQLAlchemy 2.0 (async) + Alembic
- **TLS:** stdlib ssl + Let's Encrypt

### Frontend (Dashboard App)
- **Framework:** React 18+
- **UI library:** Chakra UI
- **Language:** TypeScript
- **Build:** Vite
- **State management:** TanStack Query (server state)
- **i18n:** react-i18next (ko, en)

### Infra / DX
- **Deploy:** Docker Compose (per-service containers)
- **Linter/Formatter:** ruff (Python), ESLint + Prettier (TS)
- **Type checking:** mypy strict (Python), TypeScript strict
- **Testing:** pytest + pytest-asyncio + testcontainers, Vitest (TS)

---

## Kafka vs Redis Role Separation

| Role | Technology | Reason |
|------|-----------|--------|
| Mail pipeline (inbound→filter→delivery) | **Kafka** | Durability, replay, consumer groups, partition-based scaling |
| Outbound queue (outbound, retry, bounce) | **Kafka** | Prevent message loss, exactly-once processing |
| Config change events | **Kafka** | Topic `config.changes` → all services consume |
| Cache (DNS, config, sessions) | **Redis** | Low latency, TTL-based expiration |
| Rate limiting | **Redis** | INCR + EXPIRE, sliding window |
| IMAP IDLE new mail notifications | **Redis Pub/Sub** | Real-time, low latency, simple |

### Kafka Topics

| Topic | Producer | Consumer | Purpose |
|-------|----------|----------|---------|
| `mail.inbound` | smtp-inbound | filter | Deliver inbound mail |
| `mail.filtered` | filter | delivery worker | Filtered mail |
| `mail.outbound` | api / smtp-outbound | smtp-outbound | Outbound requests |
| `mail.bounce` | smtp-outbound | delivery worker | Bounce mail |
| `config.changes` | api | all services | Config change notifications |

## Configuration Management

**Managed via DB + Dashboard, not YAML files.**

- Settings stored in PostgreSQL `server_config` table
- Changed via Dashboard UI (admin routes)
- CRUD through API
- On change, events published to Kafka `config.changes` topic → services reflect in real-time
- Environment variables: infrastructure-level only (DB connection, Kafka address, JWT secret, etc.)
- Initial boot: if DB is empty, seed data loaded from `config.seed.yaml`

### Items Manageable from Admin Dashboard
- **Server mode:** inbound-only / outbound-only / both
- **Domains:** add/delete, DNS verification status
- **Users:** create/deactivate, password reset
- **Mailboxes:** create/delete shared mailboxes, quota management, access control
- **Filters:** enable/disable filters, adjust weights and thresholds
- **Relay:** relay server settings (SES, Mailgun, etc.)
- **Queue:** outbound queue monitoring, force retry, delete
- **API Keys:** view/revoke user API keys (admin)
- **System:** service status, metrics, log level
- **Language:** i18n settings (ko/en)

---

## Directory Structure

Below is the project directory structure.

```
mail-server/
├── AGENTS.md
├── README.md
├── pyproject.toml                # uv workspace root (Python)
├── docker-compose.yml
├── docker-compose.dev.yml
├── config.seed.yaml              # Initial seed data (used only when DB is empty)
├── libs/
│   └── mail-common/              # Python shared library
│       ├── pyproject.toml
│       └── src/mail_common/
│           ├── models/           # SQLAlchemy models
│           ├── schemas/          # Pydantic schemas
│           ├── database.py       # DB connection
│           ├── kafka.py          # Kafka producer/consumer helpers
│           ├── redis.py          # Redis connection (cache, pub/sub)
│           ├── config.py         # DB-based config loading
│           ├── exceptions.py
│           └── security/
├── services/
│   ├── smtp-inbound/             # SMTP inbound (Python)
│   ├── smtp-outbound/            # SMTP outbound (Python)
│   ├── imap/                     # IMAP server (Python)
│   ├── auth/                     # Auth service (Python, FastAPI)
│   ├── filter/                   # Spam filter (Python)
│   └── api/                      # Admin API (Python, FastAPI)
├── apps/
│   └── dashboard/                # Admin ERP + user portal (React + Chakra UI + TypeScript)
│       ├── package.json
│       ├── tsconfig.json
│       ├── vite.config.ts
│       ├── Dockerfile
│       └── src/
│           ├── main.tsx
│           ├── App.tsx
│           ├── api/              # API client (TanStack Query)
│           ├── components/       # Common components
│           ├── i18n/             # i18n setup
│           │   └── locales/
│           │       ├── ko.json   # Korean translations
│           │       └── en.json   # English translations
│           ├── pages/            # Page components
│           │   ├── Dashboard.tsx # Dashboard home (system status)
│           │   ├── Domains.tsx   # Domain management
│           │   ├── Users.tsx     # User management
│           │   ├── Mailboxes.tsx # Mailbox management
│           │   ├── Aliases.tsx   # Alias management
│           │   ├── Filters.tsx   # Filter settings
│           │   ├── Queue.tsx     # Outbound queue monitoring
│           │   └── Settings.tsx  # Server settings (mode, relay, etc.)
│           └── theme/            # Chakra UI theme customization
└── tests/
    ├── unit/
    ├── integration/
    └── e2e/
```

---

## User System Overview

### Core Models
- **User** — Unique user. `primary_email` is set at creation and cannot be changed. Has `preferred_language` field (`ko` | `en`, default: `en`)
- **Mailbox** — First-class entity separate from User. Represents a mail address (e.g., `info@example.com`). Types: `personal`, `shared`, `system`. User creation auto-creates a personal Mailbox. Shared mailboxes (info@, support@) exist independently with access controlled via RBAC
- **Domain** — Managed domain. Tracks DNS verification status
- **AuthProviderLink** — Links a user to an external OIDC or SAML provider
- **ApiKey** — App-specific password for SMTP/IMAP access. Format: `ms_<random 32 chars>`. Hashed with Argon2id. Scoped to allowed protocols (SMTP, IMAP, or both). Managed per-user via dashboard

#### Mailbox Model

```
Mailbox:
  id: UUID
  address: str (unique, e.g. info@example.com)
  domain_id: FK → Domain
  owner_id: FK → User (nullable — shared mailboxes have no owner)
  type: personal | shared | system
  quota_bytes: int (0 = unlimited)
  used_bytes: int (default 0)
  is_active: bool
  created_at, updated_at
```

#### ApiKey Model

```
ApiKey:
  id: UUID
  user_id: FK → User
  name: str (human label, e.g. "Thunderbird laptop")
  key_prefix: str (first 8 chars for display)
  hashed_key: str (Argon2id)
  allowed_protocols: list[str] (["smtp","imap"], default both)
  expires_at: datetime | None
  last_used_at: datetime | None
  is_active: bool
  created_at: datetime
```

### Permission Management (AWS IAM-like RBAC)

- **No `role: admin|user` field** — All permissions managed via Role-Policy RBAC
- **Role** — A bundle of Policies. Assigned to users M:N (with optional scope)
- **Policy** — JSON document declaring permissions (effect: allow|deny, actions, resources)
- **Evaluation order:** Explicit Deny > Explicit Allow > Implicit Deny (same as AWS IAM)
- **RBAC covers both Admin API/Dashboard AND SMTP/IMAP** — Mailbox-level access control for mail operations


#### Built-in Roles (5)

| Role | Scope | Purpose |
|------|-------|---------|
| `super_admin` | Global | Full access to everything |
| `domain_admin` | Per-domain | Domain-scoped administration |
| `operator` | Global | Config/queue/filter operations |
| `auditor` | Global | Read-only access |
| `mailbox_user` | Per-user (auto-assigned) | Own mailbox access + API key self-management |

#### RBAC Actions

**Admin operations (Admin API / Dashboard):**
- `users:create`, `users:read`, `users:update`, `users:delete`, `users:list`
- `domains:create`, `domains:read`, `domains:update`, `domains:delete`, `domains:list`
- `config:read`, `config:update`
- `mailbox:create`, `mailbox:delete`, `mailbox:update`, `mailbox:list`
- `apikey:create`, `apikey:revoke`, `apikey:list`, `apikey:admin`

**Mail operations (SMTP/IMAP, end-user):**
- `mail:read` — Read mail in a mailbox (IMAP SELECT)
- `mail:send` — Send mail from a mailbox (SMTP MAIL FROM)
- `mail:manage` — Manage mailbox settings (folders, flags, etc.)
- `mail:delegate` — Grant another user access to a mailbox
- `mail:history:read` — View mailbox inbox/sent history metadata
- `mail:delivery-log:read` — View outbound delivery results for a mailbox
- `mail:audit:read` — View mailbox-scoped audit trail

#### RBAC Resources
- `mailbox:<address>` (e.g., `mailbox:info@example.com`)
- `mailbox:*@<domain>` (all mailboxes in a domain)
- `mailbox:*` (all mailboxes)
- `apikey:<id>`, `apikey:*`
- `domain:<name>`, `user:<id>`, etc.

#### UserRole Scope

```json
{ "domains": ["example.com"], "mailboxes": ["info@example.com"] }
```

#### SMTP/IMAP Auth Flow

1. Credentials received → verify (password or API key; if password starts with `ms_`, treat as API key)
2. After API key auth → check `allowed_protocols`
3. SMTP `MAIL FROM:` → check `mail:send` on `mailbox:<from-address>`
4. IMAP `SELECT` → check `mail:read` on `mailbox:<address>`

### Auth Providers

- `LocalProvider` — Argon2id hash stored in DB, self-managed authentication
- `OIDCProvider` — **Generic OIDC** (Google, GitHub, Keycloak, etc. all use the same implementation)
  - Keycloak connects as a standard OIDC provider without a special adapter
  - OIDC Discovery auto-detection
  - Multiple OIDC providers can be registered in config
- `SAMLProvider` — **Generic SAML 2.0 SP** (Okta, Entra ID, ADFS, Shibboleth, OneLogin, etc. all use the same implementation)
  - Provider-specific differences are configuration only
- `ApiKey` — App-specific passwords for SMTP/IMAP. If the password field starts with `ms_`, the auth service treats it as an API key lookup instead of a password check

### Addressing and Routing Policy
- Legacy completed-phase documents may still refer to alias support as historical context
- Approved roadmap removes alias functionality in Phase 9 in favor of direct mailbox addressing, explicit domain routing, and catch-all routing
- Catch-all routing remains supported (`*@domain.com → mailbox`)
- `postmaster` and `abuse` remain deliverable operational addresses for managed domains

### Dashboard Surface Areas
- **Admin ERP (`/admin/*`)** — operator/admin workflows only
- **User Portal (`/portal/*`)** — mailbox self-service, history visibility, delivery status, API keys, profile
- The portal is explicitly not a full webmail client

---

## i18n (Internationalization)

- **Supported languages:** Korean (`ko`), English (`en`)
- **Dashboard:** react-i18next with translation files at `apps/dashboard/src/i18n/locales/{ko,en}.json`
- **Language switcher:** Available in the dashboard header
- **API:** Supports `Accept-Language` header for localized error/validation messages
- **User preference:** `User.preferred_language` field (`ko` | `en`, default: `en`)

---

## Spam Filter Overview

Pipeline pattern executing filters sequentially. Each filter implements the `SpamFilter` Protocol.

```
Kafka [mail.inbound] → [SPF] → [DKIM] → [DMARC] → [RBL] → [Header] → [Custom...] → score → verdict
```

- Score-based verdict: `spam_threshold`, `quarantine_threshold` (adjustable in dashboard)
- 5 built-in filters + custom filters loaded dynamically (`importlib`)
- Per-filter weights adjustable in dashboard

---

## Coding Conventions

### Python
- Python 3.12+ syntax (type alias `type X = ...`, `match`, etc.)
- Type hints required, must pass mypy strict
- Docstrings: module/class/public function (Google style)
- Max line length: 100 chars (ruff)
- Import order: stdlib → third-party → local (ruff isort)

### TypeScript (Dashboard)
- Strict mode
- Functional components + hooks
- Prefer Chakra UI components
- All API calls via TanStack Query
- All UI strings via react-i18next (no hardcoded strings)

### asyncio Patterns
- All I/O-bound operations use async/await
- `asyncio.start_server()` for SMTP/IMAP TCP servers
- DB: asyncpg + SQLAlchemy async session
- Kafka: aiokafka (AIOKafkaProducer, AIOKafkaConsumer)
- Redis: redis.asyncio (cache, pub/sub only)
- When blocking is unavoidable: `asyncio.to_thread()`

### Inter-service Communication
- Async mail processing: **Kafka** (topic-based, consumer groups)
- Sync auth/queries: internal HTTP (FastAPI)
- New mail notifications (IMAP IDLE): Redis Pub/Sub
- Config change propagation: Kafka `config.changes` topic

### Testing
- Unit tests: per-service `tests/unit/`
- Integration tests: testcontainers for PostgreSQL/Redis/Kafka
- E2E tests: full stack via docker compose
- Coverage target: core logic 90%+, overall 80%+

### Commit Messages
- Conventional commits: `feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`
- Scope recommended: `feat(smtp-inbound):`, `fix(dashboard):`

---

## Key RFC References

| RFC | Description |
|-----|-------------|
| RFC 5321 | SMTP Protocol |
| RFC 3501 / 9051 | IMAP4rev1 / IMAP4rev2 |
| RFC 8314 | Email encryption (Implicit TLS) |
| RFC 4616 | SASL PLAIN authentication |
| RFC 7208 | SPF |
| RFC 6376 | DKIM |
| RFC 7489 | DMARC |
| RFC 2045-2049 | MIME |
| RFC 3464 | DSN (Delivery Status Notification) |
| RFC 6749 | OAuth 2.0 |
| RFC 7519 | JWT |

## Deployment Strategy

- Docker Compose: per-service containers + Kafka + PostgreSQL + Redis
- Ports: 25 (SMTP), 587 (Submission/STARTTLS), 465 (Submission/Implicit TLS, RFC 8314), 993 (IMAPS), 8080 (API), 3000 (Dashboard)
- TLS: Let's Encrypt (host certbot + volume mount)
- Health checks: per-service TCP/HTTP health checks
- Logging: JSON stdout → Docker log driver
