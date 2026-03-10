# Phase 1 — Foundation & Infrastructure

> **Deliverable:** `docker compose up` → PostgreSQL + Redis + Kafka + empty service containers are running.
> **Estimated Duration:** 1 week
> **Prerequisites:** None (initial phase)
> **Parallel Tracks:** None (foundation for all subsequent phases)

---

## Tasks

### F1-01: uv Workspace Root Setup
- [ ] `pyproject.toml` — define workspace members, dev dependencies, ruff/mypy/pytest config
- [ ] `.python-version` — pin Python 3.12
- [ ] Verify lock file generation with `uv sync`

### F1-02: libs/mail-common Package Skeleton
- [ ] `libs/mail-common/pyproject.toml`
  ```
  dependencies: sqlalchemy[asyncio], asyncpg, alembic, aiokafka>=0.11, redis,
               pydantic, pydantic-settings, pyyaml, argon2-cffi
  ```
- [ ] `libs/mail-common/src/mail_common/__init__.py`
- [ ] `libs/mail-common/src/mail_common/config.py`
  - `BaseConfig` class based on `pydantic-settings` (infra settings only: DB URL, Kafka address, JWT secret, etc. — environment variables)
  - DB-based config loading: query `ServerConfig` table by namespace/key
  - `load_config(namespace) → dict` — load settings from DB
  - `seed_config(path)` — seed from `config.seed.yaml` when DB is empty
  - Environment variable override (`MAIL_` prefix) — infra level only
  - Per-service config inheritance: `SmtpConfig(BaseConfig)`, `ImapConfig(BaseConfig)`, etc.
- [ ] `libs/mail-common/src/mail_common/exceptions.py`
  - `MailServerError(Exception)` — top-level
  - `AuthenticationError`, `AuthorizationError`
  - `RecipientNotFoundError`, `DomainNotFoundError`
  - `StorageError`, `MessageTooLargeError`
  - `ProtocolError` (shared by SMTP/IMAP)

### F1-03: SQLAlchemy Model Definitions
- [ ] `models/base.py` — DeclarativeBase + TimestampMixin (created_at, updated_at)

  **FK ON DELETE behavior (must be explicit on all foreign keys):**

  | FK | ON DELETE | Rationale |
  |----|----------|-----------|
  | `EmailAlias.mailbox_id → Mailbox` | CASCADE | Alias is meaningless without its mailbox |
  | `AuthProviderLink.user_id → User` | CASCADE | Provider link is meaningless without user |
  | `Mailbox.domain_id → Domain` | RESTRICT | Cannot delete domain with active mailboxes |
  | `Mailbox.owner_id → User` | SET NULL | Shared mailboxes survive user deletion |
  | `ApiKey.user_id → User` | CASCADE | Keys are meaningless without user |
  | `UserRole.user_id → User` | CASCADE | Role assignments removed with user |
  | `UserRole.role_id → Role` | CASCADE | Assignments removed when role deleted |
  | `UserRole.granted_by → User` | SET NULL | Audit trail preserved even if granter deleted |
  | `RolePolicy.role_id → Role` | CASCADE | Policy attachment removed with role |
  | `RolePolicy.policy_id → Policy` | CASCADE | Policy attachment removed with policy |
  | `ImapFolder.mailbox_id → Mailbox` | CASCADE | Folders removed with mailbox |
  | `ImapFolderMessage.folder_id → ImapFolder` | CASCADE | Messages removed with folder |
  | `ImapFolderMessage.message_id → Message` | CASCADE | Link removed with message |
  | `OutboundMessage.message_id → Message` | CASCADE | Queue entry removed with message |
  | `Domain.catch_all_mailbox_id → Mailbox` | SET NULL | Domain survives catch-all mailbox deletion |
  | `ConfigHistory.config_id → ServerConfig` | CASCADE | History removed with config entry |
  | `ConfigHistory.changed_by → User` | SET NULL | Audit trail preserved |

- [ ] `models/user.py`
  - `User`: id(UUID), username(unique), primary_email(unique, immutable), display_name, password_hash, status, preferred_language(str, default="en", allowed: "ko"|"en")
    - **No `role` field** — permissions managed via RBAC (UserRole → Role → Policy)
  - `EmailAlias`: id, mailbox_id(FK→Mailbox), alias_address(unique), is_active
  - `AuthProviderLink`: id, user_id(FK), provider_type, provider_name(default='local'), provider_user_id, metadata_json
    - unique constraint: (provider_type, provider_name, provider_user_id)
