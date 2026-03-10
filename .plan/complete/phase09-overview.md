# Phase 9 — Admin ERP + User Portal + DNS Flexibility Refactor

> **Outcome:** Replace the current mixed dashboard with a dense ERP-style admin console (`/admin/*`) and a separate mailbox access portal (`/portal/*`). Tighten mailbox-scoped permissions for SMTP/IMAP users. Remove email aliases. Preserve catch-all routing. Add explicit domain routing controls. Expand DNS flexibility. Add OIDC provider management.
> **Estimated duration:** 3–4 weeks
> **Prerequisites:** Phase 8 complete (Dashboard, Admin API, Auth, DKIM, outbound pipeline operational)
> **Parallel tracks:** 9A ∥ 9B ∥ 9C ∥ 9D ∥ 9E (with dependency constraints below)

---

## Parallel Track Structure

```
Phase 8 Complete
    │
    ├──→ [Track 9A] Access Model + API Boundaries ─── FOUNDATION (must land first)
    │         │
    │         ├──→ [Track 9B] Admin ERP UX ──────────── dense admin IA, layout, workbench pages
    │         │
    │         ├──→ [Track 9C] User Portal ───────────── limited mailbox access portal
    │         │
    │         └──→ [Track 9D] DNS + Routing ─────────── catch-all, postmaster, DKIM/DMARC freedom
    │
    └──→ [Track 9E] OIDC + Alias Removal ───────────── provider management, phased alias deletion
```

### Dependency Rules

| Track | Can start | Blocked until |
|-------|-----------|---------------|
| 9A | Immediately | — |
| 9B | Shell scaffold immediately; page integration after 9A | 9A-02, 9A-04 |
| 9C | Shell scaffold immediately; data views after 9A | 9A-02, 9A-04, 9A-05 |
| 9D | Model work immediately; guide/verify after 9D-02 | 9A for routing UI integration |
| 9E-01..02 (OIDC) | Immediately | — |
| 9E-03..05 (Alias removal) | After 9B, 9C, 9D routing is validated | 9D-01, 9D-02 |

---

## Scope

### In Scope
- Split frontend into Admin ERP (`/admin/*`) and User Portal (`/portal/*`)
- Extend mailbox-centric RBAC with history/log/audit actions
- Ensure `MAIL FROM` is constrained to authorized mailboxes only
- Add mailbox-scoped inbox/sent history and delivery log visibility
- Add admin OIDC provider management (CRUD + runtime reload)
- Remove email alias functionality (UI, API, model, delivery paths)
- Keep domain catch-all routing
- Add explicit domain routing controls (`postmaster_mailbox_id`, `abuse_mailbox_id`)
- Expand DNS override flexibility (structured advanced fields + optional raw overrides)

### Out of Scope
- Full webmail compose/read client
- Consumer-style mailbox app
- Raw-only DNS editing (structured mode remains primary)
- SAML implementation work (covered separately in Phase 10)

---

## Product Decisions (Locked)

These decisions are immutable for Phase 9. Agents must not deviate.

| # | Decision | Rationale |
|---|----------|-----------|
| P9-D1 | Admin and portal are separate route trees | Admin-only dashboard rule (AGENTS.md) + clean UX boundary |
| P9-D2 | Permissions are mailbox-scoped, not user-scoped | Shared/delegated mailbox operations require resource-level access control |
| P9-D3 | `mail:send` does not imply log visibility | Enables send-only delegation without information leakage |
| P9-D4 | Aliases are removed | Mailbox creation + catch-all replaces alias functionality |
| P9-D5 | Catch-all is preserved | `Domain.catch_all_mailbox_id` remains; routing stays mailbox-based |
| P9-D6 | `postmaster` becomes explicit routing config | Domain routing exposes configurable postmaster/abuse mailbox targets |
| P9-D7 | DNS flexibility via structured fields first, raw override second | Safe editing by default; raw override for advanced operators |

### Superseded Pre-Phase-9 Behavior

Phase 9 intentionally changes several behaviors defined in historical `.plan/complete/*` documents.
Those documents remain useful for implementation history, but they are no longer normative for
the areas listed below once Phase 9 begins.

- Alias CRUD, alias routing, alias RBAC seed data, and alias UI are deprecated by Phase 9.
- The dashboard becomes a dual-surface app with distinct `/admin/*` and `/portal/*` trees.
- Mailbox-scoped visibility actions extend the pre-Phase-9 RBAC model.
- Domain routing becomes explicitly configurable in addition to already-completed direct mailbox behavior.

### Historical Document Status

Files under `.plan/complete/*` should be treated as historical snapshots of pre-Phase-9 design and
implementation planning. Where they conflict with this Phase 9 plan, this document and its track
documents are authoritative.

---

## Track Summary

| Track | File | Scope | Tasks | Tests |
|-------|------|-------|-------|-------|
| 9A | `phase09a-access-model.md` | Mailbox-scoped permissions, `/me` contracts, auth dependencies, route guards | 5 | 17 |
| 9B | `phase09b-admin-erp.md` | ERP shell, grouped navigation, dense layout, workbench pages | 7 | 15 |
| 9C | `phase09c-user-portal.md` | Portal shell, mailbox capability views, history, delivery status, self-service | 5 | 20 |
| 9D | `phase09d-dns-routing.md` | Catch-all retention, postmaster routing, DKIM/DMARC/SPF/TLS-RPT flexibility, raw overrides | 9 | 27 |
| 9E | `phase09e-oidc-alias.md` | OIDC provider management, alias UI/API/model/delivery removal | 5 | 25 |

