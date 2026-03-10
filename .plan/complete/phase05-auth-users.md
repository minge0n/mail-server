# Phase 5 — Authentication Providers & User Management

> **Outcome:** Generic OIDC login (Google, GitHub, Keycloak, etc.) + alias system + domain management + mailbox management + RBAC + API key management are all operational.
> **Estimated duration:** 3 weeks
> **Prerequisites:** Phase 4 complete (IMAP + SMTP Outbound operational)
> **Parallel tracks:** 5A / 5B / 5C / 5D can proceed simultaneously

---

## Parallel Track Structure

```
Phase 4 complete
    │
    ├──→ [Track 5A] OIDC Provider (Generic) ── Google, GitHub, Keycloak, etc. external login
    │
    ├──→ [Track 5B] Alias, Domain & Mailbox ─── Alias CRUD + domain management + mailbox management
    │
    ├──→ [Track 5C] RBAC Engine ──────────────── AWS IAM-like permission evaluation + API
    │
    └──→ [Track 5D] API Key Management ────────── App-specific passwords for SMTP/IMAP
```

5A is the generic OIDC provider inside the auth service. Keycloak and all OIDC-compatible IdPs are handled by the same implementation.
5B covers auth + api services for alias, domain, and mailbox management; independent of 5A.
5C is the PolicyEngine inside the auth service + Admin API RBAC endpoints; fully independent of 5A/5B.
5D handles API key lifecycle (generation, auth, expiration); independent of 5A/5B but integrates with 5C for RBAC.

---

## Track 5A: OIDC Provider (Generic)

### 5A-01: OIDC Discovery (Auto-detection)
- [ ] `services/auth/src/auth_service/providers/oidc.py`
  - Auto-load `.well-known/openid-configuration`
    - authorization_endpoint, token_endpoint, userinfo_endpoint, jwks_uri
  - JWKS loading + caching (1-hour TTL)
  - Clear error on discovery failure (URL error, network, etc.)
  - For providers that don't support OIDC discovery, fall back to manual endpoint configuration
  - **GitHub special handling:** GitHub is OAuth2 only (not OIDC). It does NOT issue ID tokens
    and does NOT support OIDC discovery. The OIDCProvider must handle this:
    - Skip ID token verification (there is no ID token)
    - Fetch user info from userinfo_url (`https://api.github.com/user`) instead
    - Fetch verified email from `https://api.github.com/user/emails` (GitHub's user endpoint
      does not always include email; the emails endpoint returns verified/primary status)
    - Mark the provider config as `id_token_supported: false`
  - **Same code applies to all OIDC-compatible IdPs: Keycloak, Google, etc.**
  - **Algorithm restriction:** Only accept RS256, RS384, RS512, ES256, ES384, ES512 for
    ID token verification. Reject `none` and symmetric algorithms (HS256/HS384/HS512)
    to prevent algorithm confusion attacks.

### 5A-02: Authorization Code Flow + PKCE
- [ ] **Authorization URL generation:**
  - `GET /auth/oauth/{provider}/authorize`
  - PKCE: generate code_verifier → code_challenge (S256)
  - state parameter (CSRF prevention): cryptographically random, stored in Redis with 5-minute TTL
  - **nonce parameter:** cryptographically random, included in the authorization request and stored
    alongside state in Redis. Used to bind the ID token to the authorization request (prevents
    replay attacks). Must be verified in the ID token `nonce` claim after callback.
  - **redirect_uri:** must be an exact match against a pre-configured allowlist per provider.
    The allowlist is stored in the provider config (`allowed_redirect_uris`). On callback,
    the redirect_uri sent to the token endpoint must exactly match the one used in the
    authorization request. Reject any callback where the redirect_uri is not in the allowlist.
  - Temporarily store state + code_verifier + nonce + redirect_uri in Redis (5-minute TTL)
  - Return redirect URL
- [ ] **Callback handling:**
  - `GET /auth/oauth/{provider}/callback?code=...&state=...`
  - Validate state (CSRF prevention) — must match stored value in Redis; delete after use (one-time)
  - Exchange code → token (POST to token_endpoint, include redirect_uri + code_verifier)
  - Validate ID Token (skip for providers with `id_token_supported: false`, e.g. GitHub):
    - JWT signature verification (load public key from JWKS)
    - Verify issuer, audience, expiry
    - **Verify nonce:** the `nonce` claim in the ID token MUST exactly match the nonce stored
      in Redis during the authorization request. This is NOT optional — reject the token if
      the nonce is missing or mismatched. (Prevents ID token replay/injection attacks.)
    - Algorithm restriction: only RS256/RS384/RS512/ES256/ES384/ES512 (see 5A-01)
  - For GitHub (no ID token): fetch user info from userinfo_url, then fetch verified email
    from `https://api.github.com/user/emails` (see 5A-01)
  - Extract email, name from ID token claims or userinfo response