- [ ] `models/mailbox.py` — **Mailbox model (NEW)**
  - `Mailbox`: id(UUID pk), address(str unique, e.g. "info@example.com"), domain_id(FK→Domain), owner_id(FK→User, nullable — shared mailboxes have no owner), type(Enum: personal|shared|system), quota_bytes(int, default 0 = unlimited), used_bytes(int, default 0), max_aliases(int, default 0 = server default), is_active(bool, default true), created_at, updated_at
  - When a User is created with `primary_email` → auto-create a personal Mailbox with `address=primary_email`, `owner_id=user.id`, `type=personal`
  - `EmailAlias.mailbox_id` → Mailbox (replaces the old `EmailAlias.user_id` → User relationship)
- [ ] `models/apikey.py` — **ApiKey model (NEW)**
  - `ApiKey`: id(UUID pk), user_id(FK→User), name(str, human label), key_prefix(str, first 8 chars for display), hashed_key(str, Argon2id), allowed_protocols(list[str], default ["smtp","imap"]), expires_at(datetime|None), last_used_at(datetime|None), is_active(bool, default true), created_at
  - API key format: `ms_<random 32 chars>`
  - On creation: hash the full key with Argon2id, store hash + first 8 chars as `key_prefix`
  - Verification: compare supplied key against `hashed_key`
- [ ] `models/rbac.py` — **AWS IAM-like RBAC** (see `.plan/complete/rbac-system.md` for details)
  - `Role`: id(UUID), name(unique), description, is_system(bool), is_active(bool), created_at, updated_at
  - `Policy`: id(UUID), name(unique), description, document(JSON — statements array), is_system(bool), is_active(bool), created_at, updated_at
  - `RolePolicy`: role_id(FK), policy_id(FK) — M:N, PK: (role_id, policy_id)
  - `UserRole`: id(UUID), user_id(FK→User), role_id(FK→Role), scope(JSON nullable), granted_by(FK→User nullable), granted_at
    - unique constraint: (user_id, role_id, scope)
    - scope example: `{"domains": ["example.com"]}` — restricts access to specific domains
- [ ] `models/message.py`
  - `Message`: id(UUID), sender, recipients(JSON), subject, raw(BLOB), size, direction, status, spam_score, spam_action
  - `ImapFolder`: id, mailbox_id(FK→Mailbox), name, uid_validity, uid_next, message_count, recent_count
  - `ImapFolderMessage`: id, folder_id(FK→ImapFolder), message_id(FK→Message), uid, flags(JSON), internal_date
- [ ] `models/config.py`
  - `ServerConfig`: id(UUID), namespace(str), key(str), value(JSON), updated_at, updated_by(FK nullable)
  - unique constraint: (namespace, key)
  - `ConfigHistory`: id(UUID), config_id(FK), old_value(JSON), new_value(JSON), changed_by(FK nullable), changed_at
    - Used for audit logging in Phase 8B. Phase 1 defines the model only; actual recording logic is implemented in Phase 8B
- [ ] `models/domain.py`
  - `Domain`: id, name(unique), is_active, catch_all_mailbox_id(FK→Mailbox nullable), mx_verified, spf_verified, dkim_verified, dmarc_verified
- [ ] `models/queue.py`
  - `OutboundMessage`: id, message_id(FK), sender, recipient, status(pending/sending/sent/failed/deferred), retry_count, next_retry_at, last_error, created_at

  **Database indexes (beyond unique constraints):**

  | Table | Index | Columns | Purpose |
  |-------|-------|---------|---------|
  | `user_roles` | `ix_user_roles_user_id` | `user_id` | RBAC hot path: load all roles for a user |
  | `user_roles` | `ix_user_roles_role_id` | `role_id` | Find all users with a given role |
  | `role_policies` | `ix_role_policies_role_id` | `role_id` | Load all policies for a role |
  | `role_policies` | `ix_role_policies_policy_id` | `policy_id` | Find all roles using a policy |
  | `api_keys` | `ix_api_keys_user_id` | `user_id` | Load all keys for a user during auth |
  | `api_keys` | `ix_api_keys_prefix` | `key_prefix` | Quick lookup by prefix for display |
  | `email_aliases` | `ix_email_aliases_mailbox_id` | `mailbox_id` | Load all aliases for a mailbox |
  | `mailboxes` | `ix_mailboxes_domain_id` | `domain_id` | List mailboxes per domain |
  | `mailboxes` | `ix_mailboxes_owner_id` | `owner_id` | List mailboxes per user |
  | `imap_folders` | `ix_imap_folders_mailbox_id` | `mailbox_id` | List folders per mailbox |
  | `imap_folder_messages` | `ix_ifm_folder_uid` | `folder_id, uid` | IMAP FETCH by UID (hot path) |
  | `imap_folder_messages` | `ix_ifm_folder_flags` | `folder_id` (+ partial on flags) | IMAP SEARCH by flags |
  | `messages` | `ix_messages_direction_status` | `direction, status` | Queue processing queries |
  | `outbound_messages` | `ix_outbound_status_retry` | `status, next_retry_at` | Queue worker polling |
  | `server_config` | `ix_server_config_ns_key` | `namespace, key` | Config lookup (also covered by UQ) |
  | `auth_provider_links` | `ix_apl_user_id` | `user_id` | Load providers for a user |

