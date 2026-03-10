# RBAC System — AWS IAM-Style Authorization

## Design Principles

1. **Policy-based** — Roles contain policies; policies are JSON documents declaring permissions
2. **Explicit Deny > Explicit Allow > Implicit Deny** — Same evaluation order as AWS IAM
3. **Action + Resource separation** — Permissions declared as "what (Action) on where (Resource)"
4. **Scope support** — Role assignments can be scoped to limit access (e.g., specific domains, specific mailboxes)
5. **Universal coverage** — RBAC governs ALL access: Admin API, Dashboard, SMTP, and IMAP

> **RBAC applies everywhere.** Unlike previous designs where SMTP/IMAP only required authentication,
> the RBAC system now evaluates permissions for all operations including mail read/send/manage
> at the mailbox level. Every authenticated action is subject to policy evaluation.

---

## Comparison with Simple Role Systems

| Aspect | Simple Role | RBAC (This System) |
|--------|-------------|---------------------|
| Permission storage | `User.role: admin\|user` | `UserRole` M:N + `Policy` JSON |
| Permission check | `if user.role == "admin"` | `PolicyEvaluator.evaluate(action, resource)` |
| Custom permissions | Not possible | Freely defined via Policy documents |
| Domain-scoped admin | Not possible | Scope restricts role to specific domains |
| Mailbox-level access | Not possible | Scope restricts role to specific mailboxes |
| Role count | 2 (admin, user) | Unlimited (built-in + custom) |

**Migration:** Remove `User.role` field → replace with `user_roles` table.
- Former `role=admin` → assign `super_admin` role
- Former `role=user` → assign `mailbox_user` role (auto-assigned to all users)

---

## Core Concepts

### 1. Policy

A JSON document declaring permissions. Structurally identical to AWS IAM Policy.

```json
{
  "version": "2025-01-01",
  "statements": [
    {
      "sid": "AllowUserRead",
      "effect": "allow",
      "actions": ["users:read", "users:list"],
      "resources": ["user:*"]
    },
    {
      "sid": "DenyUserDelete",
      "effect": "deny",
      "actions": ["users:delete"],
      "resources": ["user:*"]
    }
  ]
}
```

| Field | Type | Description |
|-------|------|-------------|
| `version` | string | Policy document version (for forward compatibility) |
| `statements` | array | List of permission declarations |
| `statements[].sid` | string? | Statement ID (for identification/logging, optional) |
| `statements[].effect` | `"allow"` \| `"deny"` | Allow or deny |
| `statements[].actions` | string[] | Actions to allow/deny |
| `statements[].resources` | string[] | Target resource patterns |

### 2. Role

A collection of policies. Assigning a role to a user applies all attached policies.

```
Role "domain_admin"
  ├── Policy "UserManagement"      → users:create, users:read, users:update ...
  ├── Policy "AliasManagement"     → aliases:* ...
  ├── Policy "DomainManagement"    → domains:* ...
  ├── Policy "DomainMailAccess"    → mail:*, mailbox:* on mailbox:*@<domain>
  └── Policy "SystemView"          → system:health ...
```

### 3. Action

Format: `<resource-type>:<operation>`.

### 4. Resource

Format: `<resource-type>:<identifier>`. Supports wildcards.

### 5. Scope

Metadata that restricts the access boundary when assigning a role.

```json
{
  "domains": ["example.com", "example.org"],
  "mailboxes": ["info@example.com", "support@example.com"]
}
```

When scope is set, even if a policy grants access, resources outside the scope are denied.
When scope is `null`, there is no restriction (full access).

**Scope fields:**
- `domains` — Restricts access to resources belonging to listed domains
- `mailboxes` — Restricts access to specific mailboxes (for mail actions). If omitted but `domains` is set, all mailboxes in the scoped domains are accessible.

---

## Action Catalog

### User Management
| Action | Description |
|--------|-------------|
| `users:create` | Create a user |
| `users:read` | View user details |
| `users:list` | List users |
| `users:update` | Update user info (display_name, status, preferred_language) |
| `users:delete` | Deactivate a user (soft delete) |
| `users:reset-password` | Force password reset |
| `users:*` | All user-related actions |

### Domain Management
| Action | Description |
|--------|-------------|
| `domains:create` | Register a domain |
| `domains:read` | View domain details |
| `domains:list` | List domains |
| `domains:update` | Update domain (catch-all, etc.) |
| `domains:delete` | Delete a domain |
| `domains:verify` | Trigger DNS verification |
| `domains:*` | All domain-related actions |

### Alias Management
| Action | Description |
|--------|-------------|
| `aliases:create` | Create an alias |
| `aliases:read` | View alias details |
| `aliases:list` | List aliases |
| `aliases:delete` | Deactivate an alias |
| `aliases:*` | All alias-related actions |

### Mail Operations (End-User — Evaluated During SMTP/IMAP)
| Action | Description |
|--------|-------------|
| `mail:read` | Read emails in a mailbox (IMAP FETCH, SEARCH, LIST) |
| `mail:send` | Send emails from a mailbox address (SMTP MAIL FROM) |
| `mail:manage` | Manage folders, flags, expunge in a mailbox |
| `mail:delegate` | Grant other users access to a mailbox |
| `mail:*` | All mail-related actions |

> **Protocol mapping:**
> - IMAP `SELECT`, `EXAMINE`, `FETCH`, `SEARCH` → `mail:read`
> - SMTP `MAIL FROM:<address>` → `mail:send`
> - IMAP `STORE`, `EXPUNGE`, `CREATE`, `DELETE`, `RENAME` (folders) → `mail:manage`
> - Delegation API → `mail:delegate`

### Mailbox Administration (Admin API)
| Action | Description |
|--------|-------------|
| `mailbox:create` | Create a new mailbox |
| `mailbox:delete` | Delete a mailbox |
| `mailbox:update` | Update mailbox settings (quota, type, etc.) |
| `mailbox:list` | List all mailboxes (admin view) |
| `mailbox:*` | All mailbox administration actions |

### API Key Management
| Action | Description |
|--------|-------------|
| `apikey:create` | Create a new API key (self-service) |
| `apikey:revoke` | Revoke/delete an API key |
| `apikey:list` | List own API keys |
| `apikey:admin` | Manage other users' API keys (admin only) |
| `apikey:*` | All API key actions |

### Configuration Management
| Action | Description |
|--------|-------------|
| `config:read` | View configuration |
| `config:update` | Update configuration (+ Kafka event publish) |
| `config:seed` | Force seed data reload |
| `config:*` | All config-related actions |

### Queue Management
| Action | Description |
|--------|-------------|
| `queue:read` | View queue messages/stats |
| `queue:retry` | Force message retry |
| `queue:delete` | Delete queue messages |
| `queue:flush` | Retry all deferred messages |
| `queue:*` | All queue-related actions |