### 5A-03: User Auto-Provisioning
- [ ] On first login:
  - If no matching record in `auth_provider_links`:
    1. Create new User (username = email prefix, primary_email = email, preferred_language = 'en')
    2. Create `auth_provider_links` record (provider_type='oidc', provider_user_id=sub)
    3. Auto-create personal Mailbox (type='personal', address=primary_email, owner_id=user.id)
    4. Auto-create 5 default IMAP folders (INBOX, Sent, Drafts, Trash, Junk)
    5. Auto-assign `mailbox_user` role (scoped to own mailbox)
  - If already exists: log in as existing user
- [ ] Linking different providers with the same email:
  - Match against existing user's primary_email → add link (account linking)
  - **Security requirement:** auto-linking MUST only proceed if the email from the OIDC provider
    is verified. For standard OIDC providers, check the `email_verified` claim in the ID token
    (or userinfo response). For GitHub, use the `verified` field from `/user/emails` endpoint.
    If `email_verified` is false or absent, do NOT auto-link — instead, create a new separate
    user account (or reject with an error if `auto_provision` is also false).
    This prevents an attacker from registering an unverified email at an IdP to hijack an
    existing account.
  - Config to allow/deny auto-linking (`auto_link_by_email: true|false`)

### 5A-04: Internal JWT Issuance
- [ ] OAuth login success → issue internal JWT (same format as Phase 2B JWT)
- [ ] This JWT can be used for XOAUTH2 SASL authentication in SMTP/IMAP

### 5A-05: XOAUTH2 SASL Mechanism
- [ ] Add XOAUTH2 to IMAP AUTHENTICATE
  - `AUTHENTICATE XOAUTH2 <base64>` → `user=...^Aauth=Bearer ...^A^A`
  - Validate JWT or original OAuth token
- [ ] Add XOAUTH2 to SMTP AUTH

### 5A-06: Configuration
```yaml
auth:
  providers:
    - type: oidc
      name: google
      enabled: true
      issuer_url: "https://accounts.google.com"
      client_id: "xxx.apps.googleusercontent.com"
      client_secret: "xxx"
      scopes: ["openid", "email", "profile"]
      auto_provision: true
      auto_link_by_email: true
      allowed_redirect_uris: ["https://mail.example.com/auth/oauth/google/callback"]

    - type: oidc
      name: github
      enabled: true
      # GitHub does not support OIDC discovery — manual endpoint configuration
      authorization_url: "https://github.com/login/oauth/authorize"
      token_url: "https://github.com/login/oauth/access_token"
      userinfo_url: "https://api.github.com/user"
      emails_url: "https://api.github.com/user/emails"  # GitHub-specific: fetch verified emails
      id_token_supported: false  # GitHub is OAuth2 only, no ID token
      client_id: "xxx"
      client_secret: "xxx"
      scopes: ["user:email"]  # GitHub OAuth2 scope for email access
      auto_provision: true
      auto_link_by_email: true
      allowed_redirect_uris: ["https://mail.example.com/auth/oauth/github/callback"]

    - type: oidc
      name: keycloak
      enabled: true
      # Keycloak connects as a standard OIDC provider — no dedicated adapter
      issuer_url: "https://keycloak.example.com/realms/mail"
      client_id: "mail-server"
      client_secret: "xxx"
      scopes: ["openid", "email", "profile"]
      auto_provision: true
      auto_link_by_email: true
      allowed_redirect_uris: ["https://mail.example.com/auth/oauth/keycloak/callback"]
```

> **Note:** Keycloak uses the same generic OIDCProvider — no dedicated adapter.
> Just set `issuer_url` to the Keycloak realm URL and OIDC Discovery handles auto-detection.
> Keycloak-specific features (role mapping, user sync, etc.) are not supported.

