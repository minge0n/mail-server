# mail-server

A self-hosted, all-in-one mail server platform built on Python asyncio. SMTP inbound/outbound, IMAP, authentication, and spam filtering run as independent microservices, deployed via Docker Compose with per-service horizontal scaling.

All server configuration is managed through the **Admin Dashboard** — no YAML file editing required.

## Architecture

```
                 ┌──────────────────────────────────────────────────────┐
                 │                   Docker Compose                     │
                 │                                                      │
 Port 25 ───────→  smtp-inbound ──→ Kafka [mail.inbound] ──→ filter    │
                 │                                              │       │
 Port 587 ──────→  smtp-outbound ←─ Kafka [mail.outbound] ←────┘       │
 Port 465 ──────→  (implicit TLS)                               │       │
                 │      ↑                                       │       │
                 │      └── Kafka [mail.filtered] ──────────────┘       │
                 │                                              ↓       │
 Port 993 ──────→  imap ──────────────────────────────→ PostgreSQL      │
                 │                                              ↑       │
 Port 3000 ─────→  dashboard (React + Chakra UI)                │       │
                 │      ↓                                       │       │
 Port 8080 ─────→  api ────→ auth ──────────────────────────────┘       │
                 │             │                                        │
                 │             ├── Local (Argon2id)                      │
                 │             ├── OIDC (Google, GitHub, Keycloak, ...)  │
                 │             └── API Keys (SMTP/IMAP app passwords)   │
                 │                                                      │
                 │   Kafka (message pipeline)   Redis (cache + Pub/Sub) │
                 └──────────────────────────────────────────────────────┘
```

### Services

| Service | Port | Role |
|---------|------|------|
| `smtp-inbound` | 25 | Receive external mail, validation, publish to Kafka |
| `smtp-outbound` | 587, 465 | Submission (STARTTLS + implicit TLS), relay/direct MX delivery, DKIM signing |
| `imap` | 993 | IMAP4rev1/rev2, IDLE (Redis Pub/Sub), full SEARCH |
| `filter` | — | Spam filter pipeline (SPF, DKIM, DMARC, RBL, header analysis) |
| `auth` | 8081 | Authentication (Local + OIDC), JWT RS256, API key verification, RBAC engine |
| `api` | 8080 | Admin REST API (dashboard backend), config CRUD, i18n |
| `dashboard` | 3000 | Admin UI (React + Chakra UI + TypeScript), Korean/English |

### Infrastructure

| Component | Role |
|-----------|------|
| PostgreSQL 16 | Primary data store (users, mailboxes, messages, config, RBAC) |
| Apache Kafka (KRaft) | Durable message pipeline, config change propagation |
| Redis 7 | Cache, rate limiting, IMAP IDLE notifications (Pub/Sub) |

## Key Design Decisions

- **Config in DB, not YAML** — All settings stored in PostgreSQL `server_config`, changed via Dashboard, propagated via Kafka `config.changes` topic
- **AWS IAM-like RBAC** — Permissions via Role-Policy (Explicit Deny > Explicit Allow > Implicit Deny), no simple `role: admin|user` field
- **Mailbox as first-class entity** — Separate from User. Types: personal, shared, system. Aliases point to Mailboxes (not Users)
- **API keys** — App-specific passwords for SMTP/IMAP (`ms_` prefix, Argon2id hashed, protocol-scoped)
- **Generic OIDC** — Google, GitHub, Keycloak, etc. all connect as standard OIDC providers (no dedicated adapters)
- **Admin-only dashboard** — No webmail or end-user mailbox UI

## Tech Stack

| Layer | Technologies |
|-------|-------------|
| Backend | Python 3.13, asyncio, FastAPI, SQLAlchemy 2.0 (async), asyncpg, aiokafka |
| Frontend | React 18, TypeScript, Chakra UI, Vite, TanStack Query, react-i18next (ko/en) |
| Database | PostgreSQL 16+ |
| Message Broker | Apache Kafka (KRaft mode) |
| Cache | Redis 7+ |
| Package Mgmt | uv (Python workspace monorepo), pnpm (TypeScript) |
| Linting | ruff (lint + format), basedpyright (strict type checking) |
| Testing | pytest + pytest-asyncio + testcontainers, Vitest |
| Deploy | Docker Compose |

