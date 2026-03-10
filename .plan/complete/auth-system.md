# Authentication System Architecture

## Design Principles

1. **Provider-agnostic** — Identical user model regardless of authentication method
2. **Primary email immutable** — Set at creation, cannot be changed afterward
3. **Aliases unlimited by default** — No limit by default, configurable via settings
4. **Multi-provider per user** — A single user can use local + multiple OIDC providers simultaneously
5. **Three credential types** — Local password, OIDC (OAuth2), and API keys
6. **Mailbox as first-class entity** — Every user has a personal mailbox; aliases and delivery resolve to mailboxes

---

## Data Model

```
┌──────────────────────────────────────────┐
│ User                                      │
│ ─────                                     │
│ id: UUID (PK)                             │
│ username: str (unique)                    │
│ primary_email: str (unique)               │ ← Immutable after creation
│ display_name: str?                        │
│ password_hash: str?                       │ ← Used only for local auth
│ status: active | suspended | deleted      │
│ preferred_language: str (default "en")    │ ← "ko" | "en"
│ created_at, updated_at                    │
│                                           │
│ ❌ No role field (replaced by RBAC)       │
├───────────────────────────────────────────┤
│ 1:N → Mailbox                             │
│ 1:N → AuthProviderLink                    │
│ 1:N → UserRole (RBAC role assignments)    │
│ 1:N → ApiKey                              │
└───────────────────────────────────────────┘

> **Authorization:** AWS IAM-like RBAC system.
> User → UserRole(M:N) → Role → RolePolicy(M:N) → Policy(JSON statements).
> See `.plan/complete/rbac-system.md` for the historical RBAC design snapshot.
> Built-in roles: super_admin, domain_admin, operator, auditor, mailbox_user.
> RBAC covers ALL access including SMTP/IMAP mail operations at the mailbox level.

┌──────────────────────────────────────────┐
│ Mailbox                                   │
│ ───────                                   │
│ id: UUID (PK)                             │
│ address: str (unique)                     │ ← e.g. "info@example.com"
│ domain_id: UUID (FK → Domain)             │
│ owner_id: UUID? (FK → User, nullable)     │ ← null for shared mailboxes
│ type: personal | shared | system          │
│ quota_bytes: int (0 = unlimited)          │
│ used_bytes: int (default 0)              │
│ max_aliases: int (0 = server default)     │ ← Per-mailbox alias limit
│ is_active: bool (default true)            │
│ created_at, updated_at                    │
├───────────────────────────────────────────┤
│ 1:N → EmailAlias                          │
└───────────────────────────────────────────┘

> **Mailbox types:**
> - `personal` — Auto-created when a user is created. address = primary_email. owner_id = user.
> - `shared` — Created by admins. No owner. Access granted via RBAC policies/roles.
> - `system` — For system addresses (postmaster, mailer-daemon). No owner.

> **User → Mailbox relationship:**
> - User creation automatically creates a personal Mailbox (address = primary_email).
> - A user may own multiple personal mailboxes if created by an admin.
> - Access to any mailbox (including shared) is governed by RBAC.

┌──────────────────────────────────────────┐
│ EmailAlias                                │
│ ──────────                                │
│ id: UUID (PK)                             │
│ mailbox_id: UUID (FK → Mailbox)           │ ← Points to Mailbox, NOT User
│ alias_address: str (unique)               │
│ is_active: bool                           │
│ created_at                                │
└──────────────────────────────────────────┘

> **Changed:** EmailAlias now references `mailbox_id` instead of `user_id`.
> Alias resolution: alias → mailbox → deliver to that mailbox.
> This allows aliases to point to shared mailboxes (which have no single owner).

┌──────────────────────────────────────────┐
│ AuthProviderLink                          │
│ ────────────────                          │
│ id: UUID (PK)                             │
│ user_id: UUID (FK → User)                 │
│ provider_type: local | oidc               │
│ provider_name: str                        │ ← "local", "google", "keycloak", etc.
│ provider_user_id: str?                    │ ← External provider's sub/uid
│ metadata_json: str?                       │ ← Provider-specific extra data
│ UQ: (provider_type, provider_name,        │
│      provider_user_id)                    │
│ created_at                                │
└──────────────────────────────────────────┘

┌──────────────────────────────────────────┐
│ ApiKey                                    │
│ ──────                                    │
│ id: UUID (PK)                             │
│ user_id: UUID (FK → User)                 │
│ name: str                                 │ ← Human label, e.g. "Thunderbird laptop"
│ key_prefix: str(8)                        │ ← First 8 chars for display/identification
│ hashed_key: str                           │ ← Argon2id hash of the full key
│ allowed_protocols: list[str]              │ ← ["smtp", "imap"], default both
│ expires_at: datetime? (null = never)      │
│ last_used_at: datetime?                   │
│ is_active: bool (default true)            │
│ created_at: datetime                      │
└──────────────────────────────────────────┘

> **API Key format:** `ms_<random 32 alphanumeric chars>` (total 35 characters).
> The raw key is returned exactly once at creation and never stored.
> Only the Argon2id hash is persisted.

┌──────────────────────────────────────────┐
│ Domain                                    │
│ ──────                                    │
│ id: UUID (PK)                             │
│ name: str (unique)                        │
│ is_active: bool                           │
│ catch_all_mailbox_id: UUID? (FK→Mailbox)  │ ← Changed: points to Mailbox, not User
│ mx_verified: bool                         │
│ spf_verified: bool                        │
│ dkim_verified: bool                       │
│ dmarc_verified: bool                      │
│ created_at, updated_at                    │
└──────────────────────────────────────────┘

> **Changed:** `catch_all_user_id` → `catch_all_mailbox_id`.
> Catch-all now delivers to a specific mailbox rather than a user.
```