### Tests (Track 5A)
| ID | Type | Target | Assertion |
|----|------|--------|-----------|
| 5A-T01 | unit | Discovery | OIDC discovery parsing (mock JSON response) |
| 5A-T02 | unit | Discovery | Discovery URL error → clear error message |
| 5A-T03 | unit | Discovery | Discovery not supported → fallback to manual endpoint configuration |
| 5A-T04 | unit | PKCE | code_verifier → code_challenge (S256) generation verification |
| 5A-T05 | unit | state | state generation, storage, validation, expiration |
| 5A-T06 | unit | ID Token | Valid JWT → verification success (mock JWKS) |
| 5A-T07 | unit | ID Token | Expired JWT → verification failure |
| 5A-T08 | unit | ID Token | Wrong issuer → verification failure |
| 5A-T09 | unit | ID Token | Wrong audience → verification failure |
| 5A-T10 | unit | Provisioning | New user: User + AuthProviderLink + personal Mailbox created + `mailbox_user` role assigned |
| 5A-T11 | unit | Provisioning | Existing user: login only (no new records created) |
| 5A-T12 | unit | Provisioning | Email-matching auto-link: link added to existing user |
| 5A-T13 | unit | Provisioning | New user preferred_language defaults to 'en' |
| 5A-T14 | unit | XOAUTH2 | SASL XOAUTH2 base64 decode → token extraction |
| 5A-T15 | unit | Nonce | nonce generated, stored in Redis, verified in ID token `nonce` claim |
| 5A-T16 | unit | Nonce | ID token with missing nonce claim → verification failure |
| 5A-T17 | unit | Nonce | ID token with mismatched nonce → verification failure |
| 5A-T18 | unit | redirect_uri | Callback redirect_uri matches allowlist → accepted |
| 5A-T19 | unit | redirect_uri | Callback redirect_uri not in allowlist → rejected |
| 5A-T20 | unit | redirect_uri | redirect_uri sent to token endpoint matches authorization request → accepted |
| 5A-T21 | unit | email_verified | OIDC auto-link with email_verified=true → link added |
| 5A-T22 | unit | email_verified | OIDC auto-link with email_verified=false → link NOT added, new user created or rejected |
| 5A-T23 | unit | email_verified | OIDC auto-link with email_verified absent → treated as false, link NOT added |
| 5A-T24 | unit | GitHub | GitHub OAuth2 flow: no ID token → fetch userinfo from /user endpoint |
| 5A-T25 | unit | GitHub | GitHub /user/emails → select primary+verified email |
| 5A-T26 | unit | GitHub | GitHub /user/emails → no verified email → reject provisioning |
| 5A-T27 | unit | Algorithm | ID token signed with HS256 → rejected (algorithm confusion attack) |
| 5A-T28 | unit | Algorithm | ID token signed with `none` → rejected |
| 5A-T29 | integ | Full flow | Mock OIDC provider (Google format): authorize → callback → JWT issued |
| 5A-T30 | integ | Full flow | Mock OIDC provider (Keycloak format): authorize → callback → JWT issued |
| 5A-T31 | integ | Full flow | Mock GitHub OAuth2: authorize → callback → /user + /user/emails → JWT issued |
| 5A-T32 | integ | Multi-provider | Same user logs in via both Google + Keycloak OIDC → linked to same user |
| 5A-T33 | integ | IMAP | AUTHENTICATE XOAUTH2 → auth success |

---

## Track 5B: Alias, Domain & Mailbox Management

### 5B-01: Alias Service Logic
- [ ] `services/auth/src/auth_service/alias.py`
  - **Alias creation:**
    - Address format validation (RFC 5321 compliant)
    - Can only create aliases within managed domains
    - **Alias references a Mailbox** (not a User): `EmailAlias.mailbox_id → Mailbox`
    - Alias count limit check:
      - Per-mailbox `max_aliases` > 0 → per-mailbox limit
      - Per-mailbox `max_aliases` == 0 → use server default
      - Server default also 0 → unlimited
    - Duplicate check (must not conflict with any Mailbox address or another alias)
  - **Alias deletion:** deactivation (soft delete, is_active=false)
  - **Address resolution (resolve):**
    1. `mailboxes.address` exact match → mailbox_id
    2. `email_aliases.alias_address` exact match (is_active=true) → mailbox_id
    3. `catch_all` for domain → specific mailbox_id
    4. No match → None

### 5B-02: Catch-all Configuration
- [ ] Domain-level catch-all targeting a specific Mailbox
  - `PUT /domains/{id}/catch-all` → set `catch_all_mailbox_id`
  - `DELETE /domains/{id}/catch-all` → remove catch-all
  - All mail to `*@domain.com` that doesn't match an address/alias is delivered to the catch-all Mailbox

### 5B-03: Domain Management + DNS Verification
- [ ] `services/auth/src/auth_service/domain.py`
  - **Domain CRUD:**
    - `POST /domains` → register domain (is_active=false)
    - `DELETE /domains/{id}` → delete domain (handle associated mailboxes/aliases)
  - **DNS verification:**
    - `POST /domains/{id}/verify`
    - MX record check: verify `domain` MX points to `mail.domain` or the server host
    - SPF record check: verify `v=spf1` is present
    - DKIM record check: verify `selector._domainkey.domain` TXT record exists
    - DMARC record check: verify `_dmarc.domain` TXT record exists
    - Update per-item verified flags

