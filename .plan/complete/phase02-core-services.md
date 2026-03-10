# Phase 2 — Core Services (SMTP Inbound + Auth + Filter Engine)

> **Deliverable:** Three core services accept connections and perform basic operations.
> **Estimated Duration:** 1.5 weeks
> **Prerequisites:** Phase 1 completed
> **Parallel Tracks:** 2A / 2B / 2C can proceed simultaneously

---

## Parallel Track Structure

```
Phase 1 completed
    │
    ├──→ [Track 2A] SMTP Inbound ── telnet connection, SMTP session handling
    │
    ├──→ [Track 2B] Auth Core ───── user creation, local login, JWT issuance
    │
    └──→ [Track 2C] Filter Engine ─ Kafka consumer, pipeline framework
```

All 3 tracks are **fully independent** and can be worked on concurrently.
Phase 3 connects them together.

---

## Track 2A: SMTP Inbound Service

### 2A-01: Service Skeleton
- [ ] `services/smtp-inbound/pyproject.toml` — mail-common dependency
- [ ] `services/smtp-inbound/src/smtp_inbound/__init__.py`
- [ ] `services/smtp-inbound/src/smtp_inbound/main.py`
  - Entrypoint: load config → start TCP server → graceful shutdown
  - SIGTERM/SIGINT handling
  - Verify Kafka/PostgreSQL connections on startup

### 2A-02: TCP Server
- [ ] `services/smtp-inbound/src/smtp_inbound/server.py`
  - Based on `asyncio.start_server()`
  - Create `SmtpSession` instance per connection
  - Concurrent connection limit (`max_connections`, default 100)
  - Per-connection timeout (command wait 300 seconds)
  - Send banner on connection: `220 mail.example.com ESMTP`

### 2A-03: SMTP Command Parser
- [ ] `services/smtp-inbound/src/smtp_inbound/commands.py`
  - **Command list:**
    - `HELO <domain>` → 250 response
    - `EHLO <domain>` → 250 + extension list
      - Always: SIZE, 8BITMIME, ENHANCEDSTATUSCODES
      - **PIPELINING is NOT advertised until Phase 7** (RFC 2920 §3 requires implementation
        when advertised; actual pipelining support is added in Phase 7 Track 7D-05)
      - Before STARTTLS: add STARTTLS (if TLS not yet active)
      - After STARTTLS (or on implicit TLS port 465): add AUTH PLAIN LOGIN
      - Port 25: AUTH SHOULD NOT be advertised (RFC 5321 §4.1.1.1); if advertised,
        it is optional for clients. AUTH PLAIN/LOGIN MUST NOT be advertised before TLS
        is established (credentials would be sent in cleartext)
      - Port 587/465: AUTH PLAIN LOGIN advertised only after TLS is active
      - EHLO issued after STARTTLS MUST reset the extension list and session state
    - `AUTH PLAIN <base64>` / `AUTH LOGIN` → authenticate via auth service
      - SASL PLAIN (RFC 4616): base64 of `[authzid]\0authcid\0passwd` (3 fields separated by NUL)
      - authzid is typically empty; authcid is the username/email; passwd is password or API key
      - AUTH LOGIN: legacy two-step challenge-response (username then password, each base64-encoded)
      - **AUTH sequencing rules (RFC 4954 §4):**
        - AUTH issued during a mail transaction (after MAIL FROM) → `503 5.5.0 Bad sequence of commands`
        - AUTH issued after successful authentication (already authenticated) → `503 5.5.0 Already authenticated`
    - `MAIL FROM:<address> [SIZE=n]` → set sender
    - `RCPT TO:<address>` → add recipient (multiple allowed)
    - `DATA` → 354 response → receive message body (terminated by `.\r\n` on its own line)
    - `RSET` → reset session state
    - `NOOP` → 250 OK (keepalive)
    - `QUIT` → 221 response + close connection
    - `VRFY <address>` → 252 response (reject for security)
  - **Parser implementation:**
    - Split command + arguments (by space/colon)
    - Email address extraction: `<user@domain>`, `user@domain`, `<>` (bounce)
    - SIZE parameter parsing
    - Case-insensitive (commands), case-preserving (arguments)
  - **Response codes:**
    - 220: Service ready
    - 235: Authentication successful
    - 250: Request completed
    - 334: AUTH continuation prompt
    - 354: Start data input
    - 421: Service unavailable (close connection)
    - 450: Mailbox unavailable (temporary)
    - 500: Syntax error
    - 501: Argument error
    - 502: Command not implemented
    - 503: Bad sequence of commands
    - 530: Authentication required (submission ports, RFC 6409)
    - 535: Authentication failed
    - 550: Mailbox not found
    - 552: Message size exceeded

