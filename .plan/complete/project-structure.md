# Project Structure Overview

## Monorepo Structure (uv workspace)

```
mail-server/
├── pyproject.toml                    # workspace root
├── AGENTS.md
├── docker-compose.yml
├── docker-compose.dev.yml
├── config.seed.yaml                  # Initial seed data (used only when DB is empty)
├── .plan/complete/
│
├── libs/
│   └── mail-common/                  # ★ Shared library
│       ├── pyproject.toml
│       ├── alembic.ini
│       ├── alembic/
│       │   └── versions/
│       └── src/mail_common/
│           ├── __init__.py
│           ├── config.py             # pydantic-settings based configuration
│           ├── database.py           # async engine/session factory
│           ├── redis.py              # Redis connection (cache, pub/sub)
│           ├── kafka.py              # Kafka producer/consumer helpers
│           ├── exceptions.py         # Common exception hierarchy
│           ├── logging.py            # Structured JSON logging
│           ├── mime.py               # MIME parsing (Phase 7)
│           ├── models/
│           │   ├── __init__.py
│           │   ├── base.py           # DeclarativeBase + Mixin
│           │   ├── user.py           # User, EmailAlias, AuthProviderLink
│           │   ├── mailbox.py        # Mailbox (personal, shared, system)
│           │   ├── apikey.py         # ApiKey (app-specific passwords for SMTP/IMAP)
│           │   ├── message.py        # ImapFolderMessage (message-to-folder link)
│           │   ├── domain.py         # Domain
│           │   └── queue.py          # OutboundMessage
│           ├── schemas/
│           │   ├── __init__.py
│           │   ├── user.py           # Pydantic user/alias schemas
│           │   ├── mailbox.py        # Mailbox create/response schemas
│           │   ├── apikey.py         # ApiKey create/response schemas
│           │   ├── message.py        # Mail envelope/delivery schemas
│           │   └── domain.py         # Domain schemas
│           └── security/
│               ├── __init__.py
│               └── tls.py            # SSLContext factory
│
├── services/
│   ├── smtp-inbound/                 # ★ SMTP Inbound (Port 25)
│   │   ├── pyproject.toml
│   │   ├── Dockerfile
│   │   └── src/smtp_inbound/
│   │       ├── __init__.py
│   │       ├── main.py
│   │       ├── server.py
│   │       ├── session.py
│   │       └── commands.py
│   │
│   ├── smtp-outbound/                # ★ SMTP Outbound (Port 587 STARTTLS + Port 465 Implicit TLS)
│   │   ├── pyproject.toml
│   │   ├── Dockerfile
│   │   └── src/smtp_outbound/
│   │       ├── __init__.py
│   │       ├── main.py
│   │       ├── server.py
│   │       ├── session.py
│   │       ├── relay.py
│   │       ├── direct.py
│   │       ├── queue.py
│   │       └── dkim_signer.py
│   │
│   ├── imap/                         # ★ IMAP Server (Port 993)
│   │   ├── pyproject.toml
│   │   ├── Dockerfile
│   │   └── src/imap_server/
│   │       ├── __init__.py
│   │       ├── main.py
│   │       ├── server.py
│   │       ├── session.py
│   │       ├── parser.py
│   │       └── commands/
│   │           ├── __init__.py
│   │           ├── auth.py
│   │           ├── mailbox.py
│   │           ├── message.py
│   │           ├── search.py
│   │           └── idle.py
│   │
│   ├── auth/                         # ★ Auth / User Management
│   │   ├── pyproject.toml
│   │   ├── Dockerfile
│   │   └── src/auth_service/
│   │       ├── __init__.py
│   │       ├── main.py
│   │       ├── api.py
│   │       ├── apikey.py             # API key generation/verification
│   │       ├── alias.py
│   │       ├── domain.py
│   │       └── providers/
│   │           ├── __init__.py
│   │           ├── base.py
│   │           ├── local.py
│   │           └── oidc.py           # Keycloak/GitHub/Google etc. all handled by one generic OIDC impl
│   │
│   ├── filter/                       # ★ Spam Filter Pipeline
│   │   ├── pyproject.toml
│   │   ├── Dockerfile
│   │   └── src/filter_service/
│   │       ├── __init__.py
│   │       ├── main.py
│   │       ├── pipeline.py
│   │       ├── loader.py
│   │       └── filters/
│   │           ├── __init__.py
│   │           ├── base.py
│   │           ├── spf.py
│   │           ├── dkim.py
│   │           ├── dmarc.py
│   │           ├── rbl.py
│   │           └── header.py
│   │
│   └── api/                          # ★ Admin REST API (Port 8080)
│       ├── pyproject.toml
│       ├── Dockerfile
│       └── src/admin_api/
│           ├── __init__.py
│           ├── main.py
│           ├── app.py
│           └── routes/
│               ├── users.py
│               ├── aliases.py
│               ├── domains.py
│               ├── mailboxes.py      # Mailbox CRUD (list, create, update, delete)
│               ├── apikeys.py        # API key management (self + admin)
│               ├── queue.py
│               └── health.py
│
├── apps/
│   └── dashboard/                    # ★ Admin Dashboard (Port 3000)
│       ├── package.json
│       ├── tsconfig.json
│       ├── vite.config.ts
│       ├── Dockerfile
│       └── src/
│           ├── main.tsx
│           ├── App.tsx
│           ├── api/                  # API client (TanStack Query)
│           ├── components/           # Common components
│           ├── i18n/                 # Internationalization
│           │   ├── config.ts         # i18next initialization
│           │   └── locales/
│           │       ├── en.json       # English translations
│           │       └── ko.json       # Korean translations
│           ├── pages/                # Page components
│           │   ├── Dashboard.tsx
│           │   ├── Domains.tsx
│           │   ├── Users.tsx
│           │   ├── Mailboxes.tsx     # Mailbox management (list, create, quotas)
│           │   ├── Aliases.tsx
│           │   ├── Filters.tsx
│           │   ├── Queue.tsx
│           │   ├── Settings.tsx
│           │   └── ApiKeys.tsx       # API key management (per-user view + admin view)
│           └── theme/                # Chakra UI theme customization
│
└── tests/
    ├── conftest.py
    ├── unit/
    │   ├── test_common/
    │   ├── test_smtp_inbound/
    │   ├── test_smtp_outbound/
    │   ├── test_imap/
    │   ├── test_auth/
    │   └── test_filter/
    ├── integration/
    │   ├── conftest.py
    │   ├── test_mail_flow.py
    │   ├── test_auth_providers.py
    │   ├── test_filter_pipeline.py
    │   ├── test_imap_session.py
    │   ├── test_smtp_outbound.py
    │   ├── test_alias_delivery.py
    │   ├── test_apikey_auth.py       # API key authentication flow (SMTP/IMAP)
    │   └── test_mailbox_access.py    # Mailbox RBAC permission checks
    └── e2e/
        ├── conftest.py
        ├── test_smtp_receive.py
        ├── test_smtp_send.py
        ├── test_imap_client.py
        └── test_full_flow.py
```