### Entity Relationship Summary

```
User  ──1:N──→  Mailbox (owner_id)
User  ──1:N──→  AuthProviderLink
User  ──1:N──→  UserRole (RBAC)
User  ──1:N──→  ApiKey

Mailbox ──1:N──→  EmailAlias (mailbox_id)
Mailbox ──N:1──→  Domain (domain_id)

Domain ──1:1?──→  Mailbox (catch_all_mailbox_id)
```

---

## Authentication Providers

There are exactly **three credential types**, served by **two provider implementations**:

### Provider Types

| # | Provider | Credential | Storage | Use Case |
|---|----------|-----------|---------|----------|
| 1 | `LocalProvider` | Password | Argon2id hash in DB | Web login, SMTP/IMAP AUTH |
| 2 | `OIDCProvider` | OAuth2 token | External IdP | Web login (Dashboard), IMAP XOAUTH2 |
| 3 | (Built-in) | API Key | Argon2id hash in DB | SMTP AUTH, IMAP LOGIN |

> API key authentication is NOT a separate provider — it is a built-in mechanism detected by the `ms_` prefix.
> After detection, the auth service verifies the key's Argon2id hash directly.

### UserProvider Protocol

```python
class UserProvider(Protocol):
    """Interface implemented by all authentication providers."""

    name: str  # "local", "google", "github", "keycloak", etc.

    async def authenticate(
        self, credentials: dict[str, Any]
    ) -> User | None:
        """Attempt authentication. Returns User on success, None on failure."""
        ...

    async def create_user(self, data: UserCreate) -> User:
        """Create a user (provider-specific logic)."""
        ...

    async def get_user_by_id(self, user_id: uuid.UUID) -> User | None: ...
    async def get_user_by_email(self, email: str) -> User | None: ...
    async def link_user(self, user: User, provider_data: dict) -> AuthProviderLink: ...
    async def unlink_user(self, user: User) -> None: ...
```

Implementations:
- `LocalProvider` — `authenticate()` verifies Argon2id hash against stored `password_hash`
- `OIDCProvider` — `authenticate()` performs OIDC Authorization Code Flow + ID Token verification. The same code applies to all OIDC-compatible IdPs.

---

## Authentication Flows by Provider

### Local Provider
```
Client → username + password
  → Look up User in DB (by username or email)
  → Verify password_hash with Argon2id
  → Success: Issue JWT / Failure: 401
```