### Filter Management
| Action | Description |
|--------|-------------|
| `filters:read` | View filter settings |
| `filters:update` | Enable/disable filters, adjust weights |
| `filters:*` | All filter-related actions |

### RBAC Management
| Action | Description |
|--------|-------------|
| `roles:create` | Create a custom role |
| `roles:read` | View role details |
| `roles:list` | List roles |
| `roles:update` | Update role (attach/detach policies) |
| `roles:delete` | Delete a custom role (system roles cannot be deleted) |
| `roles:assign` | Assign/unassign roles to/from users |
| `roles:*` | All role-related actions |
| `policies:create` | Create a custom policy |
| `policies:read` | View policy details |
| `policies:list` | List policies |
| `policies:update` | Update policy document (system policies cannot be modified) |
| `policies:delete` | Delete a custom policy (system policies cannot be deleted) |
| `policies:*` | All policy-related actions |

### System
| Action | Description |
|--------|-------------|
| `system:health` | View system health |
| `system:metrics` | View metrics |
| `system:logs` | Change log level |
| `system:*` | All system-related actions |

---

## Resource Patterns

```
<resource-type>:<identifier>
```

| Pattern | Description | Example |
|---------|-------------|---------|
| `*` | All resources | — |
| `user:*` | All users | — |
| `user:<uuid>` | Specific user | `user:550e8400-...` |
| `domain:*` | All domains | — |
| `domain:<name>` | Specific domain | `domain:example.com` |
| `alias:*` | All aliases | — |
| `mailbox:*` | All mailboxes | — |
| `mailbox:<address>` | Specific mailbox | `mailbox:info@example.com` |
| `mailbox:*@<domain>` | All mailboxes in a domain | `mailbox:*@example.com` |
| `apikey:*` | All API keys | — |
| `apikey:<key-id>` | Specific API key | `apikey:550e8400-...` |
| `config:*` | All config | — |
| `config:<ns>:*` | Entire config namespace | `config:server:*` |
| `config:<ns>:<key>` | Specific config key | `config:server:mode` |
| `queue:*` | All queue messages | — |
| `filter:*` | All filters | — |
| `role:*` | All roles | — |
| `policy:*` | All policies | — |
| `system:*` | System resources | — |

### Wildcard Matching Rules

1. `*` → matches everything
2. `users:*` → matches `users:create`, `users:read`, `users:delete`, etc.
3. `config:server:*` → matches `config:server:mode`, `config:server:hostname`, etc.
4. `mailbox:*@example.com` → matches `mailbox:info@example.com`, `mailbox:admin@example.com`, etc.
5. Matching is prefix + glob: `:*` matches everything at and below that level

```python
def matches(pattern: str, target: str) -> bool:
    """Wildcard pattern matching."""
    if pattern == "*":
        return True
    if pattern == target:
        return True
    if pattern.endswith(":*"):
        prefix = pattern[:-1]  # "users:" or "config:server:"
        return target.startswith(prefix)
    # Domain-scoped mailbox pattern: mailbox:*@example.com
    if ":*@" in pattern:
        resource_type, wildcard_domain = pattern.split(":*@", 1)
        if target.startswith(f"{resource_type}:") and target.endswith(f"@{wildcard_domain}"):
            return True
    return False
```

---

## Policy Evaluation Algorithm

```python
async def evaluate(
    user_id: UUID,
    action: str,
    resource: str,
) -> bool:
    """
    Permission evaluation.

    1. Collect all roles (UserRole) for the user
    2. Collect all policies (Policy) from each role
    3. Two-pass evaluation:
       Pass 1 — Scan ALL statements across ALL roles for explicit deny
               (deny is evaluated REGARDLESS of scope to prevent bypass)
       Pass 2 — Scan statements for explicit allow (scope IS checked for allow)
    4. Result: Explicit Deny → DENY; Explicit Allow → ALLOW; else → Implicit DENY
    5. Dynamic variable resolution: expand ${own_mailboxes} etc. before matching
    """
    user_roles = await get_user_roles(user_id)

    # Pass 1: Check for explicit deny across ALL roles (scope does NOT gate deny)
    for user_role in user_roles:
        role = await get_role_with_policies(user_role.role_id)
        for policy in role.policies:
            if not policy.is_active:
                continue
            for stmt in policy.document["statements"]:
                if stmt["effect"] != "deny":
                    continue
                resolved_resources = resolve_variables(
                    stmt["resources"], user_id, user_role
                )
                action_match = any(matches(a, action) for a in stmt["actions"])
                resource_match = any(matches(r, resource) for r in resolved_resources)
                if action_match and resource_match:
                    return False  # Explicit Deny → immediate reject

    # Pass 2: Check for explicit allow (scope IS checked)
    for user_role in user_roles:
        # Scope check: if scope is set, verify the resource is within scope
        if user_role.scope and not scope_matches(user_role.scope, action, resource):
            continue  # This role's allows are out of scope → skip

        role = await get_role_with_policies(user_role.role_id)
        for policy in role.policies:
            if not policy.is_active:
                continue
            for stmt in policy.document["statements"]:
                if stmt["effect"] != "allow":
                    continue
                resolved_resources = resolve_variables(
                    stmt["resources"], user_id, user_role
                )
                action_match = any(matches(a, action) for a in stmt["actions"])
                resource_match = any(matches(r, resource) for r in resolved_resources)
                if action_match and resource_match:
                    return True  # Explicit Allow

    return False  # Implicit Deny (no allow matched)
```

### Dynamic Variable Resolution

Some built-in policies use dynamic variables that are resolved at evaluation time.
Variables use the syntax `${variable_name}` and are expanded before pattern matching.

**Supported variables:**

| Variable | Resolves To | Example Result | Used In |
|----------|-------------|----------------|---------|
| `${own_mailboxes}` | List of the user's personal mailbox addresses | `["user@example.com"]` | `MailboxOwnerFull` policy |
| `${user.id}` | The authenticated user's UUID | `"550e8400-..."` | API key self-management, user self-access |
| `${user.primary_email}` | The user's primary email address | `"user@example.com"` | Alias self-management |

> **Canonical syntax:** Always `${name}` with dot notation for nested fields.
> Do NOT use `${own}` or other shorthand — use the full variable names above.
> Any unrecognized variable in a policy document is treated as a literal string
> (no expansion) and logged as a warning.

```python
async def resolve_variables(
    resources: list[str],
    user_id: UUID,
    user_role: UserRole,
) -> list[str]:
    """Resolve dynamic variables in resource patterns."""
    resolved = []
    for r in resources:
        if "${own_mailboxes}" in r:
            # Fetch the user's personal mailbox addresses
            mailboxes = await get_user_mailbox_addresses(user_id)
            for mb in mailboxes:
                resolved.append(r.replace("${own_mailboxes}", mb))
        elif "${user.id}" in r:
            resolved.append(r.replace("${user.id}", str(user_id)))
        elif "${user.primary_email}" in r:
            user = await get_user_by_id(user_id)
            resolved.append(r.replace("${user.primary_email}", user.primary_email))
        else:
            resolved.append(r)
    return resolved
```