### 5B-04: Mailbox CRUD API
- [ ] `services/api/src/admin_api/routes/mailboxes.py`
  - **Create shared mailbox:**
    - `POST /mailboxes` → create Mailbox (type='shared', owner_id=null)
    - Required fields: address, domain_id
    - Optional: quota_bytes (default 0 = unlimited)
    - Validate address uniqueness + domain is managed
  - **List mailboxes:**
    - `GET /mailboxes` → list all mailboxes (filterable by domain, type, is_active)
    - `GET /mailboxes?domain_id=...` → filter by domain
    - `GET /mailboxes?type=shared` → filter by type
    - Pagination support
  - **Get mailbox details:**
    - `GET /mailboxes/{id}` → mailbox details (quota, used_bytes, type, aliases, access grants)
  - **Update mailbox:**
    - `PATCH /mailboxes/{id}` → update quota_bytes, is_active
  - **Deactivate mailbox:**
    - `DELETE /mailboxes/{id}` → soft deactivate (is_active=false), do not delete data
  - **RBAC:** all endpoints require `mailbox:list` / `mailbox:create` / `mailbox:update` / `mailbox:delete` permissions

### 5B-05: Mailbox Delegation API
- [ ] `services/api/src/admin_api/routes/mailboxes.py` (delegation sub-routes)
  - **Grant access:**
    - `POST /mailboxes/{id}/delegates` → grant another user access to this mailbox
    - Body: `{ "user_id": "...", "actions": ["mail:read", "mail:send", "mail:manage"] }`
    - Creates/updates UserRole with scope targeting this mailbox
  - **List delegates:**
    - `GET /mailboxes/{id}/delegates` → list users with access to this mailbox + their actions
  - **Revoke access:**
    - `DELETE /mailboxes/{id}/delegates/{user_id}` → revoke user's access to this mailbox
  - **RBAC:** requires `mail:delegate` on `mailbox:<address>` or admin-level `mailbox:update`

### 5B-06: Alias Admin API Routes
- [ ] `services/api/src/admin_api/routes/aliases.py`
  - `POST /mailboxes/{mailbox_id}/aliases` — create alias pointing to a Mailbox
  - `GET /mailboxes/{mailbox_id}/aliases` — list aliases for a Mailbox (pagination)
  - `DELETE /mailboxes/{mailbox_id}/aliases/{alias_id}` — deactivate alias
  - `GET /aliases/resolve?address=xxx` — resolve address → Mailbox
- [ ] `services/api/src/admin_api/routes/domains.py` extension
  - `POST /domains` — register domain
  - `GET /domains` — list domains
  - `GET /domains/{id}` — details (including DNS verification status)
  - `POST /domains/{id}/verify` — run DNS verification
  - `PUT /domains/{id}/catch-all` — set catch-all (body: `{ "mailbox_id": "..." }`)
  - `DELETE /domains/{id}/catch-all` — remove catch-all

### 5B-07: Configuration
```yaml
aliases:
  max_per_mailbox: 0          # 0 = unlimited
  allowed_domains: ["*"]      # * = all managed domains
  allow_catch_all: true
  reserved_addresses:          # System-reserved addresses (cannot be created as aliases)
    - postmaster
    - abuse
    - admin
    - root
    - webmaster
```

### Tests (Track 5B)
| ID | Type | Target | Assertion |
|----|------|--------|-----------|
| 5B-T01 | unit | `alias.py` | Alias creation: valid address → success |
| 5B-T02 | unit | `alias.py` | Unmanaged domain → rejected |
| 5B-T03 | unit | `alias.py` | Duplicate address (another mailbox address) → rejected |
| 5B-T04 | unit | `alias.py` | Duplicate address (another alias) → rejected |
| 5B-T05 | unit | `alias.py` | Count limit exceeded → rejected |
| 5B-T06 | unit | `alias.py` | Count limit 0 (unlimited) → allowed |
| 5B-T07 | unit | `alias.py` | Reserved address → rejected |
| 5B-T08 | unit | `alias.py` | Resolve: mailbox address → mailbox_id |
| 5B-T09 | unit | `alias.py` | Resolve: alias → mailbox_id |
| 5B-T10 | unit | `alias.py` | Resolve: catch-all → catch_all mailbox_id |
| 5B-T11 | unit | `alias.py` | Resolve: unknown address → None |
| 5B-T12 | unit | `domain.py` | DNS verification: MX valid → mx_verified=true |
| 5B-T13 | unit | `domain.py` | DNS verification: SPF absent → spf_verified=false |
| 5B-T14 | unit | `mailbox.py` | Create shared mailbox: valid input → Mailbox created (type=shared, owner_id=null) |
| 5B-T15 | unit | `mailbox.py` | Create mailbox: duplicate address → rejected |
| 5B-T16 | unit | `mailbox.py` | Update mailbox quota → quota_bytes updated |
| 5B-T17 | unit | `mailbox.py` | Deactivate mailbox → is_active=false |
| 5B-T18 | unit | `mailbox.py` | Grant delegation: user + actions → UserRole created with mailbox scope |
| 5B-T19 | unit | `mailbox.py` | Revoke delegation → UserRole removed |
| 5B-T20 | unit | `mailbox.py` | List delegates → returns all users with access + actions |
| 5B-T21 | integ | API | Alias creation → DB entry → SMTP recipient resolution succeeds |
| 5B-T22 | integ | API | Mail received for alias → delivered to target Mailbox |
| 5B-T23 | integ | API | Catch-all set → mail to unknown address → delivered to catch-all Mailbox |
| 5B-T24 | integ | API | Domain DNS verification (mock DNS response) |
| 5B-T25 | integ | API | Create shared mailbox → grant delegate → delegate can IMAP SELECT |
| 5B-T26 | integ | API | Revoke delegation → delegate can no longer SELECT |