### OIDC Provider (Universal)
```
1. Client → GET /auth/oauth/{provider}/authorize
2. Server → Generate state, nonce, PKCE code_verifier
   → Store state + nonce + code_verifier + redirect_uri in Redis (5-min TTL)
   → Validate redirect_uri against provider's allowed_redirect_uris allowlist
   → Redirect to IdP authorization URL (state, nonce, PKCE, redirect_uri)
3. User authenticates/consents at IdP
4. IdP → GET /auth/oauth/{provider}/callback?code=...&state=...
5. Server → Validate state (one-time use, delete from Redis after validation)
   → Exchange code for tokens (include redirect_uri + code_verifier)
   → Validate ID Token (skip for GitHub / id_token_supported=false):
     - Verify signature (JWKS), algorithm (RS256/ES256 family only — reject none/HS*)
     - Verify issuer, audience, expiry
     - Verify nonce claim matches stored nonce (REQUIRED, not optional)
   → For GitHub: fetch /user for profile, /user/emails for verified email
6. Check email_verified:
   - OIDC: from ID token or userinfo `email_verified` claim
   - GitHub: from /user/emails `verified` field
   - If email_verified is false or absent → do NOT auto-link to existing account
7. Look up existing user by email:
   - AuthProviderLink match → Login existing user
   - Email match (auto_link=true AND email_verified=true) → Add link to existing user
   - No match → Create new user (auto_provision=true)
8. Issue internal JWT
```

> **Note:** Keycloak, Google, GitHub, etc. all use the same OIDCProvider.
> Provider-specific differences are handled solely through config (`issuer_url`, endpoints).
> No Keycloak-specific adapter, role mapping, or user sync is supported.

### API Key Authentication
```
Client → email + api_key (starting with "ms_")
  → Look up User by email
  → Find active ApiKey records for the user
  → Verify hashed_key with Argon2id (try each key until match)
  → Check is_active, not expired, allowed_protocols
  → Success: Return authenticated user / Failure: 401
```

> **Detection:** If the credential starts with `ms_`, the auth service routes to the API key path.
> Otherwise, it routes to the local password path (or XOAUTH2 for IMAP).

---

## User Creation Side Effects

When a new user is created (by any method: admin, local registration, OIDC auto-provision):

1. `User` record created
2. `Mailbox` auto-created: `address = user.primary_email`, `type = personal`, `owner_id = user.id`
3. `UserRole` auto-assigned: `role = mailbox_user` (grants own-mailbox access + API key self-management)
4. `AuthProviderLink` created (for the provider that initiated creation)

```python
async def create_user_with_side_effects(data: UserCreate) -> User:
    """Create a user with all required side effects."""
    async with db.transaction():
        # 1. Create user
        user = await create_user(data)

        # 2. Auto-create personal mailbox
        domain = await get_or_create_domain(user.primary_email.split("@")[1])
        mailbox = await create_mailbox(
            address=user.primary_email,
            domain_id=domain.id,
            owner_id=user.id,
            type="personal",
        )

        # 3. Auto-assign mailbox_user role
        mailbox_user_role = await get_role_by_name("mailbox_user")
        await assign_role(user_id=user.id, role_id=mailbox_user_role.id, scope=None)

        return user
```

---

## SMTP/IMAP Authentication Integration

### Overview

SMTP and IMAP authentication follows a two-phase process:
1. **Authentication** — Verify the user's identity (password, API key, or OIDC token)
2. **Authorization** — Check RBAC permissions for the specific operation (see `rbac-system.md`)

### SMTP AUTH
```
EHLO → STARTTLS → EHLO →
AUTH PLAIN <base64([authzid]\0authcid\0passwd)>
  → Parse SASL PLAIN per RFC 4616: split on \0 → [authzid, authcid, passwd]
     - authzid (authorization identity): usually empty; if present and differs
       from authcid, requires explicit authorization check
     - authcid (authentication identity): the username/email to authenticate
     - passwd: the password or API key
  → Auth service: /internal/verify-credentials (using authcid + passwd)
  → Detect credential type:
     - Starts with "ms_" → API key verification
       - Verify hashed_key, check is_active, not expired
       - Check allowed_protocols includes "smtp"
       - Update last_used_at
     - Otherwise → password verification
       - LocalProvider.verify(user, password)
  → Authentication OK → Load user roles + policies
  → RBAC check at MAIL FROM: evaluate(user, "mail:send", "mailbox:<sender_address>")
  → 235 OK / 535 Failed / 550 Not authorized
```