### Scope Matching Logic

```python
def scope_matches(scope: dict, action: str, resource: str) -> bool:
    """
    Check scope constraints.

    IMPORTANT: When scope is set, resources that cannot be domain-resolved
    are DENIED by default (fail-closed). This prevents privilege escalation
    where a scoped role could access resources outside its scope boundary.
    """
    if "domains" in scope:
        allowed_domains = scope["domains"]
        resource_domain = extract_domain_from_resource(resource)
        if resource_domain is None:
            # Resource has no domain context (e.g., user:<uuid>, config:*)
            # For domain-scoped roles, deny access to non-domain resources
            # Exception: actions that are inherently domain-scoped at the API layer
            #   (e.g., users:list filtered by domain in the query)
            return False
        if resource_domain not in allowed_domains:
            return False

    # Mailbox scope: for mail actions, verify the target mailbox is allowed
    if "mailboxes" in scope:
        allowed_mailboxes = scope["mailboxes"]
        if action.startswith("mail:") or resource.startswith("mailbox:"):
            resource_mailbox = extract_mailbox_from_resource(resource)
            if resource_mailbox and resource_mailbox not in allowed_mailboxes:
                # Also check domain-level wildcard in mailbox scope
                resource_domain = resource_mailbox.split("@")[1] if "@" in resource_mailbox else None
                if not resource_domain or f"*@{resource_domain}" not in allowed_mailboxes:
                    return False

    return True


def extract_domain_from_resource(resource: str) -> str | None:
    """Extract domain from a resource identifier."""
    # mailbox:info@example.com → example.com
    if "@" in resource:
        return resource.split("@")[1]
    # domain:example.com → example.com
    if resource.startswith("domain:"):
        return resource.split(":", 1)[1]
    return None


def extract_mailbox_from_resource(resource: str) -> str | None:
    """Extract mailbox address from a resource identifier."""
    # mailbox:info@example.com → info@example.com
    if resource.startswith("mailbox:") and "@" in resource:
        return resource.split(":", 1)[1]
    return None
```

> **NOTE:** For Admin API requests, the domain/mailbox context is extracted from the request parameters.
> For SMTP/IMAP requests, the context comes from the protocol commands (MAIL FROM, SELECT, etc.).

---

## Built-in Policies (System Policies)

### Administration Policies

| Policy Name | Effect | Actions | Resources | Purpose |
|-------------|--------|---------|-----------|---------|
| `FullAccess` | allow | `*` | `*` | Full system access |
| `UserManagement` | allow | `users:*` | `user:*` | Full user management |
| `DomainManagement` | allow | `domains:*` | `domain:*` | Full domain management |
| `AliasManagement` | allow | `aliases:*` | `alias:*` | Full alias management |
| `ConfigReadOnly` | allow | `config:read` | `config:*` | Read-only config access |
| `ConfigManagement` | allow | `config:read`, `config:update` | `config:*` | Config management |
| `QueueOperations` | allow | `queue:*` | `queue:*` | Full queue management |
| `FilterManagement` | allow | `filters:*` | `filter:*` | Full filter management |
| `RBACManagement` | allow | `roles:*`, `policies:*` | `role:*`, `policy:*` | RBAC management |
| `SystemView` | allow | `system:health`, `system:metrics` | `system:*` | System status view |
| `ReadOnly` | allow | `users:read`, `users:list`, `domains:read`, `domains:list`, `aliases:read`, `aliases:list`, `config:read`, `queue:read`, `filters:read`, `system:health`, `mailbox:list`, `mail:read` | `*` | Global read-only |

### Mail & Mailbox Policies

| Policy Name | Effect | Actions | Resources | Purpose |
|-------------|--------|---------|-----------|---------|
| `MailboxOwnerFull` | allow | `mail:read`, `mail:send`, `mail:manage` | `mailbox:${own_mailboxes}` | Owner access to own mailboxes. `${own_mailboxes}` is resolved dynamically to the user's personal mailbox addresses at evaluation time. |
| `ApiKeySelfManage` | allow | `apikey:create`, `apikey:revoke`, `apikey:list` | `apikey:${user.id}:*` | Self-service API key management. `${user.id}` resolved dynamically; scoped to own keys. |
| `MailboxAdminFull` | allow | `mailbox:create`, `mailbox:delete`, `mailbox:update`, `mailbox:list` | `mailbox:*` | Full mailbox administration |
| `DomainMailAccess` | allow | `mail:*`, `mailbox:*` | `mailbox:*` | Full mail + mailbox access (intended to be scoped per domain via UserRole.scope) |
| `MailReadOnly` | allow | `mail:read`, `mailbox:list` | `mailbox:*` | Read-only access to all mailboxes |
| `ApiKeyAdminFull` | allow | `apikey:*` | `apikey:*` | Full API key management including other users' keys |

> Built-in policies are marked `is_system=true` and **cannot be deleted or modified**.

---

## Built-in Roles (System Roles)

| Role Name | Attached Policies | Purpose | Scope Usage |
|-----------|-------------------|---------|-------------|
| `super_admin` | `FullAccess` | Full system administrator | Not required (scope=null) |
| `domain_admin` | `UserManagement`, `DomainManagement`, `AliasManagement`, `DomainMailAccess`, `SystemView` | Domain-scoped administrator | **Required** — `scope.domains` |
| `operator` | `ConfigManagement`, `QueueOperations`, `FilterManagement`, `MailReadOnly`, `SystemView` | System operator (config/queue/filter ops) | Optional |
| `auditor` | `ReadOnly` | Read-only auditor (includes mail:read + mailbox:list) | Optional |
| `mailbox_user` | `MailboxOwnerFull`, `ApiKeySelfManage` | Standard mail user | Not required (scope=null) |

### Role Details

**`mailbox_user`** — Auto-assigned to ALL users upon creation.
- Grants `mail:read`, `mail:send`, `mail:manage` on the user's own personal mailboxes (resolved dynamically via `${own_mailboxes}`)
- Grants `apikey:create`, `apikey:revoke`, `apikey:list` for self-service API key management
- This role ensures every user can access their own mailbox and manage their own API keys without any admin intervention