---

## Inter-Service Communication

```
┌─────────────┐     Kafka mail.inbound     ┌──────────────┐
│smtp-inbound │──────────────────────────→│ filter       │
│   (25)      │                            │              │
└─────────────┘                            │  ┌─SPF──┐   │
                                           │  ├─DKIM─┤   │
                                           │  ├─DMARC┤   │
┌─────────────┐    Kafka mail.outbound     │  ├─RBL──┤   │
│smtp-outbound│←──────────────────────────│  └─Hdr──┘   │
│ (587, 465)  │                            │       │      │
└──────┬──────┘                            └───────┼──────┘
       │                                           │
       │                PostgreSQL                 │
       └──────────────────┬────────────────────────┘
                          │
┌─────────────┐           │          ┌──────────────┐
│ imap        │───────────┤          │ auth         │
│   (993)     │           │          │ (internal)   │
└─────────────┘           │          └──────┬───────┘
                          │                 │
┌─────────────┐           │                 │
│ api         │───────────┘─────────────────┘
│   (8080)    │       HTTP (internal)
└─────────────┘
```

| Communication | Method | Purpose |
|---------------|--------|---------|
| smtp-inbound → filter | Kafka topic `mail.inbound` | Deliver inbound mail |
| filter → storage | PostgreSQL direct INSERT | Store filtered mail |
| filter → Kafka | Kafka topic `mail.filtered` | Audit/replay log (no active consumer — filter stores directly to DB) |
| filter → imap | Redis Pub/Sub `mailbox:{mailbox_id}:new` | New mail notification (IDLE) |
| smtp-inbound → auth | HTTP GET `/internal/resolve-recipient` | Recipient validation + mailbox lookup |
| smtp-outbound → auth | HTTP POST `/internal/verify-credentials` | Sender auth (password or API key) |
| imap → auth | HTTP POST `/internal/verify-credentials` | Login auth (password or API key) |
| api → auth | HTTP (internal) | User/alias/domain/mailbox management |
| api → all services | Kafka topic `config.changes` | Config change notifications |
| All services → PostgreSQL | asyncpg (direct connection) | Data read/write |
| All services → Kafka | aiokafka | Mail pipeline, config events |
| All services → Redis | redis.asyncio | Cache, rate limiting, Pub/Sub |

---

## Per-Service pyproject.toml Dependencies

```
mail-common:
  sqlalchemy[asyncio], asyncpg, alembic, aiokafka, redis, pydantic, pydantic-settings, pyyaml, argon2-cffi

smtp-inbound:
  mail-common

smtp-outbound:
  mail-common, dnspython, cryptography

imap:
  mail-common

auth:
  mail-common, fastapi, uvicorn, pyjwt, httpx

filter:
  mail-common, dnspython

api:
  mail-common, fastapi, uvicorn
```

---

## Per-Phase File Change Scope Summary

| Phase | New Files Created | Key Modifications |
|-------|-------------------|-------------------|
| 1 | mail-common (full, including `models/mailbox.py`, `models/apikey.py`, `schemas/mailbox.py`, `schemas/apikey.py`), 6 Dockerfiles, compose | — |
| 2 | smtp-inbound (full), auth (basic), filter (basic) | — |
| 3 | security/tls.py | smtp-inbound (STARTTLS), filter (DB storage) |
| 4 | imap (full), smtp-outbound (full) | — |
| 5 | auth/providers/oidc.py (5A), alias.py + mailbox CRUD routes (5B), RBAC engine (5C), auth/apikey.py + api/routes/apikeys.py (5D) | api/routes (alias, domain, mailbox, apikey) |
| 6 | smtp-outbound/dkim_signer.py, filter/filters/* | smtp-outbound/queue.py |
| 7 | imap/commands/idle.py, search.py, mail-common/mime.py | smtp-outbound/queue.py, imap/commands/message.py |
| 8 | api/routes expansion, dashboard i18n (`i18n/config.ts`, `locales/en.json`, `locales/ko.json`), `pages/Mailboxes.tsx`, `pages/ApiKeys.tsx` | All services (logging, metrics, rate limit) |