### IMAP LOGIN
```
A001 LOGIN username password_or_apikey
  → Auth service: /internal/verify-credentials
  → Detect credential type:
     - Starts with "ms_" → API key verification
       - Verify hashed_key, check is_active, not expired
       - Check allowed_protocols includes "imap"
       - Update last_used_at
     - Otherwise → password verification
       - LocalProvider.verify(user, password)
  → Authentication OK → Load user roles + accessible mailboxes
  → A001 OK / A001 NO
```

### IMAP XOAUTH2 (OAuth Token)
```
A001 AUTHENTICATE XOAUTH2
+ <base64(user=email\x01auth=Bearer token\x01\x01)>
  → Auth service: Verify JWT/OAuth token signature and claims
  → Authentication OK → Load user roles + accessible mailboxes
  → A001 OK / A001 NO
```

### Internal Auth Service Endpoint

```
POST /internal/verify-credentials
{
  "username": "user@example.com",
  "credential": "password_or_apikey_or_token",
  "protocol": "smtp" | "imap",
  "credential_type": "auto"  // auto-detected, or explicit "password" | "apikey" | "xoauth2"
}

Response (success):
{
  "authenticated": true,
  "user_id": "uuid",
  "email": "user@example.com",
  "roles": ["mailbox_user"],
  "accessible_mailboxes": ["user@example.com"],
  "credential_type": "apikey"
}

Response (failure):
{
  "authenticated": false,
  "reason": "invalid_credential" | "expired_apikey" | "protocol_not_allowed" | "user_suspended"
}
```

> **Post-authentication:** The SMTP/IMAP service receives the user's roles and accessible mailboxes.
> For each subsequent protocol command that requires authorization, the service evaluates RBAC locally
> (using cached policies) or calls the auth service.

### SMTP Full Flow (Authentication + Authorization)

```
1. Client connects to port 25/587
2. EHLO → STARTTLS → EHLO
3. AUTH PLAIN → verify-credentials → 235 OK
4. MAIL FROM:<sender@example.com>
   → evaluate(user, "mail:send", "mailbox:sender@example.com")
   → RBAC passes → 250 OK
   → RBAC denies → 550 5.7.1 Not authorized to send from this address
5. RCPT TO:<recipient@example.com>
   → Recipient resolution (no RBAC — see below)
   → 250 OK / 550 No such user
6. DATA → message → 250 OK
```

### IMAP Full Flow (Authentication + Authorization)

```
1. Client connects to port 993 (Implicit TLS)
2. LOGIN username credential → verify-credentials → OK
3. LIST "" "*"
   → Return only mailboxes the user has mail:read access to
4. SELECT "INBOX"
   → evaluate(user, "mail:read", "mailbox:user@example.com")
   → RBAC passes → OK [READ-WRITE]
   → RBAC denies → NO [NOPERM]
5. FETCH, SEARCH → operates within the selected mailbox (authorized at SELECT)
6. STORE, EXPUNGE
   → evaluate(user, "mail:manage", "mailbox:user@example.com")
   → RBAC passes → OK
   → RBAC denies → NO [NOPERM]
```

---

## Recipient Resolution Algorithm

All resolution paths ultimately resolve to a **Mailbox** entity.

```python
async def resolve_recipient(address: str) -> ResolveResult | None:
    """Resolve an email address to a Mailbox for delivery."""
    local, domain = address.split("@")

    # 1. Check if this is a managed domain
    domain_obj = await get_domain(domain)
    if not domain_obj or not domain_obj.is_active:
        return None  # Not a managed domain

    # 2. Direct mailbox match (covers primary_email addresses)
    mailbox = await get_mailbox_by_address(address)
    if mailbox and mailbox.is_active:
        return ResolveResult(mailbox=mailbox)

    # 3. Alias match
    alias = await get_alias_by_address(address)
    if alias and alias.is_active:
        target_mailbox = await get_mailbox_by_id(alias.mailbox_id)
        if target_mailbox and target_mailbox.is_active:
            return ResolveResult(mailbox=target_mailbox)

    # 4. Catch-all match
    if domain_obj.catch_all_mailbox_id:
        catch_all_mailbox = await get_mailbox_by_id(domain_obj.catch_all_mailbox_id)
        if catch_all_mailbox and catch_all_mailbox.is_active:
            return ResolveResult(mailbox=catch_all_mailbox)

    return None  # No recipient found


@dataclass
class ResolveResult:
    mailbox: Mailbox
```

