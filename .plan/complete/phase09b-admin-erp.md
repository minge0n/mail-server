# Phase 9B — Admin ERP UX Refactor

> **Outcome:** The current flat dashboard is replaced with a dense, ERP-style admin console under `/admin/*`. Navigation is grouped by operational domain. Pages use compact data grids, summary strips, and detail panes instead of decorative cards. The admin area feels like an operations workbench, not a generic SaaS CRUD app.
> **Estimated duration:** 5–7 days
> **Prerequisites:** 9A-02 (permission actions registered), 9A-04 (admin auth dependency unchanged)
> **Depends on:** 9A foundations for page-level data integration
> **Parallel with:** 9B-01..02 (shell scaffold) can start immediately; 9B-03..07 require 9A

---

## Why This Track Exists

The current dashboard has a flat sidebar with all pages at the same level, dark-heavy styling optimized for aesthetics over information density, and no distinction between admin and non-admin flows. For a mail server operations console, this is the wrong trade-off.

Operators need:
- high information density per screen,
- grouped navigation that reflects operational domains,
- list/detail workflows instead of modal-heavy CRUD,
- compact tables with inline status indicators,
- quick access to cross-cutting concerns (queue health, delivery failures, DNS state).

This track rebuilds the admin shell and core pages to match that need.

---

## Affected Files

### New Files
- `apps/dashboard/src/layouts/AdminLayout.tsx` — admin shell (nav + toolbar + workspace)
- `apps/dashboard/src/layouts/AdminNav.tsx` — grouped section navigation
- `apps/dashboard/src/pages/admin/Overview.tsx` — operations overview
- `apps/dashboard/src/pages/admin/identity/Users.tsx` — user management (migrated)
- `apps/dashboard/src/pages/admin/identity/Roles.tsx` — role management (migrated)
- `apps/dashboard/src/pages/admin/identity/Policies.tsx` — policy management (migrated)
- `apps/dashboard/src/pages/admin/identity/OidcProviders.tsx` — OIDC provider management (new, 9E)
- `apps/dashboard/src/pages/admin/domains/DomainList.tsx` — domain inventory
- `apps/dashboard/src/pages/admin/domains/DomainDetail.tsx` — domain workbench (tabs)
- `apps/dashboard/src/pages/admin/mailboxes/MailboxList.tsx` — mailbox inventory
- `apps/dashboard/src/pages/admin/mailboxes/MailboxDetail.tsx` — mailbox workbench
- `apps/dashboard/src/pages/admin/delivery/Queue.tsx` — queue operations (migrated)
- `apps/dashboard/src/pages/admin/delivery/SentHistory.tsx` — sent history (new)
- `apps/dashboard/src/pages/admin/delivery/FailureLog.tsx` — failure/bounce log (new)
- `apps/dashboard/src/pages/admin/security/Filters.tsx` — filter settings (migrated)
- `apps/dashboard/src/pages/admin/security/ApiKeys.tsx` — API key admin (migrated)
- `apps/dashboard/src/pages/admin/system/Settings.tsx` — server settings (migrated)
- `apps/dashboard/src/pages/admin/system/Health.tsx` — service health (new)

### Modified Files
- `apps/dashboard/src/app.tsx` — route tree restructured
- `apps/dashboard/src/components/layout.tsx` — deprecated or removed
- `apps/dashboard/src/theme/index.ts` — density and color adjustments
- `apps/dashboard/src/styles/themes.css.ts` — surface/spacing token updates
- `apps/dashboard/src/i18n/locales/en.json` — new admin nav/section keys
- `apps/dashboard/src/i18n/locales/ko.json` — new admin nav/section keys

---

## 9B-01: Create the Admin Shell

Replace the current single-shell layout with a dedicated admin layout under `/admin/*`.

- [ ] Create `AdminLayout.tsx` with the following regions:
  - **Left navigation** — collapsible, grouped by section
  - **Top bar** — user info, language switcher, logout, global search (placeholder)
  - **Page toolbar** — contextual actions, breadcrumb
  - **Main workspace** — page content area
- [ ] Create `AdminNav.tsx` with grouped navigation sections:
  ```
  Overview

  Identity
    Users
    Roles & Policies
    OIDC Providers

  Domains
    Domain List

  Mailboxes
    Mailbox List

  Delivery
    Queue
    Sent History
    Failures & Bounces

  Security
    Filters
    API Keys

  System
    Settings
    Health
  ```
- [ ] Wire `/admin/*` routes in `app.tsx` using `AdminLayout` as the parent layout
- [ ] Protect all `/admin/*` routes with `require_dashboard_access` (existing admin guard)
- [ ] Add i18n keys for all navigation labels (`adminNav.overview`, `adminNav.identity`, etc.)