---

## Track 5C: RBAC Engine (AWS IAM-like Permission Management)

> Detailed historical design: `.plan/complete/rbac-system.md`

### 5C-01: PolicyEngine Implementation
- [ ] `services/auth/src/auth_service/rbac/engine.py`
  - `PolicyEngine.is_allowed(user, action, resource) → bool`
    - Collect all UserRole → Role → Policy → Statement for the user
    - Evaluation order: Explicit Deny > Explicit Allow > Implicit Deny
  - `PolicyEngine.evaluate_detailed(user, action, resource) → PolicyDecision`
    - Detailed result for debugging/auditing (which Policy/Statement influenced the decision)
  - Must handle `mail:*` actions and `mailbox:*` resources alongside admin actions
  - Caching: cache user→role, role→policy mappings in Redis (5-minute TTL)
  - Cache invalidation: on RBAC change events from Kafka `config.changes`

### 5C-02: Wildcard Pattern Matcher
- [ ] `services/auth/src/auth_service/rbac/matcher.py`
  - `matches_action(pattern, action) → bool`
    - `"*"` → matches everything, `"user:*"` → all user actions, `"mail:*"` → all mail actions
  - `matches_resource(pattern, resource) → bool`
    - `"*"` → matches everything, `"mailbox:*"` → all mailboxes
    - `"mailbox:*@example.com"` → all mailboxes in example.com domain
    - `"apikey:*"` → all API keys
  - `scope_matches(scope, action, resource, context) → bool`
    - scope.domains check: is the target domain within scope?
    - **scope.mailboxes check:** is the target mailbox within scope?
    - Both arrays must be evaluated (not just domains)

### 5C-03: Policy Document Validator
- [ ] `services/auth/src/auth_service/rbac/validator.py`
  - Policy JSON parsing + structural validation (Pydantic PolicyDocument model)
  - Validity: version field check, effect must be allow|deny, actions/resources must not be empty
  - Unknown action → warning log (not rejected — extensibility)

### 5C-04: RBAC Admin API Endpoints
- [ ] `services/api/src/admin_api/routes/rbac.py`
  - **Role management:**
    - `GET /roles` — list roles (distinguish is_system)
    - `GET /roles/{id}` — role details (attached policy list)
    - `POST /roles` — create custom role
    - `PATCH /roles/{id}` — modify role (403 if is_system=true)
    - `DELETE /roles/{id}` — delete custom role
    - `POST /roles/{id}/policies/{policy_id}` — attach policy
    - `DELETE /roles/{id}/policies/{policy_id}` — detach policy
  - **Policy management:**
    - `GET /policies` — list policies
    - `GET /policies/{id}` — policy details (document JSON included)
    - `POST /policies` — create custom policy (validate document JSON)
    - `PUT /policies/{id}` — replace policy document (403 if is_system=true)
    - `DELETE /policies/{id}` — delete custom policy
  - **User role assignment:**
    - `GET /users/{id}/roles` — list user's roles (scope included)
    - `POST /users/{id}/roles` — assign role to user (scope specifiable)
    - `DELETE /users/{id}/roles/{role_id}` — unassign role from user
  - **Simulation:**
    - `POST /rbac/simulate` — preview evaluation result for a specific user+action+resource

### 5C-05: Existing API Permission Check Migration
- [ ] Admin API middleware change
  - Old: `require_admin()` (check JWT role=admin)
  - New: `require_permission(action, resource)` (calls PolicyEngine)
  - **Works for both HTTP (Admin API) and protocol-level (SMTP/IMAP) auth**
  - Specify required action per endpoint:
    - `GET /users` → `require_permission("users:list", "user:*")`
    - `PUT /config/{ns}/{key}` → `require_permission("config:update", f"config:{ns}:{key}")`
    - `POST /queue/messages/{id}/retry` → `require_permission("queue:retry", "queue:*")`
    - `POST /mailboxes` → `require_permission("mailbox:create", "mailbox:*")`
    - `DELETE /mailboxes/{id}` → `require_permission("mailbox:delete", f"mailbox:{address}")`
  - **Protocol-level permission middleware:**
    - Shared helper: `check_mail_permission(user, action, resource) → bool`
    - Used by both IMAP (session.py) and SMTP Outbound (session.py) to enforce RBAC
    - The auth service exposes `/internal/check-permission` endpoint for protocol services

