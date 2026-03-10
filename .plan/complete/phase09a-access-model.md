# Phase 9A — Access Model + API Boundaries

> **Outcome:** Mailbox-scoped permissions are formalized and enforced. Admin and portal authorization paths are cleanly separated. `/me` contracts accurately reflect owned, delegated, and capability-derived mailbox visibility. SMTP `MAIL FROM` enforcement is tightened and surfaced to the portal.
> **Estimated duration:** 3–4 days
> **Prerequisites:** Phase 8 complete (auth service, RBAC engine, Admin API, `/me` endpoints operational)
> **Depends on:** Nothing (this is the Phase 9 foundation)
> **Blocks:** 9B page integration, 9C data views, 9D routing UI integration

---

## Why This Track Exists

The current system has the right architectural direction — SMTP outbound already checks `mail:send` against `mailbox:<from-address>` — but several gaps prevent a clean admin/portal split:

1. **Permission granularity:** There is no distinction between "can send" and "can view history" at the mailbox level. A delegate who can send as a shared mailbox automatically has the same visibility as the owner.
2. **Admin API guard reuse:** All protected routes use `require_dashboard_access()` which checks for admin-level roles. There is no self-service dependency path for authenticated mailbox users.
3. **`/me/mailboxes` incompleteness:** The current endpoint returns owned mailboxes but does not reliably surface delegated mailboxes or per-mailbox capability flags.
4. **JWT claim drift:** The `mailboxes` claim in the JWT may not match what `/me/mailboxes` returns, especially for delegated access.

Track 9A resolves all four before any UI work depends on them.

Implementation boundary note:
- The service remains the shared `api` service, but portal/self-service routes must live in
  dedicated portal modules and must not share admin router registrations or admin-only guards.
- Reusing the same service is acceptable; reusing the same route tree or authorization dependency is not.

---

## Affected Files

### Backend — Auth Service
- `services/auth/src/auth_service/rbac/engine.py` — action registry, evaluation
- `services/auth/src/auth_service/rbac/validator.py` — action validation
- `services/auth/src/auth_service/bootstrap.py` — seed policies, built-in roles
- `services/auth/src/auth_service/api.py` — JWT claims construction

### Backend — Admin API
- `services/api/src/admin_api/deps.py` — auth dependencies
- `services/api/src/admin_api/routes/portal_me.py` — portal/self-service `/me` routes

### Backend — SMTP Outbound
- `services/smtp-outbound/src/smtp_outbound/session.py` — `MAIL FROM` authorization (already correct; verify only)

### Shared Library
- `libs/mail-common/src/mail_common/schemas/mailbox.py` — mailbox capability response schema

---

## 9A-01: Formalize Mailbox Visibility Semantics

Define and enforce the following mailbox relationship categories. These must not be collapsed into a single flat list in any API contract.

- [ ] **Owned mailboxes** — mailboxes where `Mailbox.owner_id == user.id`
- [ ] **Delegated mailboxes** — mailboxes where the user has been granted scoped RBAC access (any `mail:*` action on `mailbox:<address>`)
- [ ] **Accessible mailboxes** — union of owned + delegated
- [ ] **Sendable mailboxes** — subset of accessible where `mail:send` is allowed
- [ ] **History-visible mailboxes** — subset of accessible where `mail:history:read` is allowed
- [ ] **Audit-visible mailboxes** — subset of accessible where `mail:audit:read` is allowed

Implementation:
- [ ] Add a shared utility in the auth service or shared library that, given a user ID and a DB session, returns the categorized mailbox sets
- [ ] This utility is consumed by `/me/mailboxes`, portal routes, and admin mailbox detail views

### Pass Criteria
- Utility returns correct sets for a user with: 1 owned mailbox, 1 delegated mailbox (send-only), 1 delegated mailbox (full access)
- Sets do not overlap incorrectly (e.g., a send-only delegated mailbox must not appear in history-visible)

---

## 9A-02: Extend Mailbox-Scoped Permissions

Add the following actions to the RBAC action registry and seed data. These are mailbox-scoped actions evaluated against `mailbox:<address>` resources.

| Action | Purpose | Existing? |
|--------|---------|-----------|
| `mail:read` | Read mail in a mailbox (IMAP SELECT) | Yes |
| `mail:send` | Send mail from a mailbox (SMTP MAIL FROM) | Yes |
| `mail:manage` | Manage mailbox settings (folders, flags) | Yes |
| `mail:delegate` | Grant another user access to a mailbox | Yes |
| `mail:history:read` | View inbox/sent message history for a mailbox | **New** |
| `mail:delivery-log:read` | View outbound delivery status/failures for a mailbox | **New** |
| `mail:audit:read` | View access/change audit trail for a mailbox | **New** |