### Pass Criteria
- `/admin/` renders the admin shell with grouped navigation
- Navigation sections expand/collapse correctly
- Non-admin users are redirected to login or portal
- All navigation labels render in both `ko` and `en`

---

## 9B-02: Rework Visual Density and Layout Language

Adjust the theme and component defaults to achieve a compact, operations-oriented visual system.

- [ ] Update `apps/dashboard/src/theme/index.ts`:
  - Reduce default spacing scale for admin pages
  - Tighten table row heights (32–36px instead of default ~48px)
  - Reduce badge sizes
  - Reduce card padding where cards are still used
- [ ] Update `apps/dashboard/src/styles/themes.css.ts`:
  - Shift canvas background toward a lighter neutral (not pure white, but brighter than current `#000000`)
  - Keep surface/border contrast but reduce visual weight
  - Ensure text remains highly readable at smaller sizes
- [ ] Establish admin-specific component patterns:
  - **Summary strip** — horizontal row of key metrics with labels, used at the top of workbench pages
  - **Data grid** — compact table with sortable columns, inline status badges, row-click for detail
  - **Detail pane** — right-side or below-grid panel showing selected item details
  - **Action toolbar** — horizontal bar above grid with filters, search, and bulk actions
- [ ] Keep mobile access functional but do not optimize for mobile-first

### Pass Criteria
- Admin tables render with visibly denser rows than the current dashboard
- Summary strips display 4–6 metrics in a single horizontal row
- The overall visual impression is "operations console" not "marketing dashboard"

---

## 9B-03: Rebuild Overview as Operations Workbench

Replace the current dashboard home with a dense operations overview.

- [ ] Create `apps/dashboard/src/pages/admin/Overview.tsx`
- [ ] Summary strip at top:
  - Queue totals (pending / sending / deferred / failed)
  - Delivery success rate (last 24h)
  - Domain count + verification summary (N verified / M total)
  - Active mailbox count
  - Service health indicator (all up / degraded / down)
- [ ] Recent activity panels (compact, not card-heavy):
  - Recent delivery failures (last 10, with sender/recipient/error)
  - Recent queue state changes
  - Recent domain verification changes
- [ ] All data fetched via existing admin API endpoints (`/queue/stats`, `/health`, `/domains`, etc.)

### Pass Criteria
- Overview renders with real data from API (or gracefully with loading states)
- Summary strip shows at least 5 metrics
- Recent activity panels show tabular data, not large cards
- Page loads in under 2 seconds with mock data

---

## 9B-04: Rebuild Domains as Admin Workbench

Replace the current domains page with a list/detail workbench.

- [ ] Create `DomainList.tsx`:
  - Compact data grid with columns: name, status, MX/SPF/DKIM/DMARC verification badges, catch-all indicator, active DKIM selector, DNS override indicator
  - Row click → navigate to domain detail
  - Action toolbar: add domain, search, filter by verification state
- [ ] Create `DomainDetail.tsx` with tabs:
  - **Overview** — domain summary, verification state, routing summary
  - **Verification** — DNS verification results with re-check button
  - **DNS Guide** — expected vs current records table
  - **DNS Overrides** — structured override editor (expanded in 9D)
  - **DKIM Keys** — key list, generate, rotate (existing functionality, migrated)
  - **Routing** — postmaster/abuse/catch-all mailbox configuration (new, 9D)
- [ ] Migrate existing domain functionality into the new structure

### Pass Criteria
- Domain list renders with verification badges inline
- Domain detail tabs switch without page reload
- Existing DNS verification and DKIM key management work in the new layout
- Routing tab renders (placeholder content acceptable until 9D)

---

## 9B-05: Rebuild Mailboxes as Primary Operational Entity

Replace the current mailboxes page with a first-class admin workbench.

- [ ] Create `MailboxList.tsx`:
  - Compact data grid: address, type badge, owner, domain, quota usage bar, status badge, delegate count
  - Action toolbar: create shared mailbox, search, filter by type/domain/status
  - Row click → navigate to mailbox detail
- [ ] Create `MailboxDetail.tsx`:
  - **Summary** — type, owner, quota (progress bar), used bytes, active/inactive
  - **Delegates** — delegate list with permissions, grant/revoke actions (existing, migrated)
  - **History** — inbox/sent message count, recent activity summary (data from 9A/9C APIs)
  - **Delivery** — recent outbound results for this mailbox (data from 9A/9C APIs)
  - **Routing** — whether this mailbox serves as postmaster/abuse/catch-all for any domain