### 5C-06: Self-Management Endpoints
- [ ] Self-management API that operates outside RBAC (auth-only)
  - `GET /auth/me` — view own profile (auth only)
  - `PATCH /auth/me` — update display_name, preferred_language (auth only)
  - `POST /auth/me/change-password` — change password (auth + current password)
  - `GET /auth/me/aliases` — list own aliases (auth only)
  - `POST /auth/me/aliases` — create own alias (auth + count limit)
  - `DELETE /auth/me/aliases/{id}` — delete own alias (auth + ownership check)
  - These endpoints use `require_authenticated()` middleware only

### 5C-07: OIDC Login Default Role Assignment
- [ ] On OIDC auto-provision:
  - New user created → `mailbox_user` role auto-assigned (scoped to own mailbox)
  - Config `auth.oidc_default_role` for additional auto-assigned role (optional)
  - Example: `auth.oidc_default_role: null` (default — no additional role, admin manually assigns)

### Tests (Track 5C)
| ID | Type | Target | Assertion |
|----|------|--------|-----------|
| 5C-T01 | unit | `matcher.py` | Wildcard: `*` → matches everything |
| 5C-T02 | unit | `matcher.py` | `users:*` → matches `users:create`, not `domains:read` |
| 5C-T03 | unit | `matcher.py` | `config:server:*` → matches `config:server:mode` |
| 5C-T04 | unit | `matcher.py` | Exact match: `users:read` → matches `users:read`, not `users:create` |
| 5C-T05 | unit | `matcher.py` | `mail:*` → matches `mail:read`, `mail:send`, `mail:manage`, `mail:delegate` |
| 5C-T06 | unit | `matcher.py` | `mailbox:*@example.com` → matches `mailbox:info@example.com`, not `mailbox:info@other.com` |
| 5C-T07 | unit | `engine.py` | Single allow → permitted |
| 5C-T08 | unit | `engine.py` | Single deny → denied |
| 5C-T09 | unit | `engine.py` | Allow + deny coexist → deny wins (Explicit Deny) |
| 5C-T10 | unit | `engine.py` | No match → implicit deny |
| 5C-T11 | unit | `engine.py` | Multiple roles: role A deny + role B allow → deny wins |
| 5C-T12 | unit | `engine.py` | Inactive policy/role → ignored |
| 5C-T13 | unit | scope | scope=null → always passes |
| 5C-T14 | unit | scope | scope.domains=["a.com"] + target "a.com" → passes |
| 5C-T15 | unit | scope | scope.domains=["a.com"] + target "b.com" → denied |
| 5C-T16 | unit | scope | scope.mailboxes=["info@a.com"] + target "mailbox:info@a.com" → passes |
| 5C-T17 | unit | scope | scope.mailboxes=["info@a.com"] + target "mailbox:support@a.com" → denied |
| 5C-T18 | unit | `validator.py` | Valid Policy JSON → success |
| 5C-T19 | unit | `validator.py` | Invalid effect → error |
| 5C-T20 | unit | `validator.py` | Empty actions array → error |
| 5C-T21 | integ | API | super_admin: all endpoints accessible |
| 5C-T22 | integ | API | auditor: GET success, PUT/POST/DELETE → 403 |
| 5C-T23 | integ | API | operator: config changes allowed, user creation not allowed |
| 5C-T24 | integ | API | domain_admin(scope=a.com): manage a.com users OK, b.com → 403 |
| 5C-T25 | integ | API | User with no role: Admin API → 403 |
| 5C-T26 | integ | API | User with no role: /auth/me → 200 (self-manage) |
| 5C-T27 | integ | API | Custom role created → assigned to user → permissions work |
| 5C-T28 | integ | API | Attempt to delete system role → 403 |
| 5C-T29 | integ | API | /rbac/simulate → accurate evaluation result |
| 5C-T30 | integ | Cache | Policy change → Redis cache invalidated → next request reflects change |
| 5C-T31 | integ | Seed | Built-in Roles 5 (super_admin, domain_admin, operator, auditor, mailbox_user) + Policies exist |
| 5C-T32 | integ | Bootstrap | Admin created → super_admin auto-assigned |
| 5C-T33 | integ | SMTP RBAC | User with `mail:send` on `mailbox:info@a.com` → SMTP MAIL FROM info@a.com → allowed |
| 5C-T34 | integ | SMTP RBAC | User without `mail:send` on `mailbox:info@a.com` → SMTP MAIL FROM → rejected |
| 5C-T35 | integ | IMAP RBAC | User with `mail:read` on shared mailbox → IMAP SELECT → allowed |
| 5C-T36 | integ | IMAP RBAC | User without `mail:read` on shared mailbox → IMAP SELECT → `NO [NOPERM]` |
| 5C-T37 | integ | Protocol middleware | `/internal/check-permission` returns correct result for mail actions |

---

## Track 5D: API Key Management

> API keys are app-specific passwords for SMTP/IMAP access (e.g. Thunderbird, mobile apps).
> Format: `ms_<random 32 chars>`. Hashed with Argon2id. Scoped to allowed protocols.