### F1-04: Pydantic Schema Definitions
- [ ] `schemas/user.py`
  - `UserCreate`, `UserResponse`, `UserUpdate`
    - `UserCreate` includes `preferred_language` (optional, default "en")
    - `UserResponse` includes `preferred_language`
  - `AliasCreate`, `AliasResponse`
    - `AliasCreate` includes `mailbox_id` (FK→Mailbox)
    - `AliasResponse` includes `mailbox_id` and mailbox address
  - `AuthProviderInfo`
- [ ] `schemas/mailbox.py` — **NEW**
  - `MailboxCreate` — address, domain_id, owner_id(nullable), type(personal|shared|system), quota_bytes
  - `MailboxResponse` — id, address, domain_id, owner_id, type, quota_bytes, used_bytes, is_active, created_at, updated_at
  - `MailboxUpdate` — quota_bytes, is_active
- [ ] `schemas/apikey.py` — **NEW**
  - `ApiKeyCreate` — name, allowed_protocols(optional, default ["smtp","imap"]), expires_at(optional)
  - `ApiKeyResponse` — id, name, key_prefix, allowed_protocols, expires_at, last_used_at, is_active, created_at
  - `ApiKeyCreateResponse` — extends ApiKeyResponse + `key` (the full plaintext key, returned only on creation)
- [ ] `schemas/message.py`
  - `MessageEnvelope` — envelope info extracted from SMTP session
  - `DeliveryResult` — delivery result
  - `FilterResult` — filter verdict
- [ ] `schemas/domain.py`
  - `DomainCreate`, `DomainResponse`, `DnsVerificationResult`
- [ ] `schemas/config.py`
  - `ServerConfigCreate` — namespace, key, value (for creating config via Admin API)
  - `ServerConfigUpdate` — value (for updating config value)
  - `ServerConfigResponse` — id, namespace, key, value, updated_at, updated_by
  - `ConfigNamespaceResponse` — key-value list per namespace (response for GET /config/{namespace})
- [ ] `schemas/rbac.py`
  - `RoleCreate`, `RoleResponse`, `RoleUpdate` — role CRUD
  - `PolicyCreate`, `PolicyResponse`, `PolicyUpdate` — policy CRUD
  - `PolicyDocument` — version, statements[] (Pydantic model for JSON structure validation)
  - `PolicyStatement` — sid?, effect(allow|deny), actions[], resources[]
  - `UserRoleAssign` — role_id, scope? (request to assign a role to a user)
  - `UserRoleResponse` — role_id, role_name, scope, granted_by, granted_at
  - `RbacSimulateRequest` — user_id, action, resource
  - `RbacSimulateResponse` — allowed, reason, matched_statement?, matched_policy?, matched_role?

### F1-05: DB Connection Factory
- [ ] `database.py`
  - `create_async_engine()` — async engine based on asyncpg
  - `async_session_factory()` — `async_sessionmaker`
  - `get_session()` — dependency injection helper for FastAPI / services
  - Connection pool settings: pool_size, max_overflow, pool_timeout