### Resolution Priority

```
1. mailbox.address exact match     → deliver to that Mailbox
2. alias.alias_address exact match → deliver to alias.mailbox (FK → Mailbox)
3. domain.catch_all_mailbox_id     → deliver to catch-all Mailbox
4. No match                        → reject (550 No such user)
```

> **Key change from previous design:** Resolution no longer returns a User — it returns a Mailbox.
> Delivery targets are always Mailboxes. The User is only needed for authentication, not delivery.

---

## API Key Management

### Key Format

- Pattern: `ms_<random 32 alphanumeric chars>`
- Total length: 35 characters
- Prefix `ms_` is used for detection during SMTP/IMAP authentication
- `key_prefix` stores the first 8 characters (e.g., `ms_a1b2c`) for display in the UI

### Creation Flow

```python
async def create_api_key(
    user_id: UUID,
    name: str,
    allowed_protocols: list[str] = ["smtp", "imap"],
    expires_at: datetime | None = None,
) -> tuple[ApiKey, str]:
    """Create a new API key. Returns (ApiKey record, raw key string)."""
    raw_key = f"ms_{''.join(secrets.choice(ALPHANUMERIC) for _ in range(32))}"
    hashed = argon2_hash(raw_key)

    api_key = ApiKey(
        user_id=user_id,
        name=name,
        key_prefix=raw_key[:8],
        hashed_key=hashed,
        allowed_protocols=allowed_protocols,
        expires_at=expires_at,
    )
    await db.save(api_key)

    # raw_key is returned ONCE and never stored
    return api_key, raw_key
```

### Verification Flow

```python
async def verify_api_key(
    raw_key: str,
    protocol: str,
) -> User | None:
    """Verify an API key credential.

    Uses prefix-based lookup for efficiency: extract the first 8 chars
    (key_prefix) to narrow candidates, then verify Argon2id hash.
    """
    prefix = raw_key[:8]  # e.g. "ms_a1b2c"

    # Find active, non-expired keys matching this prefix
    candidates = await get_active_api_keys_by_prefix(prefix)
    for key in candidates:
        if argon2_verify(key.hashed_key, raw_key):
            # Check protocol restriction
            if protocol not in key.allowed_protocols:
                return None  # Protocol not allowed for this key
            # Check expiry
            if key.expires_at and key.expires_at < utcnow():
                return None  # Key expired
            # Update last_used_at
            key.last_used_at = utcnow()
            await db.save(key)
            # Return the owning user
            return await get_user_by_id(key.user_id)

    return None  # No matching key found
```

### Self-Service Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/auth/me/apikeys` | List own API keys (prefix, name, protocols, last_used, expires_at — never raw key) |
| `POST` | `/auth/me/apikeys` | Create a new API key (returns raw key exactly once in response) |
| `DELETE` | `/auth/me/apikeys/{id}` | Revoke an API key (sets is_active=false) |

#### Create Request/Response

```json
// POST /auth/me/apikeys
// Request:
{
  "name": "Thunderbird laptop",
  "allowed_protocols": ["smtp", "imap"],
  "expires_at": "2026-12-31T23:59:59Z"  // optional, null = never
}

// Response (201):
{
  "id": "uuid",
  "name": "Thunderbird laptop",
  "key": "ms_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6",  // shown ONCE
  "key_prefix": "ms_a1b2c",
  "allowed_protocols": ["smtp", "imap"],
  "expires_at": "2026-12-31T23:59:59Z",
  "created_at": "2026-03-04T12:00:00Z"
}
```

> **Warning:** The `key` field is only present in the creation response. Subsequent GET requests only return `key_prefix`.

---

## Alias Policy

| Setting | Default | Description |
|---------|---------|-------------|
| `max_per_mailbox` | 0 | Max aliases per mailbox (0 = unlimited) |
| `allowed_domains` | `["*"]` | Domains where aliases can be created (* = all) |
| `allow_catch_all` | true | Whether catch-all is enabled |
| `reserved_addresses` | postmaster, abuse, admin... | Addresses that cannot be used as aliases |

