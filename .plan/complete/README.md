# .plan/complete/ — Historical Plan Index

> **Historical snapshot only.** Do not treat this directory as the current project entry point.
> Use `AGENTS.md` and active files under `.plan/` for current planning.

---

## Document Categories

### Status & Entry Point

| File | Description |
|------|-------------|
| [`STATUS.md`](./STATUS.md) | Current progress, completed work, implementation order, key decisions |
| [`README.md`](./README.md) | This file. Plan document index |

### Overall Roadmap

| File | Description | Lines |
|------|-------------|------:|
| [`overview.md`](./overview.md) | 8-Phase structure, dependency graph, Gantt chart, milestones | 181 |
| [`00-mvp-dashboard.md`](./00-mvp-dashboard.md) | **MVP scope** — Dashboard first, 4 tracks (MVP-A/B/C/D) | 463 |

### Per-Phase Implementation Specs

Read in order. Tracks (A/B/C) within each Phase can be parallelized.

| File | Phase | Tracks | Key Deliverables | Lines |
|------|-------|--------|-----------------|------:|
| [`phase01-foundation.md`](./phase01-foundation.md) | 1 | Single | uv workspace, shared library, DB models (incl. Mailbox, ApiKey), Docker Compose | 276 |
| [`phase02-core-services.md`](./phase02-core-services.md) | 2 | A∥B∥C | SMTP Inbound, Auth Core, Filter Engine | 383 |
| [`phase03-tls-delivery.md`](./phase03-tls-delivery.md) | 3 | A∥B | TLS, inbound→filter→store E2E | 182 |
| [`phase04-client-access.md`](./phase04-client-access.md) | 4 | A∥B | IMAP server, SMTP Outbound | 451 |
| [`phase05-auth-users.md`](./phase05-auth-users.md) | 5 | A∥B∥C∥D | OIDC, aliases/domains, RBAC Engine (incl. mailbox-level RBAC + API keys) | 548 |
| [`phase06-email-security.md`](./phase06-email-security.md) | 6 | A∥B∥C | DKIM signing, 5 spam filters, plugins | 279 |
| [`phase07-advanced.md`](./phase07-advanced.md) | 7 | A∥B∥C | IMAP IDLE, outbound queue hardening, MIME | 315 |
| [`phase08-ops.md`](./phase08-ops.md) | 8 | A∥B∥C | Dashboard (i18n: ko/en), Admin API+CLI, monitoring, Mailbox/API key management pages | 577 |

### Architecture Deep-dive Documents

Referenced during Phase implementation. Can be read independently.

| File | Topic | Referenced by Phase | Lines |
|------|-------|-------------------|------:|
| [`auth-system.md`](./auth-system.md) | Auth architecture (Local + OIDC + API keys, recipient resolution) | 2B, 5A | 709 |
| [`rbac-system.md`](./rbac-system.md) | AWS IAM-like RBAC (roles, policies, evaluation algorithm, mailbox-level mail:* actions) | 1, 5C, 8A | 1285 |
| [`spam-filter.md`](./spam-filter.md) | Spam filter pipeline (Protocol, scoring, plugins) | 2C, 6B, 6C | 274 |
| [`project-structure.md`](./project-structure.md) | Directory structure, inter-service communication, dependencies | All | 279 |
| [`docker-deploy.md`](./docker-deploy.md) | Docker Compose, Dockerfiles, ports, environment variables | 1, All | 449 |
| [`testing-strategy.md`](./testing-strategy.md) | Test pyramid, fixtures, CI pipeline | All | 508 |

### Agent Prompts

Used for driving consistent agent behavior.

| File | Description | Lines |
|------|-------------|------:|
| [`IMPLEMENTATION-PROMPT.md`](./IMPLEMENTATION-PROMPT.md) | Implementation rules and guardrails (no-code-without-permission, RFC compliance, etc.) | 354 |
| [`VERIFICATION-PROMPT.md`](./VERIFICATION-PROMPT.md) | Verification checklist for reviewing an implementation vs the plan | 150 |

---

## Reading Guide

### First-time Agent (no prior context)

```
1. STATUS.md              — Understand current state
2. README.md              — This file. Document map
3. overview.md            — Understand overall structure
4. 00-mvp-dashboard.md    — Confirm MVP scope
5. project-structure.md   — Directory structure
```

### Starting MVP Implementation

```
1. STATUS.md
2. 00-mvp-dashboard.md    — MVP 4-track details
3. project-structure.md   — File/folder structure
4. docker-deploy.md       — Docker Compose config
5. auth-system.md         — Auth model (for MVP-A)
6. testing-strategy.md    — Testing approach
```

Note: Mailbox model is included in Phase 1 DB models (auto-created with User). API key management is deferred to Phase 5. i18n scaffolding (react-i18next + language switcher) is part of MVP-C.

### Implementing a Specific Phase

```
1. STATUS.md              — Check current progress
2. phase{N}-*.md          — Phase specification
3. Related architecture docs — See STATUS.md Section 5 table
```

---

## Statistics

- Total documents: 20 (including `STATUS.md`, `README.md`)
- Total lines: historical snapshot counts only
- Plan documents: 18 (~7,661 lines; excludes `STATUS.md` and `README.md`)
- Largest file: `rbac-system.md` (1285 lines)
- Smallest file: `README.md` (103 lines)