### F1-06: Kafka + Redis Utilities
- [ ] `kafka.py`
  - `create_producer()` — create `aiokafka.AIOKafkaProducer` (JSON serializer)
  - `create_consumer(topic, group)` — create `aiokafka.AIOKafkaConsumer` (consumer group)
  - `publish(topic, key, data)` — publish message to Kafka topic with partition key
  - `consume(topic, group)` — consume messages from Kafka topic (async generator)

  **Kafka topic configuration:**

  | Topic | Partitions | Retention | Key (partition strategy) | Consumer Group |
  |-------|-----------|-----------|------------------------|----------------|
  | `mail.inbound` | 8 | 7 days | recipient domain | `filter-group` |
  | `mail.filtered` | 8 | 7 days | mailbox address | (audit/replay only — see note) |
  | `mail.outbound` | 8 | 7 days | recipient domain | `outbound-group` |
  | `mail.bounce` | 4 | 14 days | original sender | `bounce-group` |
  | `config.changes` | 1 | 3 days | namespace | (see note below) |

  > **config.changes consumer pattern:** Each service instance must receive ALL config
  > change events (broadcast), not compete for them. Use a **unique consumer group per
  > service instance** (e.g., `config-smtp-inbound-{instance_id}`) so Kafka delivers
  > every message to every consumer. Alternatively, use a single partition (partition=1)
  > with unique group IDs.

  > **mail.filtered note:** The filter service stores delivered mail directly to PostgreSQL
  > (Phase 3B-02) — there is no separate delivery worker service. The `mail.filtered` topic
  > is published for **audit logging and replay** purposes only. No consumer group is
  > pre-assigned; consumers can be added later for monitoring or reprocessing.

  **Message schemas (all topics use JSON serialization):**

  ```python
  # mail.inbound / mail.outbound
  class MailMessage(TypedDict):
      message_id: str          # UUID
      sender: str              # envelope sender (MAIL FROM)
      recipients: list[dict]   # envelope recipients, each: {"address": str, "mailbox_id": str, "folder": str}
      raw: str                 # base64-encoded raw message
      size: int                # message size in bytes
      sender_ip: str           # connecting client IP
      helo_domain: str         # HELO/EHLO domain
      received_at: str         # ISO 8601 timestamp
      authenticated_user: str | None  # user_id if authenticated, None for port 25

  # mail.filtered
  class FilteredMessage(TypedDict):
      message_id: str
      mailbox_id: str          # target mailbox UUID
      folder: str              # "INBOX" or "Junk"
      spam_score: float
      spam_action: str         # "accept" | "quarantine" | "reject"
      filter_results: list[dict]  # per-filter results

  # mail.bounce
  class BounceMessage(TypedDict):
      original_message_id: str
      bounce_type: str         # "hard" | "soft" | "delayed"
      recipient: str
      error_code: str          # e.g. "550"
      error_message: str
      bounced_at: str          # ISO 8601

  # config.changes
  class ConfigChange(TypedDict):
      namespace: str
      key: str
      value: Any               # new value (JSON-serializable)
      old_value: Any | None    # previous value
      changed_by: str          # user UUID
      timestamp: str           # ISO 8601
  ```

- [ ] `redis.py`
  - `create_redis_pool()` — `redis.asyncio` connection pool
  - `cache_get(key)` / `cache_set(key, value, ttl)` — cache wrappers
  - `pubsub_publish(channel, data)` — Pub/Sub wrapper
  - `pubsub_subscribe(channel)` — Pub/Sub subscription wrapper

### F1-06b: config.changes Hot-Reload Pattern (shared)
- [ ] `libs/mail-common/src/mail_common/config_watcher.py`
  - Common pattern for consuming Kafka `config.changes` topic to apply config changes in real time
  - **Producer side (api service):**
    - `PUT /config/{namespace}/{key}` → update DB then publish event to Kafka
    - Event format: `{ "namespace": "filter", "key": "spam_threshold", "value": 5.0, "changed_by": "admin-uuid", "timestamp": "..." }`
  - **Consumer side (all services, shared):**
    - `ConfigWatcher` class: background asyncio task consuming `config.changes` topic
    - On service start: `await config_watcher.start()` → begin listening for change events
    - Callback pattern: `config_watcher.on_change("filter", callback)` — register handler per namespace
    - Each service filters and processes only the namespaces it cares about
  - **Usage examples:**
    - smtp-inbound: `server.max_message_size` change → apply immediately
    - filter: `filter.spam_threshold` change → apply to pipeline immediately
    - auth: `auth.oidc_providers` change → refresh OIDC provider list
  - **Implementation timing:** skeleton defined in Phase 1, actual wiring done in each service's implementation phase
  - **Error handling:** if Kafka connection fails, retain last loaded config (fail-safe)

### F1-07: Alembic Migration Setup
- [ ] `libs/mail-common/alembic.ini`
- [ ] `libs/mail-common/alembic/env.py` — async migration support
- [ ] Initial migration: create all tables (including Mailbox, ApiKey)
- [ ] Verify schema with `alembic upgrade head`