Implementation:
- [ ] Register `mail:history:read`, `mail:delivery-log:read`, `mail:audit:read` in the RBAC action validator
  - File: `services/auth/src/auth_service/rbac/validator.py`
- [ ] Add these actions to the `MailboxOwnerFull` built-in policy so mailbox owners get them by default
  - File: `config.seed.yaml` and `services/auth/src/auth_service/bootstrap.py`
- [ ] Ensure the `mailbox_user` built-in role's auto-assigned scope includes these new actions for the user's own mailbox
- [ ] Ensure deny-overrides semantics are preserved (Explicit Deny > Explicit Allow > Implicit Deny)
- [ ] Keep admin/system actions (`queue:*`, `config:*`, `users:*`, `domains:*`, `system:*`) completely separate from mailbox-scoped actions

### Pass Criteria
- `mail:history:read` on `mailbox:alice@example.com` evaluates correctly for owner, delegate, and unauthorized user
- Explicit deny on `mail:history:read` overrides an allow from a broader policy
- Admin actions are not affected by mailbox-scoped permission changes

---

## 9A-03: Tighten SMTP `MAIL FROM` Enforcement Visibility

The current SMTP outbound session already checks `mail:send` against `mailbox:<from-address>`. This task ensures the enforcement is complete and that the portal can surface sendable mailboxes.

- [ ] **Verify** existing SMTP `MAIL FROM` check in `services/smtp-outbound/src/smtp_outbound/session.py` handles:
  - Owned mailbox → allow
  - Delegated mailbox with `mail:send` → allow
  - Delegated mailbox without `mail:send` → deny
  - Non-existent mailbox → deny
  - Inactive mailbox → deny
- [ ] **Add or expose** a self-service API endpoint or extend `/me/mailboxes` to clearly indicate which mailboxes are sendable
  - This is consumed by the portal to show valid "From" identities
- [ ] **Ensure** API key authentication also respects mailbox-scoped `mail:send` (API key auth → user → RBAC check on mailbox)

### Pass Criteria
- Authenticated user with no `mail:send` on `mailbox:shared@example.com` gets SMTP 550 on `MAIL FROM:<shared@example.com>`
- Same user with `mail:send` delegated gets SMTP 250 OK
- `/me/mailboxes` response clearly distinguishes sendable vs non-sendable mailboxes

---

## 9A-04: Create Separate Admin and Portal Auth Dependencies

The current `require_dashboard_access()` dependency checks for admin-level roles (`super_admin`, `domain_admin`, `operator`, `auditor`). Portal routes need a different dependency that allows any authenticated user.

- [ ] **Keep** `require_dashboard_access()` for admin routes (no change)
  - File: `services/api/src/admin_api/deps.py`
- [ ] **Add** `require_authenticated_user()` dependency for portal routes
  - Verifies JWT is valid and not expired
  - Does NOT require admin-level roles
  - Returns the decoded JWT payload
  - File: `services/api/src/admin_api/deps.py`
- [ ] **Add** `require_mailbox_access(mailbox_id, action)` dependency for mailbox-scoped portal routes
  - Verifies the authenticated user has the specified action on the specified mailbox resource
  - Returns 403 if denied
  - File: `services/api/src/admin_api/deps.py`
- [ ] **Ensure** portal routes use `require_authenticated_user()` or `require_mailbox_access()`, never `require_dashboard_access()`
- [ ] **Ensure** admin routes continue using `require_dashboard_access()` exclusively
- [ ] **Mount** portal/self-service endpoints from dedicated portal route modules (for example,
  `routes/portal_me.py` or `routes/portal/*`), not from admin routers

### Pass Criteria
- A `mailbox_user` (no admin role) can call `/me/mailboxes` successfully
- A `mailbox_user` calling an admin-only route gets 403
- A `mailbox_user` calling `/me/mailboxes/{id}/history/inbox` on an unauthorized mailbox gets 403
- A `mailbox_user` calling `/me/mailboxes/{id}/history/inbox` on an authorized mailbox gets 200

---

## 9A-05: Refactor `/me` Contracts

Update the self-service `/me` API surface so the portal has accurate, stable data contracts.

- [ ] **Refactor** `GET /me/mailboxes` to return:
  ```json
  [
    {
      "id": "uuid",
      "address": "alice@example.com",
      "type": "personal",
      "domain_name": "example.com",
      "quota_bytes": 1073741824,
      "used_bytes": 52428800,
      "is_active": true,
      "access_type": "owner",
      "capabilities": {
        "can_read": true,
        "can_send": true,
        "can_manage": true,
        "can_view_history": true,
        "can_view_delivery_log": true,
        "can_view_audit": false
      }
    },
    {
      "id": "uuid",
      "address": "info@example.com",
      "type": "shared",
      "domain_name": "example.com",
      "quota_bytes": 0,
      "used_bytes": 0,
      "is_active": true,
      "access_type": "delegated",
      "capabilities": {
        "can_read": false,
        "can_send": true,
        "can_manage": false,
        "can_view_history": false,
        "can_view_delivery_log": false,
        "can_view_audit": false
      }
    }
  ]
  ```
