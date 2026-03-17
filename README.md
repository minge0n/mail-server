# mail-server

A self-hosted, all-in-one mail server platform built on Python asyncio. SMTP inbound/outbound, IMAP, authentication, and spam filtering run as independent microservices, deployed via Docker Compose with per-service horizontal scaling.

All server configuration is managed through the **Admin Dashboard** and stored in the database. No YAML file editing required after initial boot.

## Quick Start

### Prerequisites

- [Docker](https://docs.docker.com/get-docker/) and Docker Compose v2+
- `openssl` (for JWT key generation during setup)

### 1. Run the setup script

```bash
./setup.sh
```

The script asks for the environment (`dev` or `prod`) and generates a minimal `.env` containing only infrastructure credentials:

| Generated | Dev | Prod |
|-----------|-----|------|
| PostgreSQL password | `devpassword` | Random 32-char |
| Redis password | `change-me` | Random 32-char |
| Kafka cluster ID | Random | Random |
| JWT RS256 key pair | `./certs/jwt-{private,public}.pem` | Same |

No application-level config (hostname, admin account, domains, language) is stored in `.env`. Those are all set through the web-based setup wizard.

### 2. Start the server

```bash
docker compose up -d --build
```

On first boot:
1. PostgreSQL, Redis, Kafka start and become healthy
2. Database migrations run (`alembic upgrade head`)
3. API service starts in **setup mode** — only `/health` and `/setup/*` endpoints respond; everything else returns `503 Setup not completed`

### 3. Complete the onboarding wizard

Open **http://localhost:3000** in your browser. The dashboard detects that setup is incomplete and shows a WordPress-style wizard:

| Step | What you configure |
|------|--------------------|
| Welcome | Language (English / Korean) |
| Admin Account | Username, email, password |
| Server Config | Hostname (e.g. `mail.example.com`), server mode (inbound/outbound/both) |
| Domain | First mail domain (e.g. `example.com`) |
| Review | Confirm and complete |

When you click **Complete Setup**, the API provisions everything in a single transaction:
- Seeds RBAC (5 built-in roles, 14 policies)
- Seeds default server config from `config.seed.yaml`
- Creates admin user with `super_admin` + `mailbox_user` roles
- Creates the domain and admin's personal mailbox with default IMAP folders
- Marks setup as completed (`system.setup_completed = true`)

After completion, the setup wizard redirects to the login page. All further configuration happens through the Admin Dashboard.

### 4. Log in

Use the admin credentials you just created in the wizard. Admins land on `/admin`, regular users on `/portal`.

## Architecture

```mermaid
---
config:
  theme: dark
---
graph TB
  subgraph external["External"]
    MTA["Remote MTA<br/>(other mail servers)"]
    Client["Mail Clients<br/>(Thunderbird, etc.)"]
    Browser["Browser"]
  end

  subgraph docker["Docker Compose"]

    subgraph infra["Infrastructure"]
      PG[("PostgreSQL 16")]
      Kafka["Apache Kafka<br/>(KRaft)"]
      Redis["Redis 7"]
    end

    subgraph app["Application Services"]
      SMTP_IN["smtp-inbound<br/><i>:25</i>"]
      SMTP_OUT["smtp-outbound<br/><i>:587, :465</i>"]
      IMAP["imap<br/><i>:993</i>"]
      Filter["filter"]
      Auth["auth<br/><i>:8081 internal</i>"]
      API["api<br/><i>:8080</i>"]
    end

    subgraph frontend["Frontend"]
      Dashboard["dashboard<br/><i>:3000</i><br/>React + Chakra UI"]
    end

    %% Inbound mail flow
    MTA -- "Port 25" --> SMTP_IN
    SMTP_IN -- "mail.inbound" --> Kafka
    Kafka -- "mail.inbound" --> Filter
    Filter -- "mail.filtered" --> Kafka
    Kafka -- "mail.filtered" --> PG

    %% Outbound mail flow
    Client -- "Port 587/465" --> SMTP_OUT
    Kafka -- "mail.outbound" --> SMTP_OUT
    SMTP_OUT --> MTA

    %% IMAP
    Client -- "Port 993" --> IMAP
    IMAP --> PG
    Redis -. "IDLE notify<br/>(Pub/Sub)" .-> IMAP

    %% Dashboard & API
    Browser -- "Port 3000" --> Dashboard
    Dashboard --> API
    API --> Auth
    API --> PG
    API --> Kafka
    API --> Redis

    %% Auth
    Auth --> PG
    Auth --> Redis

    %% Auth providers
    Auth -. "OIDC / SAML" .-> ExtIdP["External IdP<br/>(Google, Okta, ...)"]

    %% Config propagation
    API -- "config.changes" --> Kafka
    Kafka -. "config.changes" .-> SMTP_IN
    Kafka -. "config.changes" .-> SMTP_OUT
    Kafka -. "config.changes" .-> Filter
    Kafka -. "config.changes" .-> Auth

    %% Filter to DB
    Filter --> PG
    Filter --> Redis
    SMTP_IN --> Redis
    SMTP_OUT --> PG
  end
```

> Source: [`docs/architecture.mmd`](docs/architecture.mmd)

### Services

| Service | Port | Role |
|---------|------|------|
| `smtp-inbound` | 25 | Receive external mail, validation, publish to Kafka |
| `smtp-outbound` | 587, 465 | Submission (STARTTLS + implicit TLS), relay/direct MX delivery, DKIM signing |
| `imap` | 993 | IMAP4rev1/rev2, IDLE (Redis Pub/Sub), full SEARCH |
| `filter` | internal | Spam filter pipeline (SPF, DKIM, DMARC, ARC, RBL, header/body/URL analysis) |
| `auth` | 8081 | Authentication (Local + OIDC + SAML), JWT RS256, API key verification, RBAC engine |
| `api` | 8080 | Admin REST API (dashboard backend), config CRUD, setup wizard, i18n |
| `dashboard` | 3000 | Admin ERP + User Portal (React + Chakra UI + TypeScript), Korean/English |

### Infrastructure

| Component | Role |
|-----------|------|
| PostgreSQL 16 | Primary data store (users, mailboxes, messages, config, RBAC) |
| Apache Kafka (KRaft) | Durable message pipeline, config change propagation |
| Redis 7 | Cache, rate limiting, IMAP IDLE notifications (Pub/Sub) |

## Configuration Philosophy

```
┌─────────────┐     ┌──────────────────┐     ┌──────────────────────────────┐
│  setup.sh   │────→│  .env            │────→│  Docker Compose              │
│  (one-time) │     │  infra creds only│     │  PostgreSQL, Redis, Kafka    │
└─────────────┘     └──────────────────┘     └──────────────────────────────┘

┌─────────────┐     ┌──────────────────┐     ┌──────────────────────────────┐
│  Setup      │────→│  POST /setup/    │────→│  DB: server_config table     │
│  Wizard     │     │  complete        │     │  + users, domains, mailboxes │
└─────────────┘     └──────────────────┘     └──────────────────────────────┘

┌─────────────┐     ┌──────────────────┐     ┌──────────────────────────────┐
│  Admin      │────→│  REST API        │────→│  DB + Kafka config.changes   │
│  Dashboard  │     │  (CRUD)          │     │  → all services reflect      │
└─────────────┘     └──────────────────┘     └──────────────────────────────┘
```

### What goes in `.env` (infrastructure only)

| Variable | Description |
|----------|-------------|
| `MAIL_ENV` | `dev` or `prod` |
| `POSTGRES_PASSWORD` | PostgreSQL password |
| `REDIS_PASSWORD` | Redis password |
| `KAFKA_BOOTSTRAP_SERVERS` | Kafka address (default: `kafka:9092`) |
| `KAFKA_KRAFT_CLUSTER_ID` | KRaft cluster ID |

That's it. No hostname, no admin credentials, no language, no relay settings.

### What goes in the database (everything else)

Managed through the Admin Dashboard after setup:

- Server mode (inbound/outbound/both), hostname, message size limits
- Domains with DNS verification status
- Users with full lifecycle (create, suspend, delete, password reset)
- Mailboxes (personal, shared, system) with quota management
- Spam filter pipeline with per-filter weights and thresholds
- Outbound queue monitoring with retry/flush
- RBAC roles, policies, user assignments
- API keys for SMTP/IMAP access
- OIDC and SAML provider configuration
- TLS certificates (Let's Encrypt ACME)
- Rate limiting thresholds

Config changes propagate to all services in real-time via Kafka `config.changes` topic.

## Tech Stack

| Layer | Technologies |
|-------|-------------|
| Backend | Python 3.12+, asyncio, FastAPI, SQLAlchemy 2.0 (async), asyncpg, aiokafka |
| Frontend | React 18, TypeScript, Chakra UI, Vite, TanStack Query, react-i18next (ko/en) |
| Database | PostgreSQL 16+ |
| Message Broker | Apache Kafka (KRaft mode) |
| Cache | Redis 7+ |
| Package Mgmt | uv (Python workspace monorepo), pnpm (TypeScript) |
| Linting | ruff (lint + format), basedpyright (strict type checking), Biome (TS) |
| Testing | pytest + pytest-asyncio + testcontainers, Vitest |
| Deploy | Docker Compose |

## Development

### Prerequisites

- Docker and Docker Compose v2+
- [uv](https://docs.astral.sh/uv/) (Python package manager)
- [Node.js 20+](https://nodejs.org/) and [pnpm](https://pnpm.io/) (for dashboard)

### Common first step

Every dev scenario starts with the same bootstrap:

```bash
./setup.sh              # choose "dev"
uv sync                 # Python deps (all workspace members)
cd apps/dashboard && pnpm install && cd ../..
```

---

### Option A — Full Docker (everything in containers)

Backend 코드 수정 없이 전체 스택을 빠르게 띄울 때.

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d
```

| What | Where |
|------|-------|
| Dashboard | http://localhost:3000 |
| API | http://localhost:8080 |
| Auth | http://localhost:8081 |
| PostgreSQL | localhost:5432 |
| Redis | localhost:6379 |
| Kafka | localhost:9092 |

dev override는 소스 볼륨 마운트 (hot-reload), debug 로깅, 인프라 포트 노출을 추가합니다.

---

### Option B — Hybrid (infra in Docker, services local)

Backend 코드를 수정하면서 개발할 때. 인프라만 Docker로, Python 서비스는 로컬에서 실행.

```bash
# 1. Infra only
docker compose up -d postgres redis kafka

# 2. Migrations
uv run alembic -c libs/mail-common/alembic.ini upgrade head

# 3. Services (each in a separate terminal)
uv run python -m auth_service     # :8081
uv run python -m admin_api        # :8080
uv run python -m smtp_inbound     # :25
uv run python -m smtp_outbound    # :587, :465
uv run python -m imap_server      # :993
uv run python -m filter_service   # Kafka consumer

# 4. Dashboard
cd apps/dashboard && pnpm run dev  # :3999
```

모든 서비스를 띄울 필요는 없습니다. 작업 대상 서비스만 실행하면 됩니다. 예를 들어 API + Dashboard만 작업한다면:

```bash
docker compose up -d postgres redis kafka
uv run alembic -c libs/mail-common/alembic.ini upgrade head
uv run python -m auth_service     # API의 JWT 검증에 필요
uv run python -m admin_api
cd apps/dashboard && pnpm run dev
```

---

### Option C — Dashboard only (frontend 작업)

Backend은 Docker로 전부 띄우고, 프론트엔드만 로컬에서 Vite로 개발할 때.

```bash
# 1. Backend 전체를 Docker로
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d

# 2. Dashboard만 로컬 dev server로 (Vite HMR)
cd apps/dashboard && pnpm run dev
```

| What | Where | Note |
|------|-------|------|
| Vite dev server | http://localhost:3999 | HMR, 여기서 작업 |
| Docker dashboard | http://localhost:3000 | nginx static, 무시해도 됨 |
| API (Docker) | http://localhost:8080 | Vite가 프록시 |
| Auth (Docker) | http://localhost:8081 | Vite가 프록시 |

Vite dev server (`vite.config.ts`)는 자동으로 `/api` -> `:8080`, `/auth` -> `:8081`로 프록시합니다. 프록시 대상은 환경변수로 변경 가능:

```bash
VITE_DEV_API_TARGET=http://127.0.0.1:8080 \
VITE_DEV_AUTH_TARGET=http://127.0.0.1:8081 \
pnpm run dev
```

---

### Setup wizard in dev

어떤 Option을 쓰든, 처음 실행하면 setup wizard로 리다이렉트됩니다:

- **Option A/C**: http://localhost:3000 (Docker dashboard) 또는 http://localhost:3999 (Vite)
- **Option B**: http://localhost:3999 (Vite dev server)

Setup wizard 완료 후 로그인 가능합니다. 이 과정은 DB 초기화 후 한 번만 필요합니다.

---

### Linting & Type Checking

```bash
# Python
uv run ruff check              # Lint
uv run ruff format --check     # Format check
uv run basedpyright            # Type checking (strict)

# Dashboard
cd apps/dashboard
pnpm run lint                  # Biome check
pnpm run typecheck             # TypeScript strict
pnpm run build                 # Full build
```

### Running Tests

```bash
# Python unit tests
uv run pytest tests/unit -v

# Integration tests (requires Docker for testcontainers)
uv run pytest tests/integration -v

# Dashboard tests
cd apps/dashboard && pnpm run test
```

### Full Reset

DB를 포함한 모든 데이터를 삭제하고 처음부터 다시 시작할 때:

```bash
# Docker volumes 삭제 (PostgreSQL, Redis, Kafka 데이터 전부 날아감)
docker compose down -v --remove-orphans

# 다시 시작
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d

# http://localhost:3000 에서 setup wizard 다시 실행
```

## Project Structure

```
mail-server/
├── setup.sh                    # Bootstrap script (generates .env + JWT keys)
├── pyproject.toml              # uv workspace root
├── docker-compose.yml          # Production compose
├── docker-compose.dev.yml      # Dev override (exposed ports, hot-reload)
├── config.seed.yaml            # Default config + RBAC seed data
├── .env.example                # Minimal env template (infra only)
│
├── certs/                      # JWT keys (auto-generated by setup.sh)
│   ├── jwt-private.pem         # Auth service signs JWT tokens
│   └── jwt-public.pem          # Other services verify JWT tokens
│
├── libs/
│   └── mail-common/            # Shared Python library
│       ├── src/mail_common/
│       │   ├── models/         # SQLAlchemy models (17 tables)
│       │   ├── schemas/        # Pydantic schemas
│       │   ├── security/       # TLS context factory
│       │   ├── database.py     # Async engine + session factory
│       │   ├── kafka.py        # Producer/consumer helpers
│       │   ├── redis.py        # Redis pool + Pub/Sub
│       │   ├── config.py       # BaseConfig (infra env vars only)
│       │   ├── acme.py         # Let's Encrypt ACME v2 client
│       │   └── delivery.py     # Recipient resolution + quota check
│       └── alembic/            # Database migrations
│
├── services/
│   ├── auth/                   # Auth service (FastAPI, internal :8081)
│   ├── api/                    # Admin API (FastAPI, :8080)
│   │   └── src/admin_api/
│   │       └── routes/
│   │           ├── setup.py    # Setup wizard endpoints
│   │           ├── config.py   # Config CRUD
│   │           ├── domains.py  # Domain management
│   │           └── ...         # 15 route modules
│   ├── smtp-inbound/           # SMTP inbound (asyncio TCP)
│   ├── smtp-outbound/          # SMTP outbound (asyncio TCP)
│   ├── imap/                   # IMAP server (asyncio TCP)
│   └── filter/                 # Spam filter (Kafka consumer)
│
├── apps/
│   └── dashboard/              # Admin Dashboard + User Portal
│       └── src/
│           ├── pages/
│           │   ├── Setup.tsx   # Onboarding wizard
│           │   ├── admin/      # Admin ERP pages
│           │   └── portal/     # User self-service pages
│           ├── api/hooks/      # TanStack Query hooks (13 modules)
│           ├── layouts/        # AdminLayout, PortalLayout
│           └── i18n/locales/   # ko.json, en.json
│
└── tests/
    ├── unit/
    ├── integration/
    └── e2e/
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

Custom roles and policies can be created alongside the built-in ones via the Admin Dashboard.

## TLS Certificates

JWT key pairs (for internal service-to-service auth) are auto-generated by `setup.sh`. These are **not** TLS certificates.

For actual TLS (SMTP, IMAP, HTTPS):
- The project includes a built-in **Let's Encrypt ACME v2 client** (`libs/mail-common/src/mail_common/acme.py`)
- Certificates are managed per-domain via the Admin Dashboard
- HTTP-01 challenges are served on port 80 by the API service
- Auto-renewal runs every 12 hours for certificates expiring within 30 days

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
| RFC 8617 | ARC (Authenticated Received Chain) |
| RFC 8461 | MTA-STS |
| RFC 8460 | TLS-RPT |
| RFC 3464 | DSN (bounce notifications) |
| RFC 8555 | ACME v2 (Let's Encrypt) |

## License

PRIVATE LICENSE