### F1-08: Service Dockerfile Template
- [ ] Multi-stage build (builder → runtime)
  - builder: install dependencies with uv
  - runtime: python:3.12-slim + non-privileged user
- [ ] Per-service Dockerfile (initially an empty server that only responds to health checks)
  - `services/smtp-inbound/Dockerfile`
  - `services/smtp-outbound/Dockerfile`
  - `services/imap/Dockerfile`
  - `services/auth/Dockerfile`
  - `services/filter/Dockerfile`
  - `services/api/Dockerfile`

### F1-09: docker-compose.yml
- [ ] Infrastructure services: PostgreSQL 16, Redis 7, Kafka (bitnami/kafka, KRaft mode — no ZooKeeper)
  - Kafka env vars: `KAFKA_CFG_NODE_ID`, `KAFKA_CFG_PROCESS_ROLES=broker,controller`, `KAFKA_CFG_CONTROLLER_QUORUM_VOTERS`, `KAFKA_KRAFT_CLUSTER_ID`
  - Kafka topic auto-creation: `mail.inbound`, `mail.filtered`, `mail.outbound`, `mail.bounce`, `config.changes`
- [ ] App services: smtp-inbound, smtp-outbound, imap, auth, filter, api, dashboard
- [ ] Network: `mail-internal` (inter-service), port exposure (25, 587, 465, 993, 8080, 3000)
- [ ] Volumes: postgres-data, redis-data, kafka-data, certs
- [ ] Health checks: defined per service
- [ ] `docker-compose.dev.yml` — development override (port exposure, hot reload, debug logging)

### F1-10: config.seed.yaml Reference Documentation
- [ ] `config.seed.yaml` already defined in F1-12 — this section provides a commented
  reference example showing all available seed data fields.
  **Note:** This is NOT a runtime config file. All runtime configuration is managed via
  DB + Dashboard. The seed file is only used for initial DB population when empty.
  - server, tls, domains, users, storage, relay, filter, auth providers, logging

### F1-11: Shared Logging
- [ ] `libs/mail-common/src/mail_common/logging.py`
  - JSON structured logging (for Docker log collection)
  - Fields: service name, session ID, correlation ID
  - Log level configurable via config

### F1-12: config.seed.yaml + RBAC Seed Data
- [ ] `config.seed.yaml` — initial seed data when DB is empty
  - Default server settings (mode: both, max_message_size, log level, etc.)
  - Default filter settings (spam_threshold, quarantine_threshold, per-filter weights)
  - Default auth provider settings (Local enabled)
  - Parsed by `config.py`'s `seed_config()` → INSERT into `ServerConfig` table
