# Master Plan — Full Phase Overview

> Historical snapshot only. Current active planning lives under `.plan/`, not `.plans/`.

## Phase Structure

8 phases, each with explicitly defined parallel tracks.
Every phase produces **independently operational deliverables** upon completion.

| Phase | Name | Deliverable | Est. Duration |
|-------|------|-------------|---------------|
| 1 | Foundation | `docker compose up` → infrastructure running | 1 week |
| 2 | Core Services | SMTP/Auth/Filter services accept connections | 1.5 weeks |
| 3 | TLS & Mail Delivery | E2E flow: receive → filter → store | 1 week |
| 4 | Client Access | Read/write mail via Thunderbird | 2 weeks |
| 5 | Auth & User Mgmt | OIDC login + Alias/Mailbox CRUD + RBAC + API Keys | 2 weeks |
| 6 | Email Security | SPF/DKIM/DMARC pass, spam filter operational | 1.5 weeks |
| 7 | Advanced Features | IDLE, queue/retry, MIME/attachments | 2 weeks |
| 8 | Ops & Hardening | Dashboard, Admin API, monitoring, security hardening, i18n | 1.5 weeks |

---

## Service List

| Service | Role | Port | Scaling |
|---------|------|------|---------|
| `smtp-inbound` | Receive external mail, initial validation | 25 | Horizontal (stateless) |
| `smtp-outbound` | Send mail, queue processing, retries | 587, 465 | Horizontal (Kafka consumer) |
| `imap` | Mail client access | 993 | Horizontal (session-based) |
| `auth` | User authentication/management, OIDC integration | Internal | Horizontal (stateless) |
| `filter` | Spam filter pipeline | Internal | Horizontal (Kafka consumer) |
| `api` | Admin REST API (dashboard backend) | 8080 | Horizontal (stateless) |
| `dashboard` | Admin dashboard (React + Chakra UI) | 3000 | Static file serving |

---

## Dependency Graph

```
Phase 1: Foundation
    │
    ├─────────────┬─────────────┐
    ▼             ▼             ▼
  Phase 2A      Phase 2B      Phase 2C
  SMTP Inbound  Auth Core     Filter Engine
  (service)     (service)     (service)
    │             │             │         ← 3 parallel
    └─────────────┴─────────────┘
                  │
                  ▼
            Phase 3: TLS & Mail Delivery
                  │
         ┌────────┴────────┐
         ▼                 ▼
       Phase 4A          Phase 4B
       IMAP              SMTP Outbound    ← 2 parallel
         │                 │
         └────────┬────────┘
                  │
     ┌────────┬───┴───┬────────┐
     ▼        ▼       ▼        ▼
   Phase 5A Phase 5B Phase 5C Phase 5D
   OIDC     Alias/   RBAC    API Key     ← 4 parallel
   (generic) Domain/  Engine  Management
             Mailbox
     │        │       │        │
     └────────┴───┬───┴────────┘
                  │
    ┌─────────────┼─────────────┐
    ▼             ▼             ▼
  Phase 6A      Phase 6B      Phase 6C
  DKIM Sign     Spam Filters  Plugin Sys    ← 3 parallel
    │             │             │
    └─────────────┴─────────────┘
                  │
    ┌─────────────┼─────────────┐
    ▼             ▼             ▼
  Phase 7A      Phase 7B      Phase 7C
  IMAP Adv      Outbound Q    MIME          ← 3 parallel
    │             │             │
    └─────────────┴─────────────┘
                  │
     ┌─────────────┼─────────────┐
     ▼             ▼             ▼
   Phase 8A      Phase 8B      Phase 8C
   Dashboard     Admin API     Monitoring    ← 3 parallel
   (React+Chakra) +CLI
```

---

## Timeline (Gantt)

