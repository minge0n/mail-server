# Phase 9C — User Portal

> **Outcome:** A separate mailbox access portal exists at `/portal/*` for SMTP/IMAP users. Users can see their accessible mailboxes with capability indicators, view inbox/sent history and delivery status for authorized mailboxes, manage API keys, and view their profile. The portal is explicitly not a webmail client.
> **Estimated duration:** 4–5 days
> **Prerequisites:** 9A-02 (permission actions), 9A-04 (portal auth dependency), 9A-05 (`/me/mailboxes` contract)
> **Depends on:** Track 9A foundations
> **Parallel with:** 9B (admin ERP), 9D (DNS/routing)

---

## Why This Track Exists

The current dashboard is admin-only by design (AGENTS.md rule). But users who authenticate via SMTP/IMAP — especially those with only `mailbox_user` roles — have no self-service visibility into:

- which mailboxes they can access and what they can do with each,
- whether their sent mail was delivered, deferred, or bounced,
- their inbox/sent history at a glance,
- their API key inventory.

A full webmail client is out of scope. What is needed is a constrained operational portal that answers: "What mailboxes do I have? What can I do with them? What happened to my mail?"

---

## Affected Files

### New Files
- `apps/dashboard/src/layouts/PortalLayout.tsx` — portal shell
- `apps/dashboard/src/layouts/PortalNav.tsx` — portal navigation
- `apps/dashboard/src/pages/portal/MyMailboxes.tsx` — mailbox list with capabilities
- `apps/dashboard/src/pages/portal/MailboxInbox.tsx` — inbox history for a mailbox
- `apps/dashboard/src/pages/portal/MailboxSent.tsx` — sent history for a mailbox
- `apps/dashboard/src/pages/portal/DeliveryStatus.tsx` — outbound delivery results
- `apps/dashboard/src/pages/portal/Access.tsx` — delegation/access visibility
- `apps/dashboard/src/pages/portal/ApiKeys.tsx` — self-service API key management
- `apps/dashboard/src/pages/portal/Profile.tsx` — user profile
- `apps/dashboard/src/api/hooks/useMyHistory.ts` — TanStack Query hooks for portal history APIs

### Modified Files
- `apps/dashboard/src/app.tsx` — add `/portal/*` route tree
- `apps/dashboard/src/routes/auth.ts` — portal-aware login redirect logic
- `apps/dashboard/src/i18n/locales/en.json` — portal navigation and page keys
- `apps/dashboard/src/i18n/locales/ko.json` — portal navigation and page keys

### Backend (API stubs from 9A, full implementation here)
- `services/api/src/admin_api/routes/portal_me.py` — implement history/delivery-log/audit endpoints

Implementation boundary note:
- The portal runs in the same deployable dashboard app and API service, but it is a separate
  product surface. Portal pages, portal routes, portal data loaders, and portal API modules must
  remain distinct from admin ones.

---

## 9C-01: Create the Portal Shell

Build a lightweight but distinct portal layout under `/portal/*`.

- [ ] Create `PortalLayout.tsx`:
  - Simpler than admin layout — no grouped sections, no workbench regions
  - Left navigation or top navigation (compact)
  - Top bar: user info, language switcher, logout
  - Main content area
- [ ] Create `PortalNav.tsx` with navigation items:
  ```
  My Mailboxes
  Delivery Status
  API Keys
  Profile
  ```
  Note: Inbox/Sent History are accessed from within a mailbox detail, not as top-level nav items.
- [ ] Wire `/portal/*` routes in `app.tsx` using `PortalLayout` as the parent layout
- [ ] Protect all `/portal/*` routes with `require_authenticated_user()` (from 9A-04)
- [ ] Add login redirect logic:
  - Admin-role users → redirect to `/admin/`
  - Mailbox-only users → redirect to `/portal/`
  - Users with both → default to `/admin/` with portal accessible via nav link
- [ ] Add i18n keys for portal navigation labels

### Pass Criteria
- `/portal/` renders the portal shell with navigation
- `mailbox_user`-only users see the portal after login
- Admin users are not forced into the portal
- Portal navigation renders in both `ko` and `en`

---