### 5D-01: API Key Generation
- [ ] `services/auth/src/auth_service/apikey.py`
  - **Key format:** `ms_` prefix + 32 cryptographically random alphanumeric characters
    - Total length: 35 characters (3 prefix + 32 random)
    - Example: `ms_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6`
  - **Storage:**
    - `key_prefix`: first 8 characters (e.g. `ms_a1b2c`) for display/identification
    - `hashed_key`: Argon2id hash of the full key
    - The plaintext key is returned **only once** at creation time; never stored or retrievable
  - **Generation flow:**
    1. Generate 32 random bytes → base62 encode → prepend `ms_`
    2. Hash full key with Argon2id (same parameters as passwords)
    3. Store ApiKey record in DB
    4. Return plaintext key to user (one-time only)

### 5D-02: API Key CRUD API
- [ ] `services/auth/src/auth_service/routes/apikeys.py` (self-management)
  - **Create key:**
    - `POST /auth/me/apikeys`
    - Body: `{ "name": "Thunderbird laptop", "allowed_protocols": ["smtp", "imap"], "expires_at": "2027-01-01T00:00:00Z" }`
    - Returns: `{ "id": "...", "key": "ms_...", "key_prefix": "ms_a1b2c", "name": "...", "allowed_protocols": [...], "expires_at": "...", "created_at": "..." }`
    - The `key` field is returned **only in the creation response**
  - **List keys:**
    - `GET /auth/me/apikeys`
    - Returns list of keys with: id, key_prefix, name, allowed_protocols, expires_at, last_used_at, is_active, created_at
    - **Never returns the full key or hash**
  - **Revoke key:**
    - `DELETE /auth/me/apikeys/{id}`
    - Sets is_active=false (soft revoke)
    - Only own keys (ownership check)
  - **Admin key management:**
    - `GET /users/{user_id}/apikeys` — admin can list any user's keys (requires `apikey:admin`)
    - `DELETE /users/{user_id}/apikeys/{id}` — admin can revoke any user's key (requires `apikey:admin`)

### 5D-03: API Key Authentication in Auth Service
- [ ] `services/auth/src/auth_service/providers/apikey.py`
  - **Detection:** if the password field starts with `ms_` → enter API key auth path
  - **Verification flow:**
    1. Extract key prefix (first 8 chars) → query `api_keys` table for candidates (is_active=true)
    2. For each candidate: verify Argon2id hash against the provided key
    3. If match found:
       a. Check `is_active` = true
       b. Check `expires_at` is null or in the future
       c. Check `allowed_protocols` includes the requesting protocol
    4. If all checks pass → return user_id + key metadata
    5. If any check fails → return appropriate error
  - **Internal endpoint:** `POST /internal/verify-credentials` (unified — same endpoint as password auth)
    - Body: `{ "username": "user@example.com", "credential": "ms_...", "protocol": "smtp" | "imap" }`
    - The auth service auto-detects `ms_` prefix and routes to API key verification
    - Success response: `{ "authenticated": true, "user_id": "...", "credential_type": "apikey", "allowed_protocols": [...] }`
    - Failure response: `{ "authenticated": false, "reason": "invalid_key" | "expired_key" | "protocol_not_allowed" | "key_revoked" }`
    - **Note:** No separate `/internal/verify-apikey` endpoint. The unified endpoint handles
      all credential types (password, API key, XOAUTH2) via auto-detection. See `auth-system.md`
      for the full contract.

### 5D-04: API Key Integration with SMTP/IMAP Auth Handlers
- [ ] **IMAP LOGIN/AUTHENTICATE:** (in Track 4A `auth.py`)
  - If password starts with `ms_` → call `/internal/verify-credentials` with protocol="imap"
  - On success → load user's RBAC policies, proceed as normal authenticated session
  - On failure → `A001 NO [AUTHENTICATIONFAILED] Invalid credentials`
- [ ] **SMTP AUTH:** (in Track 4B `session.py`)
  - If decoded password starts with `ms_` → call `/internal/verify-credentials` with protocol="smtp"
  - On success → `235 Authentication successful`, proceed with RBAC-based MAIL FROM
  - On failure → `535 Authentication failed`
- [ ] Both services: no code change in session logic beyond the initial auth dispatch — the rest of the flow (RBAC checks, etc.) is identical regardless of auth method

### 5D-05: API Key Expiration + Last-Used Tracking
- [ ] **Expiration:**
  - `expires_at` is checked on every auth attempt
  - If expired → reject with clear error (`expired_key`)
  - Scheduled cleanup: background task marks long-expired keys as inactive (optional, config `apikey.cleanup_after_days`)
- [ ] **Last-used tracking:**
  - On successful auth via API key → update `last_used_at` timestamp
  - Use async/fire-and-forget update to avoid adding latency to the auth path
  - `last_used_at` is visible in the key list API for user awareness