### Alias Count Calculation Priority
1. `Mailbox.max_aliases > 0` → Per-mailbox individual limit
2. `Mailbox.max_aliases == 0` → Server default (`config.aliases.max_per_mailbox`)
3. Server default also 0 → Unlimited

> **Note:** Alias limits are per-mailbox (not per-user) because aliases point to mailboxes.
> Shared mailboxes can have their own alias limits independent of any user.

### Alias and Mailbox Interaction

- Aliases now point to mailboxes via `mailbox_id` (not `user_id`)
- An alias can point to a personal mailbox, a shared mailbox, or a system mailbox
- When creating an alias via the self-service `/auth/me/aliases` endpoint:
  - The alias is created pointing to the user's personal mailbox
  - The domain of the alias must be in the allowed domains list
- When creating an alias via the Admin API:
  - The admin can point the alias to any mailbox
  - Requires `aliases:create` permission

---

## Configuration Example

```yaml
auth:
  jwt_algorithm: RS256
  jwt_private_key_path: "/certs/jwt-private.pem"   # Auth service only
  jwt_public_key_path: "/certs/jwt-public.pem"      # All services
  jwt_access_expiry: 900       # 15 minutes (seconds)
  jwt_refresh_expiry: 604800   # 7 days (seconds)
  jwt_issuer: "mail-server-auth"
  jwt_audience: "mail-server"

  providers:
    - type: local
      enabled: true

    - type: oidc
      name: google
      enabled: true
      issuer_url: "https://accounts.google.com"
      client_id: "xxx.apps.googleusercontent.com"
      client_secret: "${GOOGLE_CLIENT_SECRET}"
      scopes: ["openid", "email", "profile"]
      auto_provision: true
      auto_link_by_email: true

    - type: oidc
      name: github
      enabled: true
      # GitHub does not support OIDC discovery → manual endpoint configuration
      authorization_url: "https://github.com/login/oauth/authorize"
      token_url: "https://github.com/login/oauth/access_token"
      userinfo_url: "https://api.github.com/user"
      emails_url: "https://api.github.com/user/emails"  # GitHub-specific: fetch verified emails
      id_token_supported: false  # GitHub is OAuth2 only, no ID token
      client_id: "${GITHUB_CLIENT_ID}"
      client_secret: "${GITHUB_CLIENT_SECRET}"
      scopes: ["user:email"]  # GitHub OAuth2 scope for email access
      auto_provision: true
      auto_link_by_email: true

    - type: oidc
      name: keycloak
      enabled: true
      # Keycloak connected as standard OIDC — no dedicated adapter
      issuer_url: "https://keycloak.example.com/realms/mail"
      client_id: "mail-server"
      client_secret: "${KEYCLOAK_CLIENT_SECRET}"
      scopes: ["openid", "email", "profile"]
      auto_provision: true
      auto_link_by_email: true

aliases:
  max_per_mailbox: 0
  allowed_domains: ["*"]
  allow_catch_all: true
  reserved_addresses:
    - postmaster
    - abuse
    - admin
    - root
    - webmaster
    - hostmaster
    - mailer-daemon

apikeys:
  max_per_user: 10          # Max API keys per user (0 = unlimited)
  default_expiry_days: 0    # 0 = never expires by default
  allowed_protocols: ["smtp", "imap"]  # Global default for new keys
```

---

## Security Considerations

### Password Hashing
- Algorithm: Argon2id
- Parameters: memory=65536 KB, iterations=3, parallelism=4 (OWASP recommended)
- Same parameters used for both passwords and API key hashing

### API Key Security
- Raw keys are returned exactly once at creation and never stored
- Keys are hashed with Argon2id before storage (same strength as passwords)
- `key_prefix` allows users to identify keys without exposing the full key
- Protocol restriction (`allowed_protocols`) provides defense-in-depth
- Expiration is optional but recommended for automated systems

### SMTP/IMAP Credential Detection
- If credential starts with `ms_` → always treated as API key (no password can start with `ms_`)
- This is a simple, unambiguous detection mechanism
- If a user sets a password starting with `ms_`, the system should reject it at password-change time