**`domain_admin`** — Must be assigned with `scope.domains`.
- In addition to user/domain/alias management, now includes `DomainMailAccess` which grants `mail:*` and `mailbox:*` on mailboxes within the scoped domains
- A domain_admin for `example.com` can read/send/manage mail and administer mailboxes for all `*@example.com` addresses
- **Scope enforcement (fail-closed):** When `scope.domains` is set, resources that cannot be
  domain-resolved (e.g., `user:<uuid>`) are denied by default. The Admin API layer must pass
  domain-resolvable resources (e.g., `user:<uuid>@<domain>` or `domain:<name>`) to the evaluator.
  For user management, the API filters users by `primary_email` domain membership before
  passing to RBAC evaluation.
- **Cannot escalate:** A domain_admin cannot create/modify users outside their scoped domains,
  cannot assign roles with broader scope than their own, and cannot modify system roles/policies

**`operator`** — System operations role.
- Now includes `MailReadOnly` for mailbox monitoring and troubleshooting
- Can list and read all mailboxes but cannot send, manage, or delete

**`auditor`** — Read-only access.
- `ReadOnly` policy now includes `mail:read` and `mailbox:list`
- Can read mail in any mailbox for audit purposes

### Custom Role Example

**"Marketing queue manager"** — Can view and retry queue, but cannot delete:
```json
{
  "version": "2025-01-01",
  "statements": [
    {
      "sid": "AllowQueueView",
      "effect": "allow",
      "actions": ["queue:read", "queue:retry"],
      "resources": ["queue:*"]
    },
    {
      "sid": "DenyQueueDelete",
      "effect": "deny",
      "actions": ["queue:delete", "queue:flush"],
      "resources": ["queue:*"]
    }
  ]
}
```

**"Shared mailbox delegate"** — Access to a specific shared mailbox:
```json
{
  "version": "2025-01-01",
  "statements": [
    {
      "sid": "AllowSharedMailboxAccess",
      "effect": "allow",
      "actions": ["mail:read", "mail:send", "mail:manage"],
      "resources": ["mailbox:support@example.com"]
    }
  ]
}
```

**"example.com domain admin"** — Role assignment with scope:
```json
{
  "user_id": "admin-uuid",
  "role_id": "<domain_admin role UUID>",
  "scope": {
    "domains": ["example.com"],
    "mailboxes": ["*@example.com"]
  }
}
```

---

## API Key System

### ApiKey Model

```
┌──────────────────────────────────────────┐
│ ApiKey                                    │
│ ──────                                    │
│ id: UUID (PK)                             │
│ user_id: UUID (FK → User)                 │
│ name: str                                 │  ← Human label, e.g. "Thunderbird laptop"
│ key_prefix: str(8)                        │  ← First 8 chars for display/identification
│ hashed_key: str                           │  ← Argon2id hash of the full key
│ allowed_protocols: list[str]              │  ← ["smtp", "imap"], default both
│ expires_at: datetime? (null = never)      │
│ last_used_at: datetime?                   │
│ is_active: bool (default=true)            │
│ created_at: datetime                      │
└──────────────────────────────────────────┘
```

### Key Format

- Format: `ms_<random 32 alphanumeric chars>` (total 35 characters)
- Prefix `ms_` stands for "mail-server"
- Example: `ms_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6`
- The `key_prefix` stores the first 8 characters (e.g., `ms_a1b2c`) for identification in the UI

### Key Lifecycle

1. **Creation:** User requests via `POST /auth/me/apikeys`. Server generates key, stores Argon2id hash, returns the raw key **exactly once**. The raw key is never stored.
2. **Usage:** Client uses the key as password in SMTP AUTH or IMAP LOGIN. Server detects `ms_` prefix, looks up matching keys for the user, verifies with Argon2id.
3. **Revocation:** User revokes via `DELETE /auth/me/apikeys/{id}`. Sets `is_active=false`.
4. **Expiration:** If `expires_at` is set and past, the key is rejected during authentication.

### Authentication Detection

When a credential is presented during SMTP/IMAP auth:
- If it starts with `ms_` → API key authentication path
- Otherwise → regular password authentication path (or XOAUTH2)

### API Key RBAC Integration

After API key authentication succeeds:
1. Verify `allowed_protocols` includes the current protocol (smtp/imap)
2. Load the user's roles and policies (same as password auth)
3. Evaluate RBAC for the requested action
4. API keys do NOT bypass RBAC — they are simply an alternative credential

### API Key Admin API Endpoints

#### Self-Service (under `/auth/me`)
| Method | Path | Action Required | Description |
|--------|------|-----------------|-------------|
| `GET` | `/auth/me/apikeys` | `apikey:list` | List own API keys (prefix, name, protocols, last_used, expires_at) |
| `POST` | `/auth/me/apikeys` | `apikey:create` | Create a new API key (returns raw key once) |
| `DELETE` | `/auth/me/apikeys/{id}` | `apikey:revoke` | Revoke an API key |

#### Admin Management (under `/users/{id}`)
| Method | Path | Action Required | Description |
|--------|------|-----------------|-------------|
| `GET` | `/users/{id}/apikeys` | `apikey:admin` | List a user's API keys |
| `DELETE` | `/users/{id}/apikeys/{key_id}` | `apikey:admin` | Revoke a user's API key |

---

## SMTP/IMAP RBAC Integration

### Authentication + Authorization Flow

```
1. Client connects to SMTP (25/587) or IMAP (993)
2. Client sends AUTH: username (email) + credential (password OR api_key)
3. Auth service validates credential:
   a. If credential starts with "ms_" → API key path:
      - Look up user by email
      - Find matching ApiKey records for the user
      - Verify hashed_key with Argon2id
      - Check is_active and not expired
      - Check allowed_protocols includes current protocol (smtp/imap)
      - Update last_used_at
   b. Else → password path:
      - LocalProvider.verify(user, password)
   c. XOAUTH2 → OIDC token path:
      - Verify JWT/OAuth token signature and claims
4. Auth succeeds → Load user's roles + policies (cached in Redis)
5. Protocol-specific RBAC check:
   - SMTP MAIL FROM <addr>: evaluate(user, "mail:send", "mailbox:<addr>")
   - IMAP SELECT <mailbox>: evaluate(user, "mail:read", "mailbox:<addr>")
   - IMAP STORE/EXPUNGE: evaluate(user, "mail:manage", "mailbox:<addr>")
6. RBAC passes → proceed with operation
7. RBAC denies → protocol-specific error response
```

### Protocol Error Mapping

| Protocol | Condition | Response |
|----------|-----------|----------|
| SMTP | Auth failed | `535 5.7.8 Authentication failed` |
| SMTP | RBAC denied (mail:send) | `550 5.7.1 Not authorized to send from this address` |
| IMAP | Auth failed | `NO [AUTHENTICATIONFAILED] Authentication failed` |
| IMAP | RBAC denied (mail:read) | `NO [NOPERM] Insufficient permissions for this mailbox` |
| IMAP | RBAC denied (mail:manage) | `NO [NOPERM] Insufficient permissions to modify this mailbox` |