### Tests (Track 5D)
| ID | Type | Target | Assertion |
|----|------|--------|-----------|
| 5D-T01 | unit | `apikey.py` | Key generation: format is `ms_` + 32 chars, total 35 chars |
| 5D-T02 | unit | `apikey.py` | Key prefix: first 8 characters extracted correctly |
| 5D-T03 | unit | `apikey.py` | Argon2id hash: generated key verifies against stored hash |
| 5D-T04 | unit | `apikey.py` | Key uniqueness: two generated keys are different |
| 5D-T05 | unit | CRUD API | Create key → returns plaintext key + metadata |
| 5D-T06 | unit | CRUD API | List keys → returns metadata without full key or hash |
| 5D-T07 | unit | CRUD API | Revoke key → is_active=false |
| 5D-T08 | unit | CRUD API | Revoke another user's key → 403 (non-admin) |
| 5D-T09 | unit | Auth | Valid key + correct protocol → auth success |
| 5D-T10 | unit | Auth | Valid key + wrong protocol → `protocol_not_allowed` |
| 5D-T11 | unit | Auth | Expired key → `expired_key` |
| 5D-T12 | unit | Auth | Revoked key (is_active=false) → `key_revoked` |
| 5D-T13 | unit | Auth | Invalid key (no match) → `invalid_key` |
| 5D-T14 | unit | Auth | Non-`ms_` prefix password → routed to normal password auth |
| 5D-T15 | unit | Tracking | Successful auth → last_used_at updated |
| 5D-T16 | integ | IMAP | LOGIN with API key (protocol=imap) → SELECT INBOX → FETCH |
| 5D-T17 | integ | IMAP | LOGIN with API key (protocol=smtp only) → `NO` |
| 5D-T18 | integ | SMTP | AUTH with API key (protocol=smtp) → `235` → MAIL FROM → DATA |
| 5D-T19 | integ | SMTP | AUTH with API key (protocol=imap only) → `535` |
| 5D-T20 | integ | Lifecycle | Create key → auth with key → revoke key → auth fails |
| 5D-T21 | integ | Lifecycle | Create key with expiry → auth succeeds → time passes → auth fails |
| 5D-T22 | integ | Admin | Admin lists another user's keys → 200 |
| 5D-T23 | integ | Admin | Admin revokes another user's key → key deactivated |
| 5D-T24 | integ | Admin | Non-admin tries to list another user's keys → 403 |

---

## Acceptance Criteria

- [ ] OIDC login (Google): authorize URL redirect → callback → JWT issued
- [ ] OIDC login (Keycloak): same OIDCProvider → authorize → callback → JWT issued
- [ ] Multiple OIDC providers registered simultaneously → each logs in independently
- [ ] OIDC auto-provisioning creates User + personal Mailbox + `mailbox_user` role
- [ ] IMAP AUTHENTICATE XOAUTH2 → auth success → SELECT INBOX
- [ ] Alias creation → mail sent to alias address → delivered to target Mailbox INBOX
- [ ] Catch-all set → mail to unknown address → delivered to catch-all Mailbox
- [ ] Domain DNS verification → verification status updated
- [ ] Alias count limit works correctly
- [ ] Shared mailbox created → delegate granted → delegate can LIST and SELECT via IMAP
- [ ] Shared mailbox delegate revoked → delegate can no longer SELECT
- [ ] Shared mailbox delegate can SMTP MAIL FROM shared address (if granted `mail:send`)
- [ ] API key created → returned plaintext only once → listed without key/hash
- [ ] IMAP LOGIN with API key → auth success → SELECT INBOX → FETCH
- [ ] SMTP AUTH with API key → `235` → MAIL FROM → DATA
- [ ] API key with wrong protocol → rejected
- [ ] Expired API key → rejected
- [ ] Revoked API key → rejected
- [ ] API key last_used_at updated after successful auth
- [ ] RBAC: super_admin user → all Admin API endpoints accessible
- [ ] RBAC: auditor user → GET only, PUT/POST/DELETE → 403
- [ ] RBAC: domain_admin(scope=example.com) → manage example.com users only
- [ ] RBAC: mailbox_user → own mailbox access + API key self-management
- [ ] RBAC: user with no role → Admin API 403, /auth/me 200
- [ ] RBAC: custom role/policy created → assigned to user → permissions work
- [ ] RBAC: /rbac/simulate → accurate evaluation result
- [ ] RBAC: mail:send / mail:read on shared mailbox → SMTP/IMAP access enforced
- [ ] `pytest -m unit tests/unit/test_auth/` passes (RBAC + API key tests included)
- [ ] `pytest -m integration tests/integration/test_auth_providers.py` passes
- [ ] `pytest -m integration tests/integration/test_rbac.py` passes
- [ ] `pytest -m integration tests/integration/test_apikeys.py` passes