---

## Recommended Implementation Order

```
Week 1:
  9A-01 .. 9A-05   Access model foundations
  9B-01 .. 9B-02   Admin shell scaffold (no data integration yet)
  9C-01             Portal shell scaffold
  9D-01 .. 9D-04   Domain routing model + DNS override model expansion
  9E-01 .. 9E-02   OIDC provider management (independent)

Week 2:
  9B-03 .. 9B-07   Admin ERP pages (depends on 9A)
  9C-02 .. 9C-05   Portal data views (depends on 9A)
  9D-05 .. 9D-09   DKIM/DMARC/SPF/TLS-RPT flexibility + guide/verify updates

Week 3:
  9E-03 .. 9E-05   Alias removal (depends on 9D routing validation)
  Integration testing across all tracks
  Validation gates

Week 4 (buffer):
  Regression fixes
  Edge case hardening
  Final acceptance
```

---

## Validation Gates

Each gate must pass before the phase is considered complete.

### Gate 1: Access Integrity
- [ ] Authenticated user cannot `MAIL FROM` an unauthorized mailbox
- [ ] Delegate with `mail:send` only can send but cannot view mailbox history
- [ ] Delegate with `mail:history:read` can view sent/inbox history
- [ ] Portal users cannot access admin-only routes or data
- [ ] Admin users can access both admin and portal areas

### Gate 2: UX Boundary Integrity
- [ ] Admin IA is clearly distinct from portal IA
- [ ] No mailbox-user flow relies on admin-only pages
- [ ] Dense ERP styling is applied consistently in the admin area
- [ ] Portal renders without admin navigation sections

### Gate 3: Routing Integrity
- [ ] Direct mailbox delivery works
- [ ] `postmaster@domain` routing resolves through configured mailbox
- [ ] Catch-all routing works for unmatched local parts
- [ ] Alias removal does not regress non-alias delivery behavior
- [ ] `no route` case returns appropriate SMTP response

### Gate 4: DNS Integrity
- [ ] DKIM DNS guide output reflects actual active/selected selector
- [ ] DMARC advanced structured fields render correct TXT record
- [ ] Raw DNS overrides take precedence when present
- [ ] Domain routing influences report mailbox defaults where configured
- [ ] Null override values fall back to global defaults cleanly

### Gate 5: OIDC Integrity
- [ ] New providers can be created and listed from the admin console
- [ ] Provider configuration reaches auth runtime behavior
- [ ] Login page provider listing reflects active provider state
- [ ] Client secrets are never exposed in API responses

---

## Risks

| # | Risk | Impact | Mitigation |
|---|------|--------|------------|
| R1 | Permission drift between JWT claims and `/me` APIs | Portal shows wrong mailbox capabilities | 9A-05 explicitly addresses claim/API consistency |
| R2 | Alias removal regression | Inbound delivery breaks for non-alias addresses | Alias removal (9E-03..05) is sequenced after routing validation |
| R3 | DNS editor complexity | Validation/UX burden from structured + raw modes | Raw override is opt-in; structured mode is always available |
| R4 | OIDC runtime drift | Dashboard config doesn't reach auth runtime | 9E-02 requires runtime reload verification |
| R5 | Portal scope creep toward webmail | Feature bloat, violates non-goal | P9-D1 and portal guidance enforce constraint |

---

## Acceptance Criteria

- [ ] `http://localhost:3000/admin/` → admin login → dense ERP overview with grouped navigation
- [ ] `http://localhost:3000/portal/` → mailbox user login → portal with mailbox list and capability indicators
- [ ] Admin: Domains → domain detail → DNS overrides with DKIM selector choice, DMARC advanced fields, raw override option
- [ ] Admin: Domains → domain detail → Routing tab with postmaster/abuse/catch-all mailbox configuration
- [ ] Admin: Identity → OIDC Providers → create/update/deactivate provider with discovery test
- [ ] Admin: Mailboxes → mailbox detail → delegates, quota, inbox/sent counters, recent failures
- [ ] Admin: Delivery → queue + sent history + failure log in dense table views
- [ ] Portal: My Mailboxes → shows owned + delegated mailboxes with send/read/history capability flags
- [ ] Portal: Inbox/Sent History → shows mailbox-scoped message history (only when `mail:history:read` granted)
- [ ] Portal: Delivery Status → shows outbound results (only when `mail:delivery-log:read` granted)
- [ ] Portal: API Keys → self-service create/revoke
- [ ] SMTP: authenticated user sends from unauthorized mailbox → rejected
- [ ] SMTP: delegate with `mail:send` sends from shared mailbox → accepted
- [ ] Inbound: `postmaster@domain` → delivered to configured postmaster mailbox
- [ ] Inbound: unknown address with catch-all → delivered to catch-all mailbox
- [ ] Inbound: alias resolution path no longer executes
- [ ] DKIM: custom selector `marketing._domainkey.example.com` appears in DNS guide
- [ ] DMARC: `adkim=s; aspf=s; fo=1` renders in generated TXT record when configured
- [ ] OIDC: newly created provider appears in login page provider buttons
- [ ] No alias navigation, pages, or API endpoints remain accessible
- [ ] `pytest` all tests pass (unit + integration)
- [ ] `vitest` all dashboard tests pass
- [ ] Docker Compose full stack startup → all services healthy