```
Week:  1     2     3     4     5     6     7     8     9    10    11    12
       ┃     ┃     ┃     ┃     ┃     ┃     ┃     ┃     ┃     ┃     ┃     ┃
P1     ██████████████
P2A         ░░░░░░░░░░░░░░░
P2B         ░░░░░░░░░░░░░░░          ← P2 A/B/C concurrent
P2C         ░░░░░░░░░░░░░░░
P3                   ██████████████
P4A                        ░░░░░░░░░░░░░░░░░░░
P4B                        ░░░░░░░░░░░░░░░░░░░  ← P4 A/B concurrent
P5A                                    ░░░░░░░░░░░░░░░░░
P5B                                    ░░░░░░░░░░░░░░░░░  ← P5 A/B/C/D concurrent
P5C                                    ░░░░░░░░░░░░░░░░░
P5D                                    ░░░░░░░░░░░░░░░░░
P6A                                              ░░░░░░░░░░░░░
P6B                                              ░░░░░░░░░░░░░  ← P6 A/B/C concurrent
P6C                                              ░░░░░░░░░░░░░
P7A                                                        ░░░░░░░░░░░░░░░
P7B                                                        ░░░░░░░░░░░░░░░  ← P7 concurrent
P7C                                                        ░░░░░░░░░░░░░░░
P8A                                                                   ░░░░░░░░░░░░░
P8B                                                                   ░░░░░░░░░░░░░
P8C                                                                   ░░░░░░░░░░░░░

       ┃     ┃     ┃     ┃     ┃     ┃     ┃     ┃     ┃     ┃     ┃     ┃
       █ = Sequential (prerequisite)    ░ = Parallelizable
```

---

## Milestones

### M1: "Infrastructure is up" (Phase 1 complete)
- `docker compose up` → PostgreSQL, Redis, Kafka, empty service containers running
- DB schema created via Alembic migration

### M2: "Services respond" (Phase 2 complete)
- telnet to SMTP port 25 → banner displayed
- auth service `/health` returns 200 OK
- filter service listening on Kafka topic `mail.inbound`

### M3: "Mail is stored" (Phase 3 complete)
- External mail sent → SMTP received → filter passed → stored in PostgreSQL
- STARTTLS operational

### M4: "Thunderbird works" (Phase 4 complete)
- Add IMAP account in Thunderbird → browse INBOX → read mail
- Compose mail in Thunderbird → send → recipient receives
- API key authentication works for SMTP/IMAP

### M5: "OIDC login + Alias + RBAC + API Keys" (Phase 5 complete)
- OIDC (Google, Keycloak, GitHub, etc.) login → mail usage enabled
- Add alias → mail received at alias is delivered to the target mailbox
- RBAC: super_admin/domain_admin/operator/auditor/mailbox_user roles operational, custom role/policy creation
- Mailbox RBAC enforced on SMTP/IMAP, API key management, shared mailbox delegation

### M6: "No spam flag from Gmail" (Phase 6 complete)
- Outbound mail headers: SPF=pass, DKIM=pass, DMARC=pass
- Inbound mail: spam score calculated → Junk folder classification

### M7: "Full features" (Phase 7 complete)
- IMAP IDLE for real-time new mail notification
- Send failure → automatic retry → bounce message generated
- Mail with attachments processed correctly

### M8: "Production ready" (Phase 8 complete)
- Admin Dashboard (React + Chakra UI) manages users/domains/queues/settings
- Admin API + CLI for user/domain/queue management
- Metrics collection + structured logging
- Rate limiting + security audit passed
- i18n switching (ko/en) works in dashboard

---

## Per-Phase Test Strategy Summary

| Phase | Unit Tests | Integration Tests | E2E Tests |
|-------|------------|-------------------|-----------|
| 1 | Model serialization, config loading | DB connection, Redis connection, Kafka connection | docker compose up verification |
| 2 | Command parsing, state machine, hashing | SMTP session, auth flow | — |
| 3 | TLS context, mail routing | E2E receive→filter→store | telnet mail send |
| 4 | IMAP parse/format, relay logic | IMAP session, outbound flow | Thunderbird connection |
| 5 | Token verification, alias resolution, API key hashing/validation, mailbox CRUD logic, RBAC policy evaluation | OAuth flow, alias CRUD, API key auth flow, mailbox permission checks | OAuth login, API key SMTP/IMAP login |
| 6 | SPF/DKIM/DMARC parsing | Filter pipeline E2E | Gmail send test |
| 7 | IDLE logic, queue state machine, MIME | Queue retry, IMAP real-time | Full mail flow |
| 8 | API routing, metrics calculation, Dashboard: component tests (Vitest), i18n key coverage | API → service integration | Production scenarios |

See [testing-strategy.md](./testing-strategy.md) for detailed test strategy.