## 9C-02: Build Mailbox Capability Views

The primary portal landing page. Shows all mailboxes the user can access with clear capability indicators.

- [ ] Create `MyMailboxes.tsx`:
  - Fetch data from `GET /me/mailboxes` (9A-05 contract)
  - Render a table or card list with:
    - Mailbox address
    - Type badge (personal / shared / system)
    - Domain
    - Access type badge (owner / delegated)
    - Capability indicators:
      - Send ✓/✗
      - Read ✓/✗
      - History ✓/✗
      - Delivery Log ✓/✗
    - Quota usage (if applicable)
  - Row click → navigate to mailbox-specific views (inbox, sent, delivery)
- [ ] Make sendability visually prominent to reduce invalid `MAIL FROM` attempts
- [ ] Show SMTP/IMAP connection info snippet (server hostname, ports) for convenience

### Pass Criteria
- Page renders owned and delegated mailboxes with correct capability badges
- A send-only delegated mailbox shows Send ✓ and all other capabilities ✗
- An owner mailbox shows all capabilities ✓
- Empty state renders gracefully when user has no mailboxes

---

## 9C-03: Add Mailbox History Views

Provide inbox and sent history for mailboxes where the user has `mail:history:read`.

- [ ] Create `MailboxInbox.tsx`:
  - Route: `/portal/mailboxes/:id/inbox`
  - Fetch from `GET /me/mailboxes/{id}/history/inbox`
  - Guard: if `can_view_history` is false for this mailbox, show permission-denied message
  - Data grid: from, subject (truncated), date, size, flags (read/unread/flagged)
  - Pagination (cursor or offset-based)
  - No full message body rendering (this is not webmail)
- [ ] Create `MailboxSent.tsx`:
  - Route: `/portal/mailboxes/:id/sent`
  - Fetch from `GET /me/mailboxes/{id}/history/sent`
  - Same guard and layout as inbox
  - Data grid: to, subject (truncated), date, size, delivery status badge
- [ ] Implement backend endpoints (completing 9A-05 stubs):
  - `GET /me/mailboxes/{id}/history/inbox`:
    - Query `ImapFolderMessage` joined with `Message` for the INBOX folder of the mailbox
    - Guarded by `require_mailbox_access(id, "mail:history:read")`
    - Paginated response
  - `GET /me/mailboxes/{id}/history/sent`:
    - Query `ImapFolderMessage` joined with `Message` for the Sent folder of the mailbox
    - Same guard
    - Paginated response

### Pass Criteria
- Inbox history renders for an authorized mailbox
- Sent history renders for an authorized mailbox
- Unauthorized mailbox shows permission-denied, not empty data
- Pagination works correctly
- No full message body is exposed

---

## 9C-04: Add Delivery Status Visibility

Show outbound delivery results for mailboxes where the user has `mail:delivery-log:read`.

- [ ] Create `DeliveryStatus.tsx`:
  - Route: `/portal/mailboxes/:id/delivery` or `/portal/delivery` (filtered by mailbox)
  - Fetch from `GET /me/mailboxes/{id}/delivery-log`
  - Guard: if `can_view_delivery_log` is false, show permission-denied message
  - Data grid: recipient, status badge (sent/deferred/failed/bounced), error (truncated), retry count, last attempt, created_at
  - Filter by status
- [ ] Implement backend endpoint:
  - `GET /me/mailboxes/{id}/delivery-log`:
    - Query `OutboundMessage` where sender matches the mailbox address
    - Guarded by `require_mailbox_access(id, "mail:delivery-log:read")`
    - Paginated response
- [ ] Also provide a top-level `/portal/delivery` view that aggregates delivery status across all authorized mailboxes
  - Fetch delivery logs for all mailboxes where `can_view_delivery_log` is true
  - Group or filter by mailbox

### Pass Criteria
- Delivery status renders with correct status badges
- Deferred, failed, and bounced entries are visually distinct
- Unauthorized mailbox shows permission-denied
- Aggregated view shows entries from multiple authorized mailboxes

---

## 9C-05: Add Self-Service Management

Provide API key management, access visibility, and profile for portal users.