- [ ] RBAC seed data (in `config.seed.yaml` under `rbac:` section or via Alembic migration)
  - **Built-in Policies (14):**
    - FullAccess, UserManagement, DomainManagement, AliasManagement, ConfigReadOnly, ConfigManagement, QueueOperations, FilterManagement, RBACManagement, SystemView, ReadOnly
    - MailboxOwnerFull — allow `mail:read`, `mail:send`, `mail:manage` on `mailbox:${own_mailboxes}` (resolved dynamically to user's personal mailbox addresses)
    - ApiKeySelfManage — allow `apikey:create`, `apikey:revoke`, `apikey:list` on `apikey:${user.id}:*` (resolved dynamically to user's UUID)
    - MailboxAdminFull — allow `mailbox:create`, `mailbox:delete`, `mailbox:update`, `mailbox:list` on `mailbox:*`
  - **Built-in Roles (5):**
    - `super_admin` — policies: [FullAccess]
    - `domain_admin` — policies: [UserManagement, DomainManagement, AliasManagement, MailboxAdminFull, SystemView] + scoped `mail:*` and `mailbox:*` on `mailbox:*@<domain>`
    - `operator` — policies: [ConfigManagement, QueueOperations, FilterManagement, SystemView] + `mail:read`, `mailbox:list` on `mailbox:*`
    - `auditor` — policies: [ReadOnly] + `mail:read` on `mailbox:*`
    - `mailbox_user` — **NEW**, auto-assigned to all users; policies: [MailboxOwnerFull, ApiKeySelfManage]
  - All marked `is_system=true` (cannot be deleted or modified)
  - See `.plan/complete/rbac-system.md` for detailed definitions
- [ ] New RBAC action categories (added to action catalog):
  - **Mail operations (end-user):** `mail:read`, `mail:send`, `mail:manage`, `mail:delegate`
  - **Mailbox admin:** `mailbox:create`, `mailbox:delete`, `mailbox:update`, `mailbox:list`
  - **API key management:** `apikey:create`, `apikey:revoke`, `apikey:list`, `apikey:admin`
- [ ] New resource patterns:
  - `mailbox:<address>` — specific mailbox (e.g. `mailbox:info@example.com`)
  - `mailbox:*` — all mailboxes
  - `mailbox:*@<domain>` — all mailboxes under a domain
  - `apikey:<id>` — specific API key
  - `apikey:${user.id}:*` — user's own API keys (resolved dynamically to user's UUID)

### F1-13: Initial Admin User Bootstrap
- [ ] **Problem:** dashboard login is impossible when DB is empty — a first admin account is needed
- [ ] **Solutions (2 supported):**
  1. **Environment variable-based (recommended, automation-friendly):**
     - Set `MAIL_ADMIN_EMAIL`, `MAIL_ADMIN_PASSWORD` environment variables
     - On auth service startup, if `users` table is empty → auto-create admin user
     - `status=active`, password hashed with Argon2id
     - **RBAC:** auto-assign `UserRole(role=super_admin, scope=null)` + `UserRole(role=mailbox_user)`
     - Auto-create personal Mailbox for the admin user
     - Idempotent: skip if users already exist
  2. **CLI command (manual, for debugging):**
     - `docker compose exec auth python -m mail_auth create-admin --email admin@domain.com --password ...`
     - Interactive mode: prompt for password if not provided
- [ ] Do **not** include admin user seed data in `config.seed.yaml` (to avoid plaintext password exposure)
- [ ] Both methods must be included in `.plan/complete/docker-deploy.md` deployment checklist

---

## Tests

### Unit Tests
| ID | Target | Verification |
|----|--------|-------------|
| F1-T01 | `config.py` | DB-based config loading, env var override, seed logic, missing required value error |
| F1-T02 | `models/*.py` | Model instance creation, field defaults, constraints |
| F1-T02b | `models/rbac.py` | Role, Policy, RolePolicy, UserRole model creation, is_system flag, unique constraints |
| F1-T02c | `models/mailbox.py` | Mailbox model creation, type enum validation, default quota_bytes=0, address uniqueness |
| F1-T02d | `models/apikey.py` | ApiKey model creation, key_prefix length=8, hashed_key is non-empty, allowed_protocols default |
| F1-T03 | `schemas/*.py` | Pydantic validation (valid/invalid data) |
| F1-T03b | `schemas/rbac.py` | PolicyDocument/PolicyStatement validation: valid JSON, invalid effect → error, empty actions → error |
| F1-T03c | `schemas/mailbox.py` | MailboxCreate validation: valid address format, type enum, quota_bytes >= 0 |
| F1-T03d | `schemas/apikey.py` | ApiKeyCreate validation: name required, allowed_protocols list, expires_at optional |
| F1-T04 | `exceptions.py` | Exception hierarchy, message formatting |
| F1-T05 | `kafka.py` | producer/consumer helpers (mock Kafka) |
| F1-T05b | `redis.py` | cache/pubsub helpers (mock Redis) |
| F1-T06 | `logging.py` | JSON output format, field presence |

### Integration Tests
| ID | Target | Verification |
|----|--------|-------------|
| F1-T07 | `database.py` | testcontainers PostgreSQL connection, session create/release |
| F1-T08 | `redis.py` | testcontainers Redis connection, cache get/set, pubsub |
| F1-T08b | `kafka.py` | testcontainers Kafka connection, topic publish/consume |
| F1-T09 | Alembic | Migration upgrade/downgrade, schema consistency (including RBAC + Mailbox + ApiKey tables) |
| F1-T09b | RBAC seed | After migration: 5 built-in Roles + 14 built-in Policies exist, all is_system=true |
| F1-T09c | Mailbox auto-create | User creation triggers personal Mailbox creation with matching address and owner_id |
| F1-T10 | Docker | `docker compose up` → all containers healthy |

---

## Acceptance Criteria

- [ ] `uv sync` succeeds, all workspace members resolved
- [ ] `docker compose up -d` → all services reach `healthy` status
- [ ] `alembic upgrade head` → all tables created (verify with `\dt`) — including RBAC tables (roles, policies, role_policies, user_roles), Mailbox table (mailboxes), ApiKey table (api_keys)
- [ ] `pytest -m unit tests/unit/test_common/` → all pass
- [ ] `pytest -m integration tests/integration/` → PostgreSQL/Redis/Kafka tests pass