### 2A-04: SMTP Session State Machine
- [ ] `services/smtp-inbound/src/smtp_inbound/session.py`
  - **State definitions:**
    ```python
    class SmtpState(Enum):
        CONNECTED = "connected"
        GREETED = "greeted"
        AUTHENTICATED = "authenticated"  # AUTH succeeded
        MAIL = "mail"         # MAIL FROM received
        RCPT = "rcpt"         # At least one RCPT TO received
        DATA = "data"         # DATA command received, collecting body
        CLOSED = "closed"
    ```
  - **Transition rules (port-dependent):**

    Port 25 (inbound from external MTAs — AUTH not required):
    ```
    CONNECTED     ─ HELO/EHLO ──→ GREETED
    GREETED       ─ AUTH ────────→ AUTHENTICATED  (optional, for relay clients)
    GREETED       ─ MAIL FROM ──→ MAIL            (external MTAs skip AUTH)
    AUTHENTICATED ─ MAIL FROM ──→ MAIL
    MAIL          ─ RCPT TO ────→ RCPT
    RCPT          ─ RCPT TO ────→ RCPT  (additional recipients)
    RCPT          ─ DATA ───────→ DATA
    DATA          ─ <.\r\n> ────→ GREETED (if unauthenticated) or AUTHENTICATED
    *             ─ RSET ───────→ AUTHENTICATED (if authenticated) or GREETED
    *             ─ QUIT ───────→ CLOSED
    *             ─ NOOP ───────→ (current state)
    ```

    Port 587/465 (submission — AUTH required per RFC 6409):
    ```
    CONNECTED     ─ HELO/EHLO ──→ GREETED
    GREETED       ─ AUTH ────────→ AUTHENTICATED
    GREETED       ─ MAIL FROM ──→ 530 5.7.0 Authentication required
    AUTHENTICATED ─ MAIL FROM ──→ MAIL
    MAIL          ─ RCPT TO ────→ RCPT
    RCPT          ─ RCPT TO ────→ RCPT  (additional recipients)
    RCPT          ─ DATA ───────→ DATA
    DATA          ─ <.\r\n> ────→ AUTHENTICATED  (reset after processing)
    *             ─ RSET ───────→ AUTHENTICATED (if authenticated) or GREETED
    *             ─ QUIT ───────→ CLOSED
    *             ─ NOOP ───────→ (current state)
    ```

    > **Key distinction (RFC 6409 §4.2):** Port 25 accepts unauthenticated mail from
    > external MTAs (relay restricted to local domains via RCPT TO validation).
    > Ports 587/465 are submission ports and MUST require AUTH before MAIL FROM.

  - **Bad sequence:** 503 Bad sequence of commands
  - **530 response:** Added to response codes — `530 5.7.0 Authentication required`
    (returned on port 587/465 when MAIL FROM is issued before AUTH)
  - **Post-AUTH RBAC check on MAIL FROM (submission ports only):**
    1. After AUTH succeeds, resolve user from credentials (password or API key)
    2. On `MAIL FROM:<address>`: call auth service to check RBAC `mail:send` on `mailbox:<from-address>`
    3. If denied → `550 5.7.1 Not authorized to send from this address`
    4. Store authenticated user ID in session for subsequent checks
  - **Unauthenticated MAIL FROM (port 25):**
    1. No RBAC check on sender (external MTAs send from arbitrary addresses)
    2. RCPT TO validation restricts delivery to local managed domains only
    3. Relay to non-local domains is rejected: `550 5.7.1 Relaying denied`
  - **RCPT TO mailbox resolution:**
    - On `RCPT TO:<address>`: query Mailbox table (via auth service `/internal/resolve-recipient`) to check if mailbox exists and `is_active=true`
    - If mailbox not found → `550 5.1.1 Mailbox not found`
    - If mailbox inactive → `550 5.2.1 Mailbox disabled`
  - **Session data:** authenticated_user_id, sender, recipients[], message_data (bytes buffer)
  - **DATA receive logic:**
    - Accumulate bytes
    - Detect termination on `\r\n.\r\n`
    - Maximum size limit (config `max_message_size`, default 25MB)
    - Transparency: lines starting with `.` have the leading `.` removed (RFC 5321 §4.5.2)