### RBAC Check Points in SMTP

| SMTP Command | RBAC Check | Action | Resource |
|-------------|------------|--------|----------|
| `AUTH` | Authentication only | — | — |
| `MAIL FROM:<addr>` | Authorization | `mail:send` | `mailbox:<addr>` |
| `RCPT TO:<addr>` | No RBAC (recipient resolution) | — | — |
| `DATA` | No additional check (authorized at MAIL FROM) | — | — |

### RBAC Check Points in IMAP

| IMAP Command | RBAC Check | Action | Resource |
|-------------|------------|--------|----------|
| `LOGIN` / `AUTHENTICATE` | Authentication only | — | — |
| `SELECT` / `EXAMINE` | Authorization | `mail:read` | `mailbox:<addr>` |
| `FETCH` / `SEARCH` | Cached from SELECT | — | — |
| `STORE` / `EXPUNGE` | Authorization | `mail:manage` | `mailbox:<addr>` |
| `CREATE` / `DELETE` / `RENAME` (folders) | Authorization | `mail:manage` | `mailbox:<addr>` |
| `LIST` | Filtered by RBAC | `mail:read` | Each `mailbox:<addr>` |

> **IMAP LIST filtering:** The LIST response only includes mailboxes the user has `mail:read` permission for.
> The auth service provides a list of accessible mailboxes upon login, and the IMAP service filters accordingly.

### Shared Mailbox Access via IMAP

For shared mailboxes (type=shared), access is granted through RBAC policies:

1. Admin creates a shared mailbox (e.g., `support@example.com`, type=shared, no owner)
2. Admin creates a custom policy granting `mail:read`, `mail:send`, `mail:manage` on `mailbox:support@example.com`
3. Admin creates a custom role with this policy and assigns it to the designated users
4. Alternatively, a `domain_admin` scoped to the mailbox's domain automatically has access

Users can then access the shared mailbox in their IMAP client (it appears in LIST) and send from it via SMTP.

---

## Self-Management (Outside RBAC)

The following actions are permitted for all authenticated users regardless of RBAC evaluation:

| Feature | Endpoint | Condition |
|---------|----------|-----------|
| View own profile | `GET /auth/me` | Authentication only |
| Update own display_name | `PATCH /auth/me` | Authentication only |
| Change own password | `POST /auth/me/change-password` | Authentication + current password verification |
| View own aliases | `GET /auth/me/aliases` | Authentication only |
| Create own alias | `POST /auth/me/aliases` | Authentication + alias count within limit |
| Delete own alias | `DELETE /auth/me/aliases/{id}` | Authentication + ownership verification |
| View linked providers | `GET /auth/me/providers` | Authentication only |
| List own API keys | `GET /auth/me/apikeys` | Authentication only |
| Create API key | `POST /auth/me/apikeys` | Authentication only |
| Revoke own API key | `DELETE /auth/me/apikeys/{id}` | Authentication + ownership verification |

> These endpoints are under `/auth/me` and do NOT go through RBAC evaluation.
> Only the `require_authenticated()` middleware is applied.
>
> **Note on API key self-management:** While `apikey:create`, `apikey:revoke`, `apikey:list` actions exist
> in the RBAC catalog (and the `mailbox_user` role grants them), the `/auth/me/apikeys` endpoints
> bypass RBAC for simplicity — they are inherently self-scoped. The RBAC actions are relevant
> for the admin endpoints (`/users/{id}/apikeys`) where `apikey:admin` is required.

---

## JWT Integration

### JWT Payload

```json
{
  "sub": "user-uuid",
  "email": "admin@example.com",
  "roles": ["super_admin", "mailbox_user"],
  "mailboxes": ["admin@example.com"],
  "exp": 1234567890,
  "iat": 1234567890
}
```

| Field | Description |
|-------|-------------|
| `sub` | User UUID |
| `email` | User's primary email |
| `roles` | Array of assigned role names |
| `mailboxes` | Array of the user's accessible mailbox addresses (personal + delegated) |
| `exp` | Token expiration timestamp |
| `iat` | Token issued-at timestamp |

- `roles` array: role names assigned to the user
- `mailboxes` array: quick reference for the user's mailbox access (avoids DB lookup for common checks)
- Admin API middleware: if `roles` is empty (no roles at all), block Admin API access (403). Note: `mailbox_user` alone does NOT grant Admin API access.
- Fine-grained permission check: API endpoints call `PolicyEvaluator.evaluate(action, resource)`

### Permission Caching Strategy

- **JWT contains role names only** (full policy documents are NOT embedded — token size concern)
- **JWT contains mailbox list** for quick protocol-level access checks
- **Policy documents are cached in Redis** (TTL 5 minutes)
  - Key: `rbac:role:{role_id}:policies`
  - Cache invalidated on policy change
- **Evaluation results are cached in Redis** (TTL 1 minute, optional)
  - Key: `rbac:eval:{user_id}:{action}:{resource}`
  - Invalidated on role/policy change for the affected user
- **SMTP/IMAP session caching:** After authentication, the auth result (user ID, roles, accessible mailboxes) is cached for the session duration to avoid per-command DB lookups

### Token Renewal

After role assignment/removal, the JWT's `roles` and `mailboxes` fields may become stale.

- **Short-term:** Keep JWT expiration short (15 minutes) + use refresh tokens
- **Medium-term:** Admin API compares JWT roles with DB on each request (negligible perf impact with Redis cache)
- **SMTP/IMAP:** Sessions are long-lived; role changes take effect on next login
- **MVP:** Role changes require re-login (simple, low operational burden)

---

## Data Model