- [ ] **Add** portal-scoped history endpoints (route stubs; full implementation in 9C):
  - `GET /me/mailboxes/{id}/history/inbox` — guarded by `mail:history:read`
  - `GET /me/mailboxes/{id}/history/sent` — guarded by `mail:history:read`
  - `GET /me/mailboxes/{id}/delivery-log` — guarded by `mail:delivery-log:read`
  - `GET /me/mailboxes/{id}/audit` — guarded by `mail:audit:read`
- [ ] **Ensure** JWT `mailboxes` claim and `/me/mailboxes` response do not drift:
  - Option A: JWT contains only owned mailbox addresses; `/me/mailboxes` is the authoritative source for full capability data
  - Option B: JWT contains all accessible mailbox addresses with a `delegated` flag
  - **Recommended:** Option A (simpler JWT, authoritative API)
- [ ] **Add** Pydantic response schema for the new `/me/mailboxes` contract
  - File: `libs/mail-common/src/mail_common/schemas/mailbox.py`
- [ ] **Update** the canonical RBAC documentation set when implementation lands so the active
  action catalog and built-in policy descriptions stay in sync with the new mailbox visibility actions

### Pass Criteria
- `/me/mailboxes` returns both owned and delegated mailboxes with correct `access_type` and `capabilities`
- A mailbox where the user has only `mail:send` shows `can_send: true` and all other capabilities `false`
- History endpoint stubs return 403 when the user lacks the required permission
- History endpoint stubs return 200 (empty list) when the user has the required permission

---

## Tests

| ID | Type | Target | Assertion |
|----|------|--------|-----------|
| 9A-T01 | unit | RBAC | `mail:send` allowed on owned mailbox → allow |
| 9A-T02 | unit | RBAC | `mail:send` denied on unauthorized mailbox → deny |
| 9A-T03 | unit | RBAC | delegate with `mail:send` but no `mail:history:read` → history denied |
| 9A-T04 | unit | RBAC | delegate with `mail:history:read` → history allowed |
| 9A-T05 | unit | RBAC | explicit deny on `mail:history:read` overrides broader allow → denied |
| 9A-T06 | unit | `/me` | `/me/mailboxes` returns owned + delegated with correct capabilities |
| 9A-T07 | unit | `/me` | `/me/mailboxes` excludes mailboxes with zero permissions |
| 9A-T08 | unit | deps | `require_authenticated_user()` accepts valid JWT without admin role |
| 9A-T09 | unit | deps | `require_authenticated_user()` rejects expired JWT |
| 9A-T10 | unit | deps | `require_dashboard_access()` rejects `mailbox_user`-only JWT |
| 9A-T11 | unit | deps | `require_mailbox_access(id, "mail:history:read")` allows authorized user |
| 9A-T12 | unit | deps | `require_mailbox_access(id, "mail:history:read")` rejects unauthorized user |
| 9A-T13 | integ | API | `/me/mailboxes` includes delegated mailbox with correct capability flags |
| 9A-T14 | integ | API | `/me/mailboxes/{id}/history/inbox` returns 403 for unauthorized mailbox |
| 9A-T15 | integ | API | `/me/mailboxes/{id}/history/inbox` returns 200 for authorized mailbox |
| 9A-T16 | integ | SMTP | authenticated user attempts unauthorized `MAIL FROM` → rejected |
| 9A-T17 | integ | SMTP | delegate with `mail:send` can send as shared mailbox |

---

## Acceptance Criteria

- [ ] `mail:history:read`, `mail:delivery-log:read`, `mail:audit:read` are registered RBAC actions
- [ ] Built-in `MailboxOwnerFull` policy includes all new actions
- [ ] `mailbox_user` auto-assigned role grants new actions on the user's own mailbox
- [ ] `require_authenticated_user()` dependency exists and works for non-admin users
- [ ] `require_mailbox_access()` dependency exists and evaluates mailbox-scoped permissions
- [ ] `GET /me/mailboxes` returns `access_type` and `capabilities` for each mailbox
- [ ] Portal history endpoint stubs exist and enforce correct permissions
- [ ] SMTP `MAIL FROM` enforcement is verified for owned, delegated, and unauthorized cases
- [ ] All 17 tests pass