### JWT Security
- Short-lived access tokens (15 minutes, configurable)
- Algorithm: **RS256** (asymmetric) — auth service signs with private key, other services
  verify with public key only. HS256 is NOT used because a shared secret in a multi-service
  architecture means compromise of any service leaks the signing key.
- Refresh tokens for session extension (7 days, stored in DB, rotated on use)
- `aud` claim: `"mail-server"` — all services verify audience to prevent token misuse
- `iss` claim: `"mail-server-auth"` — identifies the issuing service
- Token contains role names and mailbox list for quick access decisions
- Full policy evaluation uses Redis-cached policy documents, not JWT contents

---

## Test Coverage

### Unit Tests
| ID | Target | Verification |
|----|--------|-------------|
| AUTH-T01 | LocalProvider | Correct password → user returned |
| AUTH-T02 | LocalProvider | Wrong password → None |
| AUTH-T03 | LocalProvider | Suspended user → None |
| AUTH-T04 | OIDCProvider | Valid ID token → user returned |
| AUTH-T05 | OIDCProvider | Expired ID token → None |
| AUTH-T06 | OIDCProvider | Auto-provision: new email → user created + mailbox created |
| AUTH-T07 | OIDCProvider | Auto-link: matching email → provider link added |
| AUTH-T08 | API key auth | Valid key (ms_ prefix) → user returned |
| AUTH-T09 | API key auth | Invalid key → None |
| AUTH-T10 | API key auth | Expired key → None |
| AUTH-T11 | API key auth | Inactive key → None |
| AUTH-T12 | API key auth | Wrong protocol → None |
| AUTH-T13 | Credential detect | `ms_xxx` → API key path |
| AUTH-T14 | Credential detect | Regular password → local auth path |
| AUTH-T15 | resolve_recipient | primary_email match → correct Mailbox returned |
| AUTH-T16 | resolve_recipient | alias match → alias's target Mailbox returned |
| AUTH-T17 | resolve_recipient | catch-all match → catch-all Mailbox returned |
| AUTH-T18 | resolve_recipient | no match → None |
| AUTH-T19 | resolve_recipient | inactive domain → None |
| AUTH-T20 | resolve_recipient | inactive mailbox → skipped |
| AUTH-T21 | User creation | Creates User + personal Mailbox + mailbox_user role |
| AUTH-T22 | API key create | Returns raw key once, stores Argon2id hash |
| AUTH-T23 | API key revoke | Sets is_active=false |
| AUTH-T24 | API key list | Returns prefix, name, protocols — NOT raw key |
| AUTH-T25 | Password reject | Password starting with "ms_" → rejected at change time |

### Integration Tests
| ID | Target | Verification |
|----|--------|-------------|
| AUTH-T26 | SMTP AUTH | Password auth → 235 OK → MAIL FROM own address → 250 OK |
| AUTH-T27 | SMTP AUTH | API key auth → 235 OK → MAIL FROM own address → 250 OK |
| AUTH-T28 | SMTP AUTH | API key with imap-only protocol → 535 Failed |
| AUTH-T29 | SMTP AUTH | MAIL FROM other's address → 550 Not authorized |
| AUTH-T30 | IMAP LOGIN | Password auth → OK → SELECT own mailbox → OK |
| AUTH-T31 | IMAP LOGIN | API key auth → OK → SELECT own mailbox → OK |
| AUTH-T32 | IMAP LOGIN | API key with smtp-only protocol → NO |
| AUTH-T33 | IMAP LOGIN | SELECT other's mailbox → NO |
| AUTH-T34 | IMAP LIST | Returns only authorized mailboxes |
| AUTH-T35 | IMAP XOAUTH2 | Valid OAuth token → OK |
| AUTH-T36 | OIDC flow | Full authorization code flow → JWT issued |
| AUTH-T37 | OIDC flow | Auto-provision → user + mailbox + role created |
| AUTH-T38 | Alias resolution | Alias → correct mailbox delivery |
| AUTH-T39 | Catch-all resolution | Unmatched address → catch-all mailbox delivery |
| AUTH-T40 | API key lifecycle | Create → use in SMTP → revoke → use again fails |