```
┌──────────────────────────────────────────┐
│ Role                                      │
│ ─────                                     │
│ id: UUID (PK)                             │
│ name: str (unique)                        │  ← "super_admin", "domain_admin", etc.
│ description: str                          │
│ is_system: bool (default=false)           │  ← true = cannot delete/modify
│ is_active: bool (default=true)            │
│ created_at, updated_at                    │
└──────────────────────────────────────────┘

┌──────────────────────────────────────────┐
│ Policy                                    │
│ ──────                                    │
│ id: UUID (PK)                             │
│ name: str (unique)                        │  ← "FullAccess", "UserManagement", etc.
│ description: str                          │
│ document: JSON                            │  ← Policy document (statements array)
│ is_system: bool (default=false)           │  ← true = cannot delete/modify
│ is_active: bool (default=true)            │
│ created_at, updated_at                    │
└──────────────────────────────────────────┘

┌──────────────────────────────────────────┐
│ RolePolicy (M:N)                          │
│ ──────────                                │
│ role_id: UUID (FK → Role, PK)             │
│ policy_id: UUID (FK → Policy, PK)         │
│ PK: (role_id, policy_id)                  │
└──────────────────────────────────────────┘

┌──────────────────────────────────────────┐
│ UserRole (M:N)                            │
│ ────────                                  │
│ id: UUID (PK)                             │
│ user_id: UUID (FK → User)                 │
│ role_id: UUID (FK → Role)                 │
│ scope: JSON (nullable)                    │  ← {"domains": [...], "mailboxes": [...]}
│ granted_by: UUID (FK → User, nullable)    │  ← Who assigned this role
│ granted_at: timestamp                     │
│ UQ: (user_id, role_id, scope)             │  ← Prevent duplicate role+scope
└──────────────────────────────────────────┘

┌──────────────────────────────────────────┐
│ ApiKey                                    │
│ ──────                                    │
│ id: UUID (PK)                             │
│ user_id: UUID (FK → User)                 │
│ name: str                                 │  ← Human label, e.g. "Thunderbird laptop"
│ key_prefix: str(8)                        │  ← First 8 chars for display
│ hashed_key: str                           │  ← Argon2id hash
│ allowed_protocols: JSON                   │  ← ["smtp", "imap"]
│ expires_at: datetime? (null = never)      │
│ last_used_at: datetime?                   │
│ is_active: bool (default=true)            │
│ created_at: datetime                      │
└──────────────────────────────────────────┘
```

### User Model Changes

```diff
 User:
   id, username, primary_email, display_name, password_hash,
-  status, role(admin|user), max_aliases, created_at, updated_at
+  status, preferred_language, created_at, updated_at
   1:N → EmailAlias
   1:N → AuthProviderLink
   1:N → Mailbox
+  1:N → UserRole  (role assignments)
+  1:N → ApiKey    (API keys)
```

> **Note:** `max_aliases` moved from User to Mailbox (per-mailbox alias limits).
> See `phase01-foundation.md` Mailbox model and `auth-system.md` Alias Policy.

**`role` field removed.** All permissions are evaluated via `UserRole → Role → Policy`.
**`mailbox_user` auto-assigned** to every user upon creation.

---

## Seed Data

Loaded from `config.seed.yaml` or a separate `rbac.seed.yaml` on initial boot:

```yaml
rbac:
  policies:
    - name: FullAccess
      description: "Full system access"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowAll
            effect: allow
            actions: ["*"]
            resources: ["*"]

    - name: UserManagement
      description: "Full user CRUD"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowUserAll
            effect: allow
            actions: ["users:*"]
            resources: ["user:*"]

    - name: DomainManagement
      description: "Full domain management"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowDomainAll
            effect: allow
            actions: ["domains:*"]
            resources: ["domain:*"]

    - name: AliasManagement
      description: "Full alias management"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowAliasAll
            effect: allow
            actions: ["aliases:*"]
            resources: ["alias:*"]

    - name: ConfigReadOnly
      description: "Read-only config access"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowConfigRead
            effect: allow
            actions: ["config:read"]
            resources: ["config:*"]

    - name: ConfigManagement
      description: "Config read and update"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowConfigManage
            effect: allow
            actions: ["config:read", "config:update"]
            resources: ["config:*"]

    - name: QueueOperations
      description: "Full queue management"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowQueueAll
            effect: allow
            actions: ["queue:*"]
            resources: ["queue:*"]

    - name: FilterManagement
      description: "Full filter management"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowFilterAll
            effect: allow
            actions: ["filters:*"]
            resources: ["filter:*"]

    - name: RBACManagement
      description: "Full RBAC role and policy management"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowRBACAll
            effect: allow
            actions: ["roles:*", "policies:*"]
            resources: ["role:*", "policy:*"]

    - name: SystemView
      description: "System health and metrics view"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowSystemView
            effect: allow
            actions: ["system:health", "system:metrics"]
            resources: ["system:*"]

    - name: ReadOnly
      description: "Global read-only access including mail"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowGlobalRead
            effect: allow
            actions:
              - "users:read"
              - "users:list"
              - "domains:read"
              - "domains:list"
              - "aliases:read"
              - "aliases:list"
              - "config:read"
              - "queue:read"
              - "filters:read"
              - "system:health"
              - "mailbox:list"
              - "mail:read"
            resources: ["*"]

    - name: MailboxOwnerFull
      description: "Full access to own mailboxes"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowOwnMailboxAccess
            effect: allow
            actions: ["mail:read", "mail:send", "mail:manage"]
            resources: ["mailbox:${own_mailboxes}"]

    - name: ApiKeySelfManage
      description: "Self-service API key management"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowSelfApiKeys
            effect: allow
            actions: ["apikey:create", "apikey:revoke", "apikey:list"]
            resources: ["apikey:${user.id}:*"]

    - name: MailboxAdminFull
      description: "Full mailbox administration"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowMailboxAdmin
            effect: allow
            actions: ["mailbox:create", "mailbox:delete", "mailbox:update", "mailbox:list"]
            resources: ["mailbox:*"]

    - name: DomainMailAccess
      description: "Full mail and mailbox access (scoped by domain via UserRole.scope)"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowDomainMail
            effect: allow
            actions: ["mail:*", "mailbox:*"]
            resources: ["mailbox:*"]

    - name: MailReadOnly
      description: "Read-only mail and mailbox list access"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowMailRead
            effect: allow
            actions: ["mail:read", "mailbox:list"]
            resources: ["mailbox:*"]

    - name: ApiKeyAdminFull
      description: "Full API key management including other users"
      is_system: true
      document:
        version: "2025-01-01"
        statements:
          - sid: AllowApiKeyAdmin
            effect: allow
            actions: ["apikey:*"]
            resources: ["apikey:*"]

  roles:
    - name: super_admin
      description: "Full system administrator"
      is_system: true
      policies: [FullAccess]

    - name: domain_admin
      description: "Domain administrator (scope required)"
      is_system: true
      policies: [UserManagement, DomainManagement, AliasManagement, DomainMailAccess, SystemView]

    - name: operator
      description: "System operator"
      is_system: true
      policies: [ConfigManagement, QueueOperations, FilterManagement, MailReadOnly, SystemView]

    - name: auditor
      description: "Read-only auditor"
      is_system: true
      policies: [ReadOnly]

    - name: mailbox_user
      description: "Standard mail user (auto-assigned to all users)"
      is_system: true
      policies: [MailboxOwnerFull, ApiKeySelfManage]
```

### Admin Bootstrap Changes

Previous: `MAIL_ADMIN_EMAIL` → `User(role=admin)` created
Current: `MAIL_ADMIN_EMAIL` → `User` created + `UserRole(role=super_admin, scope=null)` assigned + `UserRole(role=mailbox_user, scope=null)` assigned + personal `Mailbox` auto-created

---

## Admin API Endpoints (RBAC Management)