## Getting Started

### Prerequisites

- [Docker](https://docs.docker.com/get-docker/) and Docker Compose v2+
- [uv](https://docs.astral.sh/uv/) (Python package manager)
- [Node.js 20+](https://nodejs.org/) and [pnpm](https://pnpm.io/) (for dashboard)

### Quick Start (Docker)

```bash
# 1. Clone the repository
git clone https://github.com/your-org/mail-server.git
cd mail-server

# 2. Create environment file
cp .env.example .env
# Edit .env — set POSTGRES_PASSWORD, REDIS_PASSWORD, MAIL_HOSTNAME,
#              MAIL_ADMIN_EMAIL, MAIL_ADMIN_PASSWORD

# 3. Build and start all services
docker compose up -d --build

# 4. Open the Admin Dashboard
open http://localhost:3000
```

On first boot, the system automatically:
1. Runs database migrations
2. Seeds RBAC roles and policies (5 built-in roles, 14 policies)
3. Creates the initial admin user with `super_admin` + `mailbox_user` roles
4. Seeds default config values from `config.seed.yaml`

### Docker Bootstrap Notes

- `migrate` is a one-shot service that runs `alembic upgrade head` and then exits successfully.
- It is not limited to the very first boot. `docker compose up` may run it again, but Alembic skips already-applied revisions.
- The initial admin user is created only when the `users` table is empty.
- `MAIL_ADMIN_EMAIL` and `MAIL_ADMIN_PASSWORD` must be set in `.env` before the first successful bootstrap.

Check migration logs:

```bash
docker compose logs migrate
```

Check migration container status:

```bash
docker compose ps migrate
```

### Full Reset And Rebootstrap

Use this only when you want a completely fresh local environment, including a new initial admin bootstrap.

```bash
# One-liner: stop everything, remove containers/networks/volumes, then rebuild and start
docker compose -f docker-compose.yml -f docker-compose.dev.yml down -v --remove-orphans && docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d

# Stop and remove containers
docker compose down

# Stop and remove containers, networks, and named volumes
docker compose down -v

# Rebuild and start everything from scratch
docker compose up --build -d
```

Notes:

- `docker compose down -v` deletes PostgreSQL and Redis volumes, so all local data is lost.
- After `down -v`, the next `up --build -d` will rerun `migrate` and recreate the initial admin user from `.env`.
- To confirm admin bootstrap, watch the auth logs for `Creating initial admin user: <email>`.

### Local Development

```bash
# 1. Install Python dependencies (all workspace members)
uv sync

# 2. Install dashboard dependencies
cd apps/dashboard && pnpm install && cd ../..

# 3. Start infrastructure services only
docker compose up -d postgres redis kafka

# 4. Run database migrations
uv run alembic -c libs/mail-common/alembic.ini upgrade head

# 5. Start services individually (each in a separate terminal)
uv run python -m auth_service     # Auth on :8081
uv run python -m admin_api        # API on :8080
uv run python -m smtp_inbound     # SMTP on :25
uv run python -m smtp_outbound    # Submission on :587, :465
uv run python -m imap_server      # IMAP on :993
uv run python -m filter_service   # Filter (Kafka consumer)

# 6. Start the dashboard dev server
cd apps/dashboard && pnpm run dev  # Dashboard on :3000
```

### Linting & Type Checking

```bash
# Python lint + format
uv run ruff check              # Lint
uv run ruff format --check     # Format check
uv run ruff format             # Auto-format

# Type checking (strict mode)
uv run basedpyright

# Dashboard
cd apps/dashboard
pnpm run build                 # TypeScript strict + build
```

### Running Tests

```bash
# Unit tests
uv run pytest tests/unit -v

# Integration tests (requires Docker for testcontainers)
uv run pytest tests/integration -v

# Dashboard tests
cd apps/dashboard && pnpm run test
```

## Configuration

### Environment Variables

Infrastructure-level settings only — see [`.env.example`](.env.example) for the full list:

| Variable | Required | Description |
|----------|----------|-------------|
| `POSTGRES_PASSWORD` | Yes | PostgreSQL password |
| `REDIS_PASSWORD` | Yes | Redis password |
| `MAIL_HOSTNAME` | Yes | Public hostname (EHLO, TLS certs) |
| `KAFKA_BOOTSTRAP_SERVERS` | Yes | Kafka address (default: `kafka:9092`) |
| `MAIL_ADMIN_EMAIL` | Yes | Initial admin email (first boot only) |
| `MAIL_ADMIN_PASSWORD` | Yes | Initial admin password (first boot only) |
| `RELAY_HOST` | No | SMTP relay (SES, Mailgun, etc.) |

### Dashboard-Managed Settings

Everything else is configured through the Admin Dashboard:

- **Server mode** — Inbound-only, outbound-only, or both
- **Domains** — Add/remove, DNS verification status
- **Users** — Create, deactivate, password reset
- **Mailboxes** — Personal, shared, system; quota management
- **Aliases** — Unlimited per mailbox, catch-all support
- **Spam filters** — Enable/disable, adjust weights and thresholds
- **Outbound queue** — Monitor, force retry, delete
- **RBAC** — Roles, policies, user assignments
- **API keys** — View/revoke per-user app passwords

## Project Structure

```
mail-server/
├── pyproject.toml              # uv workspace root
├── docker-compose.yml          # Production compose
├── docker-compose.dev.yml      # Dev override (exposed ports, mounts)
├── config.seed.yaml            # Initial seed data (first boot only)
├── .env.example                # Environment variable template
│
├── libs/
│   └── mail-common/            # Shared Python library
│       ├── src/mail_common/
│       │   ├── models/         # SQLAlchemy models (16 tables)
│       │   ├── schemas/        # Pydantic schemas
│       │   ├── security/       # TLS helpers
│       │   ├── database.py     # Async engine + session factory
│       │   ├── kafka.py        # Producer/consumer helpers
│       │   ├── redis.py        # Redis pool + Pub/Sub
│       │   └── config.py       # DB-based config loading
│       └── alembic/            # Database migrations
│
├── services/
│   ├── auth/                   # Auth service (FastAPI)
│   ├── api/                    # Admin API (FastAPI)
│   ├── smtp-inbound/           # SMTP inbound (asyncio TCP)
│   ├── smtp-outbound/          # SMTP outbound (asyncio TCP)
│   ├── imap/                   # IMAP server (asyncio TCP)
│   └── filter/                 # Spam filter (Kafka consumer)
│
├── apps/
│   └── dashboard/              # Admin Dashboard (React + TS + Vite)
│       └── src/
│           ├── pages/          # 13 page components
│           ├── api/            # TanStack Query hooks
│           ├── components/     # Layout, AuthGuard
│           └── i18n/           # Korean + English translations
│
├── tests/
│   ├── unit/                   # Per-service unit tests
│   ├── integration/            # Testcontainers-based
│   └── e2e/                    # Full stack tests
```

## RBAC Overview

5 built-in roles with AWS IAM-like permission evaluation:

| Role | Scope | Description |
|------|-------|-------------|
| `super_admin` | Global | Full access to everything |
| `domain_admin` | Per-domain | Domain-scoped administration |
| `operator` | Global | Config, queue, and filter operations |
| `auditor` | Global | Read-only access |
| `mailbox_user` | Per-user | Own mailbox access + API key self-management |

Evaluation order: **Explicit Deny > Explicit Allow > Implicit Deny**

## RFC Compliance

| RFC | Description |
|-----|-------------|
| RFC 5321 | SMTP Protocol |
| RFC 3501 / 9051 | IMAP4rev1 / IMAP4rev2 |
| RFC 8314 | Implicit TLS (port 465) |
| RFC 4616 | SASL PLAIN authentication |
| RFC 7208 | SPF |
| RFC 6376 | DKIM |
| RFC 7489 | DMARC |
| RFC 3464 | DSN (bounce notifications) |
| RFC 2920 | SMTP pipelining |

## License

PRIVATE LICENSE