### 2A-05: Message Storage (temporary — switches to Kafka in Phase 3)
- [ ] On DATA completion, store directly to PostgreSQL `messages` table
  - No filtering at this stage, store immediately
  - Phase 3 changes this to publish to Kafka topic `mail.inbound`

### Tests (Track 2A)
| ID | Type | Target | Verification |
|----|------|--------|-------------|
| 2A-T01 | unit | `commands.py` | HELO parsing: valid domain, empty domain, IP literal `[1.2.3.4]` |
| 2A-T02 | unit | `commands.py` | MAIL FROM parsing: `<user@domain>`, `<>`, SIZE parameter |
| 2A-T03 | unit | `commands.py` | RCPT TO parsing: valid address, malformed address |
| 2A-T04 | unit | `commands.py` | Unknown command → 500, argument error → 501 |
| 2A-T05 | unit | `commands.py` | AUTH PLAIN parsing: base64 decode → split on NUL → 3 fields (authzid, authcid, passwd) per RFC 4616 |
| 2A-T06 | unit | `commands.py` | AUTH PLAIN with 2 fields (missing authzid) → 501 malformed |
| 2A-T07 | unit | `session.py` | State transitions (port 25): CONNECTED→GREETED→MAIL→RCPT→DATA→GREETED (no AUTH required) |
| 2A-T08 | unit | `session.py` | State transitions (port 587): CONNECTED→GREETED→AUTHENTICATED→MAIL→RCPT→DATA→AUTHENTICATED |
| 2A-T09 | unit | `session.py` | State transitions (port 587): GREETED → MAIL FROM → 530 Authentication required |
| 2A-T10 | unit | `session.py` | State transitions: bad sequence (CONNECTED → MAIL FROM → 503) |
| 2A-T11 | unit | `session.py` | RSET: resets to AUTHENTICATED (if auth'd) or GREETED, clears session data |
| 2A-T12 | unit | `session.py` | DATA receive: transparency processing (`..` → `.`), `.` termination detection |
| 2A-T13 | unit | `session.py` | Message size limit exceeded → 552 response |
| 2A-T14 | unit | `session.py` | MAIL FROM RBAC check (submission): authorized sender → 250, unauthorized → 550 |
| 2A-T15 | unit | `session.py` | MAIL FROM on port 25: no RBAC check, accepted for local domains |
| 2A-T16 | unit | `session.py` | RCPT TO: mailbox exists + active → 250, not found → 550, inactive → 550 |
| 2A-T17 | unit | `session.py` | RCPT TO on port 25: non-local domain → 550 Relaying denied |
| 2A-T18 | unit | `server.py` | EHLO before TLS: AUTH not in extension list |
| 2A-T19 | unit | `server.py` | EHLO after STARTTLS: AUTH PLAIN LOGIN in extension list |
| 2A-T20 | unit | `server.py` | EHLO after STARTTLS resets session state |
| 2A-T21 | integ | `server.py` | Full SMTP session via asyncio TCP client (telnet simulation) |
| 2A-T22 | integ | storage | SMTP session → message stored in DB (sender, recipients, raw) |
| 2A-T23 | integ | concurrency | 10 concurrent connections → all handled correctly |
| 2A-T24 | integ | timeout | 300s no response → 421 timeout response + connection closed |

---

## Track 2B: Auth Service (Local Authentication)

### 2B-01: Service Skeleton
- [ ] `services/auth/pyproject.toml` — mail-common + fastapi + uvicorn
- [ ] `services/auth/src/auth_service/__init__.py`
- [ ] `services/auth/src/auth_service/main.py`
  - FastAPI + uvicorn startup
  - Verify DB connection on startup

### 2B-02: UserProvider Protocol
- [ ] `services/auth/src/auth_service/providers/base.py`
  ```python
  class AuthCredentials(TypedDict):
      username: str
      password: str

  class UserProvider(Protocol):
      """Authentication provider interface."""
      name: str

      async def authenticate(self, credentials: AuthCredentials) -> User | None:
          """Attempt authentication. Return User on success, None on failure."""
          ...

      async def create_user(self, data: UserCreate) -> User:
          """Create a user."""
          ...

      async def get_user_by_id(self, user_id: uuid.UUID) -> User | None: ...
      async def get_user_by_email(self, email: str) -> User | None: ...
  ```

### 2B-03: Local Provider
- [ ] `services/auth/src/auth_service/providers/local.py`
  - Argon2id hashing: `hash_password(plain) → str`
  - Argon2id verification: `verify_password(plain, hash) → bool`
  - Argon2 parameters: time_cost=3, memory_cost=65536, parallelism=4
  - Look up user in DB → compare password → return User or None
  - User creation: check username uniqueness, check primary_email uniqueness, hash password
  - On user creation: auto-create personal Mailbox (`address=primary_email`, `type=personal`, `owner_id=user.id`)
  - On user creation: auto-assign `mailbox_user` role via UserRole
  - **Note:** OIDC provider (Google, Keycloak, GitHub, etc.) is implemented as a single `OIDCProvider` in Phase 5. This phase implements `LocalProvider` only.

### 2B-03b: API Key Verification
- [ ] `services/auth/src/auth_service/providers/apikey.py`
  - `verify_api_key(key: str) → User | None`
    - Check key starts with `ms_` prefix
    - Look up active ApiKey records for matching hash
    - Verify `is_active=true` and `expires_at` not passed (if set)
    - Check `allowed_protocols` includes the requested protocol (smtp/imap)
    - Update `last_used_at` on successful verification
    - Return the owning User, or None on failure
  - Integrate with SMTP/IMAP auth: if password starts with `ms_`, route to API key verification instead of password verification

### 2B-04: JWT Issuance / Verification
- [ ] Token creation: `create_access_token(user) → str`
  - payload: sub(user_id), email, aud("mail-server"), exp, iat, iss("mail-server-auth")
  - Algorithm: **RS256** (asymmetric — auth service signs with private key, other services verify with public key)
  - Key management: RSA 2048-bit key pair generated on first boot, stored at config path
    - Private key: `JWT_PRIVATE_KEY_PATH` (auth service only)
    - Public key: `JWT_PUBLIC_KEY_PATH` (distributed to all services, or served via `/internal/jwks`)
  - Access token expiry: **15 minutes** (short-lived)
  - Refresh token expiry: **7 days** (long-lived, stored in DB for revocation)
- [ ] Token verification: `verify_token(token) → TokenPayload | None`
  - Signature verification (RS256 public key), expiry check, issuer check, audience check
  - Other services verify using the public key only (no access to private key)
- [ ] Refresh token flow:
  - `POST /auth/refresh` — exchange refresh token for new access token + new refresh token
  - Refresh tokens are opaque (UUID), stored in DB with user_id, expires_at, is_revoked
  - On refresh: verify token exists, not expired, not revoked → issue new access + refresh tokens
  - Old refresh token is revoked (rotation) to prevent replay
  - On logout: revoke all refresh tokens for the user

### 2B-05: Auth API Endpoints
- [ ] `services/auth/src/auth_service/api.py`
  - **External endpoints (via API Gateway):**
    - `POST /auth/login` — username + password → JWT
      - Request: `{"username": "...", "password": "..."}`
      - Response body: `{"access_token": "...", "token_type": "bearer", "expires_in": 900}`
      - Also sets `refresh_token` as httpOnly, Secure, SameSite=Lax cookie
      - Failure: 401 Unauthorized
    - `POST /auth/refresh` — exchange refresh token for new access + refresh tokens
      - Reads refresh token from httpOnly cookie
      - Response body: `{"access_token": "...", "token_type": "bearer", "expires_in": 900}`
      - Sets new refresh token as httpOnly cookie (rotation)
      - Invalid/expired → 401
    - `POST /auth/logout` — revoke all refresh tokens, clear cookie
    - `POST /users` — create user
      - Request: `{"username": "...", "password": "...", "primary_email": "user@domain.com", "preferred_language": "en"}`
      - Response: `{"id": "uuid", "username": "...", "primary_email": "...", "preferred_language": "en"}`
      - Duplicate: 409 Conflict
      - Side effects: auto-create personal Mailbox, auto-assign `mailbox_user` role
    - `GET /users/{user_id}` — get user
    - `PATCH /users/{user_id}` — update user (display_name, status, preferred_language)
      - Attempt to change primary_email → 400 Bad Request
  - **API Key self-management endpoints:**
    - `GET /auth/me/apikeys` — list own API keys (returns key_prefix, name, not the full key)
    - `POST /auth/me/apikeys` — create new API key
      - Request: `{"name": "My SMTP key", "allowed_protocols": ["smtp"], "expires_at": "..."}`
      - Response: `ApiKeyCreateResponse` including the full plaintext key (shown only once)
      - RBAC check: `apikey:create` on `apikey:${user.id}:*` (granted by `mailbox_user` role)
    - `DELETE /auth/me/apikeys/{key_id}` — revoke an API key (soft-delete: set is_active=false)
      - RBAC check: `apikey:revoke` on `apikey:${user.id}:*` + verify ownership
  - **Internal endpoints (inter-service communication):**
    - `GET /internal/resolve-recipient?address=user@domain`
      - Address → mailbox mapping (primary address via Mailbox table + alias lookup)
      - 200: `{"mailbox_id": "...", "owner_id": "...", "folder": "INBOX"}`
      - 404: recipient not found
    - `POST /internal/verify-credentials`
      - Called by SMTP/IMAP for authentication (unified endpoint for all credential types)
      - Request: `{"username": "...", "credential": "...", "protocol": "smtp" | "imap", "credential_type": "auto"}`
        - `credential`: password, API key (`ms_` prefix), or XOAUTH2 token
        - `credential_type`: `"auto"` (default, auto-detected), or explicit `"password"` | `"apikey"` | `"xoauth2"`
        - If credential starts with `ms_` → route to API key verification
      - 200: `{"authenticated": true, "user_id": "...", "email": "...", "credential_type": "password|apikey", "roles": [...], "accessible_mailboxes": [...]}`
      - 401: `{"authenticated": false, "reason": "invalid_credential" | "expired_apikey" | "protocol_not_allowed" | "user_suspended"}`
    - `POST /internal/check-permission`
      - RBAC permission check for SMTP/IMAP
      - Request: `{"user_id": "...", "action": "mail:send", "resource": "mailbox:user@example.com"}`
      - 200: `{"allowed": true}`
      - 200: `{"allowed": false, "reason": "..."}`
    - `GET /internal/verify-token`
      - JWT verification (Authorization header)
  - **Health check:**
    - `GET /health` — 200 OK + DB/Redis connection status

### Tests (Track 2B)
| ID | Type | Target | Verification |
|----|------|--------|-------------|
| 2B-T01 | unit | `local.py` | Argon2 hash → verify success |
| 2B-T02 | unit | `local.py` | Wrong password → verification failure |
| 2B-T03 | unit | `local.py` | Empty string, long string (1MB), unicode password |
| 2B-T04 | unit | JWT | Token creation → verification → payload check |
| 2B-T05 | unit | JWT | Expired token → verification failure |
| 2B-T06 | unit | JWT | Invalid signature → verification failure |
| 2B-T07 | unit | `base.py` | UserProvider Protocol compliance check (typing.runtime_checkable) |
| 2B-T08 | unit | `apikey.py` | Valid `ms_` key → user resolved |
| 2B-T09 | unit | `apikey.py` | Expired API key → verification failure |
| 2B-T10 | unit | `apikey.py` | Inactive API key → verification failure |
| 2B-T11 | unit | `apikey.py` | Key with disallowed protocol → verification failure |
| 2B-T12 | integ | API | POST /users → user created → exists in DB + personal Mailbox auto-created + mailbox_user role assigned |
| 2B-T13 | integ | API | POST /users duplicate username → 409 |
| 2B-T14 | integ | API | POST /users duplicate primary_email → 409 |
| 2B-T15 | integ | API | POST /auth/login valid credentials → JWT returned |
| 2B-T16 | integ | API | POST /auth/login wrong password → 401 |
| 2B-T17 | integ | API | GET /internal/resolve-recipient → Mailbox address match → mailbox_id returned |
| 2B-T18 | integ | API | PATCH /users/{id} attempt to change primary_email → 400 |
| 2B-T19 | integ | API | GET /health → includes DB/Redis status |
| 2B-T20 | integ | API | POST /internal/verify-credentials with `ms_` prefix → API key auth path |
| 2B-T21 | integ | API | POST /auth/me/apikeys → key created, full key returned |
| 2B-T22 | integ | API | GET /auth/me/apikeys → list shows key_prefix, not full key |
| 2B-T23 | integ | API | DELETE /auth/me/apikeys/{id} → key deactivated |
| 2B-T24 | integ | API | POST /internal/check-permission → correct RBAC evaluation |

---

## Track 2C: Filter Pipeline Engine

### 2C-01: Service Skeleton
- [ ] `services/filter/pyproject.toml` — mail-common dependency
- [ ] `services/filter/src/filter_service/__init__.py`
- [ ] `services/filter/src/filter_service/main.py`
  - Register as Kafka topic `mail.inbound` consumer group (aiokafka)
  - Start message wait loop

### 2C-02: SpamFilter Protocol
- [ ] `services/filter/src/filter_service/filters/base.py`
  ```python
  class FilterAction(Enum):
      CONTINUE = "continue"      # proceed to next filter
      ACCEPT = "accept"          # accept immediately (skip remaining filters)
      REJECT = "reject"          # reject immediately
      QUARANTINE = "quarantine"  # quarantine

  @dataclass
  class FilterResult:
      score: float                   # -10.0 ~ +10.0
      action: FilterAction
      reason: str
      headers: dict[str, str] = field(default_factory=dict)

  class SpamFilter(Protocol):
      name: str
      weight: float

      async def initialize(self) -> None: ...
      async def evaluate(self, message: IncomingMessage, context: FilterContext) -> FilterResult: ...
      async def shutdown(self) -> None: ...
  ```

### 2C-03: FilterContext / IncomingMessage
- [ ] `FilterContext`: shared data between filters
  - sender_ip, sender_domain, helo_domain
  - Accumulated results from previous filters
  - Config reference
- [ ] `IncomingMessage`: filter input
  - raw bytes, parsed headers, sender, recipients
  - Header parsing utility (email.message_from_bytes)

### 2C-04: Pipeline Engine
- [ ] `services/filter/src/filter_service/pipeline.py`
  - `FilterPipeline` class:
    - `register(filter, weight)` — register filter (order preserved)
    - `async run(message, context) → PipelineResult`
    - Sequential execution, score accumulation (score × weight)
    - Immediate halt on `REJECT`/`ACCEPT` action
    - On `QUARANTINE`: set flag and continue
  - `PipelineResult`:
    - total_score, final_action, filter_results[], added_headers{}
  - Verdict logic:
    - total_score >= spam_threshold → REJECT (or deliver to Junk)
    - total_score >= quarantine_threshold → QUARANTINE
    - Otherwise → ACCEPT

### 2C-05: Kafka Consumer
- [ ] Consume messages from Kafka topic `mail.inbound` (aiokafka, consumer group: `filter-group`)
- [ ] Commit offset after processing completes
- [ ] On processing failure: do not commit → automatic redelivery (Kafka rebalance)
- [ ] Publish results to Kafka topic `mail.filtered`
  - payload: message_id, final_action, spam_score, delivery_target(mailbox/junk/reject)

### 2C-06: Passthrough Filter (default)
- [ ] `filters/passthrough.py`
  - At this stage, no real filtering — accept all mail
  - score=0.0, action=CONTINUE
  - Replaced by real filters in Phase 6

### Tests (Track 2C)
| ID | Type | Target | Verification |
|----|------|--------|-------------|
| 2C-T01 | unit | `base.py` | SpamFilter Protocol compliance check |
| 2C-T02 | unit | `pipeline.py` | Sequential filter execution: register 3 filters → verify called in order |
| 2C-T03 | unit | `pipeline.py` | Score accumulation: weight applied correctly (score=2, weight=1.5 → 3.0) |
| 2C-T04 | unit | `pipeline.py` | REJECT action: 2nd filter REJECT → 3rd filter not called |
| 2C-T05 | unit | `pipeline.py` | ACCEPT action: immediate accept, skip remaining filters |
| 2C-T06 | unit | `pipeline.py` | Threshold verdict: score >= 5.0 → REJECT, >= 3.0 → QUARANTINE |
| 2C-T07 | unit | `pipeline.py` | Empty pipeline (0 filters) → ACCEPT |
| 2C-T08 | unit | `pipeline.py` | Filter exception → skip that filter + log, pipeline continues |
| 2C-T09 | integ | Kafka | Consume message from Kafka topic → run pipeline → publish result |
| 2C-T10 | integ | Kafka | Consumer group: 2 consumers → messages distributed correctly |
| 2C-T11 | integ | Kafka | Processing failure (exception) → offset not committed → redelivery confirmed |

---

## Acceptance Criteria

- [ ] `telnet localhost 25` → `220 ...` banner → EHLO → 250 + extension list (AUTH NOT listed before TLS)
- [ ] Port 25: Full inbound session (EHLO→MAIL FROM→RCPT TO→DATA→QUIT) succeeds without AUTH
- [ ] Port 587: MAIL FROM before AUTH → `530 5.7.0 Authentication required`
- [ ] Port 587: Full submission session (EHLO→STARTTLS→EHLO→AUTH→MAIL FROM→RCPT TO→DATA→QUIT) succeeds
- [ ] Port 25: RCPT TO with non-local domain → `550 5.7.1 Relaying denied`
- [ ] `curl localhost:8081/health` → auth service 200 OK
- [ ] `curl -X POST localhost:8081/users` → user creation succeeds + personal Mailbox auto-created
- [ ] `curl -X POST localhost:8081/auth/login` → JWT returned
- [ ] API key creation and SMTP auth with `ms_` prefix key succeeds
- [ ] filter service log: "Listening on Kafka topic mail.inbound"
- [ ] `pytest -m unit tests/unit/test_smtp_inbound/` → all pass
- [ ] `pytest -m unit tests/unit/test_auth/` → all pass
- [ ] `pytest -m unit tests/unit/test_filter/` → all pass