- [ ] Create `ApiKeys.tsx` (portal version):
  - Route: `/portal/api-keys`
  - Fetch from `GET /me/apikeys` (existing endpoint)
  - List: name, key prefix, allowed protocols, created_at, last_used_at, expires_at, status
  - Create: name, allowed protocols, optional expiry → full key shown once
  - Revoke: deactivate key
  - Reuse existing `useApiKeys` hooks or create portal-specific variants
- [ ] Create `Access.tsx`:
  - Route: `/portal/access`
  - Show why the user can access each mailbox:
    - Owner: "You own this mailbox"
    - Delegated: "Delegated by [admin/user] with permissions: [list]"
  - Show granted permissions per mailbox
  - Read-only view (delegation management is admin-only)
- [ ] Create `Profile.tsx`:
  - Route: `/portal/profile`
  - Show: username, email, preferred language, connected auth providers
  - Allow: language preference change
  - Show: SMTP/IMAP connection settings (hostname, ports, "use your email and API key to connect")

### Pass Criteria
- API key creation shows the full key exactly once with copy-to-clipboard
- API key revocation works
- Access page shows correct access type and permissions per mailbox
- Profile page shows user info and connection settings
- Language preference change persists

---

## Tests

| ID | Type | Target | Assertion |
|----|------|--------|-----------|
| 9C-T01 | unit | PortalLayout | portal navigation renders without admin-only sections |
| 9C-T02 | unit | PortalNav | active route is highlighted correctly |
| 9C-T03 | unit | MyMailboxes | owned + delegated mailboxes render with correct capability badges |
| 9C-T04 | unit | MyMailboxes | send-only delegated mailbox shows Send ✓, others ✗ |
| 9C-T05 | unit | MyMailboxes | empty state renders when user has no mailboxes |
| 9C-T06 | unit | MailboxInbox | inbox history grid renders with mock data |
| 9C-T07 | unit | MailboxInbox | permission-denied message shown for unauthorized mailbox |
| 9C-T08 | unit | MailboxSent | sent history grid renders with delivery status badges |
| 9C-T09 | unit | DeliveryStatus | deferred/failed/bounced entries are visually distinct |
| 9C-T10 | unit | DeliveryStatus | permission-denied message shown for unauthorized mailbox |
| 9C-T11 | unit | ApiKeys | create key → full key displayed once |
| 9C-T12 | unit | ApiKeys | revoke key → API call fired |
| 9C-T13 | unit | Access | access type (owner/delegated) renders correctly per mailbox |
| 9C-T14 | unit | Profile | user info and connection settings render |
| 9C-T15 | unit | i18n | all portal labels render in ko and en |
| 9C-T16 | integ | API | `GET /me/mailboxes/{id}/history/inbox` returns paginated messages for authorized mailbox |
| 9C-T17 | integ | API | `GET /me/mailboxes/{id}/history/inbox` returns 403 for unauthorized mailbox |
| 9C-T18 | integ | API | `GET /me/mailboxes/{id}/delivery-log` returns outbound entries for authorized mailbox |
| 9C-T19 | integ | API | `GET /me/mailboxes/{id}/delivery-log` returns 403 for unauthorized mailbox |
| 9C-T20 | e2e | Portal | mailbox user signs in → sees portal → navigates mailboxes → views history |

---

## Acceptance Criteria

- [ ] `/portal/` renders a distinct portal shell with its own navigation
- [ ] `mailbox_user`-only users are redirected to `/portal/` after login
- [ ] My Mailboxes page shows owned + delegated mailboxes with capability indicators
- [ ] Sendable mailboxes are visually prominent
- [ ] Inbox history renders for authorized mailboxes with pagination
- [ ] Sent history renders for authorized mailboxes with delivery status badges
- [ ] Delivery status shows outbound results with status filtering
- [ ] Unauthorized mailbox access shows permission-denied, not empty data
- [ ] API key self-service works (create with one-time display, list, revoke)
- [ ] Access page shows access type and permissions per mailbox
- [ ] Profile page shows user info, connection settings, and language preference
- [ ] No admin-only navigation or functionality is accessible from the portal
- [ ] All 20 tests pass