### Role Management
| Method | Path | Required Action | Description |
|--------|------|-----------------|-------------|
| `GET` | `/roles` | `roles:list` | List roles |
| `GET` | `/roles/{id}` | `roles:read` | Role details (with attached policies) |
| `POST` | `/roles` | `roles:create` | Create custom role |
| `PATCH` | `/roles/{id}` | `roles:update` | Update role (description) |
| `DELETE` | `/roles/{id}` | `roles:delete` | Delete custom role (403 if is_system=true) |
| `POST` | `/roles/{id}/policies/{policy_id}` | `roles:update` | Attach policy to role |
| `DELETE` | `/roles/{id}/policies/{policy_id}` | `roles:update` | Detach policy from role |

### Policy Management
| Method | Path | Required Action | Description |
|--------|------|-----------------|-------------|
| `GET` | `/policies` | `policies:list` | List policies |
| `GET` | `/policies/{id}` | `policies:read` | Policy details (with document) |
| `POST` | `/policies` | `policies:create` | Create custom policy |
| `PUT` | `/policies/{id}` | `policies:update` | Update policy document (403 if is_system=true) |
| `DELETE` | `/policies/{id}` | `policies:delete` | Delete custom policy |

### User Role Assignment
| Method | Path | Required Action | Description |
|--------|------|-----------------|-------------|
| `GET` | `/users/{id}/roles` | `roles:read` | User's role list (with scope) |
| `POST` | `/users/{id}/roles` | `roles:assign` | Assign role to user (with optional scope) |
| `DELETE` | `/users/{id}/roles/{role_id}` | `roles:assign` | Unassign role from user |

### Mailbox Management
| Method | Path | Required Action | Description |
|--------|------|-----------------|-------------|
| `GET` | `/mailboxes` | `mailbox:list` | List all mailboxes |
| `GET` | `/mailboxes/{id}` | `mailbox:list` | Mailbox details |
| `POST` | `/mailboxes` | `mailbox:create` | Create a new mailbox |
| `PATCH` | `/mailboxes/{id}` | `mailbox:update` | Update mailbox settings |
| `DELETE` | `/mailboxes/{id}` | `mailbox:delete` | Delete a mailbox |

### Permission Simulation (Debugging)
| Method | Path | Required Action | Description |
|--------|------|-----------------|-------------|
| `POST` | `/rbac/simulate` | `roles:read` | Simulate action+resource evaluation for a user |
| `GET` | `/rbac/effective-permissions/{user_id}` | `roles:read` | List all effective permissions for a user (expanded from all roles/policies/scopes) |

Request:
```json
{
  "user_id": "uuid",
  "action": "mail:send",
  "resource": "mailbox:info@example.com"
}
```
Response:
```json
{
  "allowed": true,
  "reason": "explicit_allow",
  "matched_statement": {
    "policy": "MailboxOwnerFull",
    "sid": "AllowOwnMailboxAccess",
    "effect": "allow"
  },
  "resolved_resources": ["mailbox:info@example.com"],
  "scope_applied": null
}
```

---

## Dashboard Pages (Phase 8A Additions)

### RBAC Management Page
- [ ] `apps/dashboard/src/pages/Roles.tsx`
  - Role list (system/custom distinction, active status)
  - Role details: attached policies, assigned user count
  - Custom role create/update/delete
  - Attach/detach policies to roles

- [ ] `apps/dashboard/src/pages/Policies.tsx`
  - Policy list (system/custom distinction)
  - Policy details: JSON document viewer/editor
  - Custom policy creation: guided UI (select actions → enter resources → select effect)
  - Direct JSON editing mode (advanced users)

- [ ] Users page extension (`pages/Users.tsx`)
  - Role tab in user detail view
  - Role assign/unassign UI
  - Scope input UI (domain selection + mailbox selection)

- [ ] Mailbox management page (`pages/Mailboxes.tsx`)
  - Mailbox list (personal/shared/system, quota usage)
  - Create shared/system mailbox
  - Update quota, type, active status
  - View access grants (which users/roles have access)

- [ ] API Key management in user profile
  - List API keys (name, prefix, protocols, last used, expiry)
  - Create new API key (show raw key once)
  - Revoke API key

- [ ] Permission simulator UI
  - Select user → action dropdown → resource input → "Simulate" button
  - Result: allowed/denied + matched policy/role display

---

## Implementation Phase Mapping

| Step | Phase | Content |
|------|-------|---------|
| 1 | Phase 1 (Foundation) | RBAC model definitions (Role, Policy, RolePolicy, UserRole, ApiKey) + migrations |
| 2 | Phase 2B (Auth Core) | PolicyEvaluator implementation + built-in role/policy seeding |
| 3 | MVP (Dashboard) | Apply RBAC middleware to Admin API (built-in roles only) |
| 4 | Phase 4 (Client Access) | SMTP/IMAP RBAC integration (mail:send, mail:read, mail:manage checks) |
| 5 | Phase 5A (OIDC) | Auto-assign default role on OIDC login (configurable) |
| 6 | Phase 5C (RBAC Engine) | Full PolicyEvaluator with scope, variables, caching |
| 7 | Phase 8B (Admin API) | RBAC management API (role/policy CRUD, user assignment, API key admin) |
| 8 | Phase 8A (Dashboard) | RBAC management pages (roles/policies/mailboxes UI) |

### RBAC in the MVP

During the MVP phase:
- Only built-in roles/policies are used (no custom creation UI)
- Bootstrap admin gets `super_admin` + `mailbox_user` roles auto-assigned
- All new users get `mailbox_user` role auto-assigned
- Admin API middleware: check JWT `roles` array → empty means 403 for Admin API
- Fine-grained permission checks come in Phase 5C/8 (MVP only checks role presence)
- SMTP/IMAP RBAC checks are deferred to Phase 4 (MVP allows authenticated users full mail access)

---

## Tests