- [ ] Remove all alias-related UI concepts from mailbox views

### Pass Criteria
- Mailbox list renders with type/quota/delegate columns
- Mailbox detail shows delegates with permission badges
- No alias references remain in mailbox views
- Create shared mailbox flow works from the new UI

---

## 9B-06: Add Delivery Operations Views

Add dense delivery monitoring views under the Delivery section.

- [ ] Migrate `Queue.tsx` into `apps/dashboard/src/pages/admin/delivery/Queue.tsx`:
  - Compact queue table with status filter, pagination
  - Inline retry/delete actions
  - Flush deferred button
- [ ] Create `SentHistory.tsx`:
  - Data grid: sender, recipient, subject (truncated), status, sent_at
  - Filter by domain, mailbox, date range, status
  - Row click → message detail (metadata only, not full body)
- [ ] Create `FailureLog.tsx`:
  - Data grid: sender, recipient, status (deferred/failed/bounced), error message (truncated), retry count, last attempt
  - Filter by status, domain, date range
  - Row click → full error detail

### Pass Criteria
- Queue page works identically to current but in the new admin layout
- Sent history renders with real data from the history API (or loading state if API not yet implemented)
- Failure log distinguishes deferred, failed, and bounced entries

---

## 9B-07: Migrate Remaining Admin Pages

Move existing pages into the new admin route tree without functional changes.

- [ ] **Identity → Users** — migrate `Users.tsx` into `admin/identity/Users.tsx`
- [ ] **Identity → Roles & Policies** — migrate `Roles.tsx` and `Policies.tsx` into `admin/identity/`
- [ ] **Security → Filters** — migrate `Filters.tsx` into `admin/security/Filters.tsx`
- [ ] **Security → API Keys** — migrate API key admin view into `admin/security/ApiKeys.tsx`
- [ ] **System → Settings** — migrate `Settings.tsx` into `admin/system/Settings.tsx`
- [ ] **System → Health** — extract health display from current Dashboard.tsx into `admin/system/Health.tsx`
- [ ] Remove old top-level page files that are fully migrated
- [ ] Remove the old flat `layout.tsx` sidebar navigation
- [ ] Update all route references in `app.tsx`

### Pass Criteria
- All existing admin functionality is accessible under `/admin/*`
- No old top-level routes remain for migrated pages
- Old flat sidebar is removed
- All migrated pages render correctly in the new admin shell

---

## Tests

| ID | Type | Target | Assertion |
|----|------|--------|-----------|
| 9B-T01 | unit | AdminLayout | grouped navigation renders all expected sections |
| 9B-T02 | unit | AdminNav | sections expand/collapse; active route is highlighted |
| 9B-T03 | unit | Overview | summary strip renders 5+ metrics with mock data |
| 9B-T04 | unit | Overview | recent activity panels render tabular data |
| 9B-T05 | unit | DomainList | domain grid renders with verification badges |
| 9B-T06 | unit | DomainDetail | tab switching works without page reload |
| 9B-T07 | unit | MailboxList | mailbox grid renders with type/quota/delegate columns |
| 9B-T08 | unit | MailboxDetail | delegate list renders with permission badges |
| 9B-T09 | unit | MailboxDetail | no alias references in rendered output |
| 9B-T10 | unit | Queue | queue table renders with status filter (migrated) |
| 9B-T11 | unit | SentHistory | sent history grid renders with mock data |
| 9B-T12 | unit | FailureLog | failure log distinguishes deferred/failed/bounced |
| 9B-T13 | unit | i18n | all admin nav labels render in ko and en |
| 9B-T14 | e2e | Admin UX | admin navigates Overview → Domains → Mailboxes → Delivery without route leakage |
| 9B-T15 | e2e | Admin UX | non-admin user cannot access `/admin/*` routes |

---

## Acceptance Criteria

- [ ] `/admin/` renders a grouped navigation with Overview, Identity, Domains, Mailboxes, Delivery, Security, System sections
- [ ] Admin tables use compact row heights (32–36px)
- [ ] Overview page shows queue totals, delivery rate, domain verification summary, service health
- [ ] Domain detail has tabs: Overview, Verification, DNS Guide, DNS Overrides, DKIM Keys, Routing
- [ ] Mailbox detail shows type, owner, delegates, quota, history summary
- [ ] Delivery section has Queue, Sent History, Failures & Bounces pages
- [ ] All existing admin functionality works in the new layout
- [ ] Old flat sidebar navigation is removed
- [ ] No alias-related UI elements remain in admin pages
- [ ] All navigation labels are i18n-aware (ko + en)
- [ ] All 15 tests pass