### Unit Tests
| ID | Target | Verification |
|----|--------|-------------|
| RBAC-T01 | `matches()` | Wildcard: `*` → matches everything |
| RBAC-T02 | `matches()` | `users:*` → matches `users:create`, does not match `domains:read` |
| RBAC-T03 | `matches()` | `config:server:*` → matches `config:server:mode` |
| RBAC-T04 | `matches()` | Exact match: `users:read` → matches `users:read`, does not match `users:create` |
| RBAC-T05 | `matches()` | Domain-scoped: `mailbox:*@example.com` → matches `mailbox:info@example.com` |
| RBAC-T06 | `matches()` | Domain-scoped: `mailbox:*@example.com` → does not match `mailbox:info@other.com` |
| RBAC-T07 | `evaluate()` | Single allow → permitted |
| RBAC-T08 | `evaluate()` | Single deny → denied |
| RBAC-T09 | `evaluate()` | Allow + deny coexist → deny wins |
| RBAC-T10 | `evaluate()` | No match → implicit deny |
| RBAC-T11 | `evaluate()` | Multiple roles: role A deny + role B allow → deny wins |
| RBAC-T12 | `evaluate()` | Inactive policy → ignored |
| RBAC-T13 | `evaluate()` | Inactive role → ignored |
| RBAC-T14 | `scope_matches()` | scope=null → always passes |
| RBAC-T15 | `scope_matches()` | scope.domains=["a.com"] + resource domain="a.com" → passes |
| RBAC-T16 | `scope_matches()` | scope.domains=["a.com"] + resource domain="b.com" → denied |
| RBAC-T17 | `scope_matches()` | scope.domains=["a.com"] + resource with no domain (e.g. `user:<uuid>`) → denied (fail-closed) |
| RBAC-T18 | `scope_matches()` | scope.mailboxes=["info@a.com"] + resource="mailbox:info@a.com" → passes |
| RBAC-T19 | `scope_matches()` | scope.mailboxes=["info@a.com"] + resource="mailbox:other@a.com" → denied |
| RBAC-T20 | `evaluate()` | Deny in out-of-scope role still blocks (deny ignores scope) |
| RBAC-T21 | `resolve_variables()` | `${own_mailboxes}` resolved to user's personal mailbox addresses |
| RBAC-T22 | `resolve_variables()` | `${user.id}` resolved to user's UUID |
| RBAC-T23 | `resolve_variables()` | `${user.primary_email}` resolved to user's primary email |
| RBAC-T24 | `resolve_variables()` | Unrecognized `${foo}` treated as literal string + warning logged |
| RBAC-T25 | Policy parsing | Valid JSON → Policy created |
| RBAC-T26 | Policy parsing | Invalid effect → error |
| RBAC-T27 | Policy parsing | Empty actions array → error |
| RBAC-T28 | Policy parsing | Unknown action → warning (still allowed — extensibility) |

### Mail/Mailbox Unit Tests
| ID | Target | Verification |
|----|--------|-------------|
| RBAC-T29 | `evaluate()` | mailbox_user: `mail:send` on own mailbox → allowed |
| RBAC-T30 | `evaluate()` | mailbox_user: `mail:send` on other user's mailbox → denied |
| RBAC-T31 | `evaluate()` | mailbox_user: `mail:read` on own mailbox → allowed |
| RBAC-T32 | `evaluate()` | mailbox_user: `mailbox:create` → denied (not in policy) |
| RBAC-T33 | `evaluate()` | domain_admin(scope=a.com): `mail:read` on `mailbox:info@a.com` → allowed |
| RBAC-T34 | `evaluate()` | domain_admin(scope=a.com): `mail:read` on `mailbox:info@b.com` → denied (out of scope) |
| RBAC-T35 | `evaluate()` | domain_admin(scope=a.com): `users:create` on `user:<uuid>` (no domain) → denied (fail-closed) |
| RBAC-T36 | `evaluate()` | operator: `mail:read` on any mailbox → allowed |
| RBAC-T37 | `evaluate()` | operator: `mail:send` on any mailbox → denied |
| RBAC-T38 | `evaluate()` | Shared mailbox: user with custom policy granting access → allowed |
| RBAC-T39 | `evaluate()` | Shared mailbox: user without custom policy → denied |

### API Key Unit Tests
| ID | Target | Verification |
|----|--------|-------------|
| RBAC-T40 | API key auth | Valid key (ms_ prefix) → authentication succeeds |
| RBAC-T41 | API key auth | Invalid key → authentication fails |
| RBAC-T42 | API key auth | Expired key → authentication fails |
| RBAC-T43 | API key auth | Inactive key (is_active=false) → authentication fails |
| RBAC-T44 | API key auth | Key with allowed_protocols=["imap"] used for SMTP → rejected |
| RBAC-T45 | API key auth | Key with allowed_protocols=["smtp"] used for SMTP → accepted |
| RBAC-T46 | API key auth | After key auth → RBAC evaluation still applies |
| RBAC-T47 | API key mgmt | Create key → returns raw key once, stores hash |
| RBAC-T48 | API key mgmt | Revoke key → sets is_active=false |
| RBAC-T49 | API key mgmt | List keys → shows prefix, name, protocols, last_used (not raw key) |

### Integration Tests
| ID | Target | Verification |
|----|--------|-------------|
| RBAC-T50 | API | super_admin: all endpoints accessible |
| RBAC-T51 | API | auditor: GET succeeds, PUT/POST/DELETE → 403 |
| RBAC-T52 | API | operator: config change allowed, user creation → 403 |
| RBAC-T53 | API | domain_admin(scope=a.com): manage a.com users OK, b.com users → 403 |
| RBAC-T54 | API | domain_admin(scope=a.com): cannot assign roles with broader scope → 403 |
| RBAC-T55 | API | No roles: all Admin API → 403 |
| RBAC-T56 | API | No admin roles (only mailbox_user): /auth/me (self-manage) → 200, Admin API → 403 |
| RBAC-T57 | API | Custom role creation → assign to user → verify permissions |
| RBAC-T58 | API | System role deletion attempt → 403 |
| RBAC-T59 | API | /rbac/simulate → accurate evaluation result |
| RBAC-T60 | Cache | Policy change → Redis cache invalidated → next request reflects change |
| RBAC-T61 | Seed | Empty DB → built-in roles/policies seeded correctly |
| RBAC-T62 | Bootstrap | Admin bootstrap → super_admin + mailbox_user roles auto-assigned |

### SMTP/IMAP Integration Tests
| ID | Target | Verification |
|----|--------|-------------|
| RBAC-T63 | SMTP | User sends from own mailbox (password auth) → 250 OK |
| RBAC-T64 | SMTP | User sends from own mailbox (API key auth) → 250 OK |
| RBAC-T65 | SMTP | User sends from other's mailbox → 550 rejected |
| RBAC-T66 | SMTP | domain_admin sends from any mailbox in scoped domain → 250 OK |
| RBAC-T67 | SMTP | API key with allowed_protocols=["imap"] used for SMTP → 535 rejected |
| RBAC-T68 | IMAP | User SELECTs own mailbox (password auth) → OK |
| RBAC-T69 | IMAP | User SELECTs own mailbox (API key auth) → OK |
| RBAC-T70 | IMAP | User SELECTs other's mailbox → NO |
| RBAC-T71 | IMAP | User with shared mailbox access → SELECT OK |
| RBAC-T72 | IMAP | LIST returns only authorized mailboxes |
| RBAC-T73 | IMAP | STORE/EXPUNGE on own mailbox → OK |
| RBAC-T74 | IMAP | STORE/EXPUNGE on other's mailbox → NO |
| RBAC-T75 | IMAP | API key with allowed_protocols=["smtp"] used for IMAP → NO |
