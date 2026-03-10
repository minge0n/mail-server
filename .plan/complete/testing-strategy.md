# Testing Strategy

## Test Pyramid

```
          ╱╲
         ╱  ╲
        ╱ E2E╲          Few, slow, full stack
       ╱──────╲
      ╱ Integ  ╲        Medium, includes DB/Redis
     ╱──────────╲
    ╱   Unit     ╲      Many, fast, pure logic
   ╱──────────────╲
```

| Type | Scope | External Dependencies | Execution Environment | Execution Time |
|------|-------|-----------------------|-----------------------|----------------|
| Unit | Function/Class | None (mock) | Local | <1s/test |
| Integration | Service+DB+Redis | testcontainers | Local/CI | <5s/test |
| E2E | Full stack | docker compose | CI | <30s/test |

---

## Directory Structure

```
tests/
├── conftest.py                     # Common fixtures
├── unit/
│   ├── test_common/
│   │   ├── test_config.py
│   │   ├── test_models.py
│   │   ├── test_schemas.py
│   │   ├── test_exceptions.py
│   │   └── test_mime.py
│   ├── test_smtp_inbound/
│   │   ├── test_commands.py
│   │   ├── test_session.py
│   │   └── test_server.py
│   ├── test_smtp_outbound/
│   │   ├── test_session.py
│   │   ├── test_relay.py
│   │   ├── test_direct.py
│   │   ├── test_queue.py
│   │   └── test_dkim.py
│   ├── test_imap/
│   │   ├── test_parser.py
│   │   ├── test_session.py
│   │   ├── test_auth_commands.py
│   │   ├── test_mailbox_commands.py
│   │   ├── test_message_commands.py
│   │   ├── test_search.py
│   │   └── test_idle.py
│   ├── test_auth/
│   │   ├── test_password.py
│   │   ├── test_jwt.py
│   │   ├── test_local_provider.py
│   │   ├── test_oidc_provider.py
│   │   ├── test_alias.py
│   │   └── test_apikey.py
│   ├── test_filter/
│   │   ├── test_pipeline.py
│   │   ├── test_spf.py
│   │   ├── test_dkim_verify.py
│   │   ├── test_dmarc.py
│   │   ├── test_rbl.py
│   │   ├── test_header.py
│   │   └── test_loader.py
│   ├── test_mailbox/
│   │   ├── test_mailbox_model.py
│   │   ├── test_mailbox_quota.py
│   │   └── test_mailbox_types.py
│   ├── test_rbac/
│   │   ├── test_policy_engine.py
│   │   ├── test_mail_actions.py
│   │   └── test_scope_filtering.py
│   └── test_i18n/
│       └── test_locale_middleware.py
├── integration/
│   ├── conftest.py                 # testcontainers fixtures
│   ├── test_mail_flow.py           # Inbound → filter → store
│   ├── test_auth_providers.py      # Auth provider integrations
│   ├── test_filter_pipeline.py     # Filter pipeline + DB
│   ├── test_imap_session.py        # Real IMAP TCP session
│   ├── test_smtp_outbound.py       # Outbound + queue
│   ├── test_alias_delivery.py      # Alias → mailbox delivery
│   ├── test_mailbox_crud.py        # Mailbox CRUD + auto-creation
│   ├── test_apikey_auth.py         # API key auth for SMTP/IMAP
│   ├── test_rbac_smtp_imap.py      # RBAC enforcement on SMTP/IMAP
│   └── test_i18n_api.py            # Accept-Language middleware
└── e2e/
    ├── conftest.py                 # docker compose fixtures
    ├── test_smtp_receive.py        # External mail inbound full flow
    ├── test_smtp_send.py           # Mail outbound full flow
    ├── test_imap_client.py         # IMAP client full flow
    ├── test_full_flow.py           # Inbound + outbound + IMAP combined
    ├── test_shared_mailbox.py      # Shared mailbox lifecycle
    ├── test_apikey_e2e.py          # API key create → use → revoke
    ├── test_rbac_delegation.py     # Admin delegates → user sends from shared address
    └── test_i18n_dashboard.py      # Dashboard language switching
```

---

## Common Fixtures

### conftest.py (root)

```python
import pytest
from uuid import uuid4

@pytest.fixture
def sample_email_raw() -> bytes:
    """Test email in RFC 5322 format."""
    return b"From: sender@example.com\r\nTo: user@mydomain.com\r\n" \
           b"Subject: Test\r\nDate: Mon, 01 Jan 2026 00:00:00 +0000\r\n" \
           b"Message-ID: <test@example.com>\r\n\r\nHello, World!"

@pytest.fixture
def sample_multipart_raw() -> bytes:
    """Multipart email with attachments."""
    ...

@pytest.fixture
def test_config() -> dict:
    """Minimal config for testing."""
    return {
        "server": {"hostname": "localhost"},
        "domains": ["mydomain.com"],
        "storage": {"dsn": "postgresql://..."},
    }

@pytest.fixture
def sample_mailbox() -> dict:
    """Sample personal mailbox for testing."""
    return {
        "id": uuid4(),
        "address": "user@mydomain.com",
        "domain_id": uuid4(),
        "owner_id": uuid4(),
        "type": "personal",
        "quota_bytes": 1_073_741_824,  # 1 GB
        "used_bytes": 0,
        "is_active": True,
    }

@pytest.fixture
def sample_shared_mailbox() -> dict:
    """Sample shared mailbox (no owner) for testing."""
    return {
        "id": uuid4(),
        "address": "info@mydomain.com",
        "domain_id": uuid4(),
        "owner_id": None,
        "type": "shared",
        "quota_bytes": 0,  # unlimited
        "used_bytes": 0,
        "is_active": True,
    }

@pytest.fixture
def sample_apikey() -> dict:
    """Sample API key for testing."""
    return {
        "id": uuid4(),
        "user_id": uuid4(),
        "name": "Thunderbird laptop",
        "key_prefix": "ms_a1b2c",
        "raw_key": "ms_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6",
        "allowed_protocols": ["smtp", "imap"],
        "expires_at": None,
        "is_active": True,
    }

@pytest.fixture
def mailbox_user_role() -> dict:
    """Built-in mailbox_user role fixture."""
    return {
        "name": "mailbox_user",
        "policies": [
            {
                "effect": "allow",
                "actions": ["mail:read", "mail:send", "mail:manage"],
                "resources": ["mailbox:${own_mailboxes}"],
            },
            {
                "effect": "allow",
                "actions": ["apikey:create", "apikey:revoke", "apikey:list"],
                "resources": ["apikey:${user.id}:*"],
            },
        ],
    }
```

### conftest.py (integration/)

```python
import pytest
from testcontainers.postgres import PostgresContainer
from testcontainers.redis import RedisContainer
from testcontainers.kafka import KafkaContainer

@pytest.fixture(scope="session")
def postgres():
    """Test PostgreSQL container."""
    with PostgresContainer("postgres:16-alpine") as pg:
        yield pg

@pytest.fixture(scope="session")
def redis():
    """Test Redis container."""
    with RedisContainer("redis:7-alpine") as r:
        yield r

@pytest.fixture(scope="session")
def kafka():
    """Test Kafka container (KRaft mode)."""
    with KafkaContainer("confluentinc/cp-kafka:7.6.0") as k:
        yield k

@pytest.fixture
async def db_session(postgres):
    """Test DB session (transaction rollback after each test)."""
    engine = create_async_engine(postgres.get_connection_url())
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine)() as session:
        yield session
        await session.rollback()

@pytest.fixture
async def redis_client(redis):
    """Test Redis client."""
    client = redis_asyncio.from_url(redis.get_connection_url())
    yield client
    await client.flushall()
    await client.aclose()
```

---

## Test Writing Rules

### 1. Unit Tests
- **No external dependencies**: All DB, Redis, and network calls are mocked
- **One function/method = one test** (minimal unit)
- **Given-When-Then** pattern:
  ```python
  async def test_smtp_mail_from_parses_address():
      # Given
      raw_command = "MAIL FROM:<user@example.com> SIZE=1234"

      # When
      result = parse_mail_from(raw_command)

      # Then
      assert result.address == "user@example.com"
      assert result.size == 1234
  ```
- **Edge cases are mandatory**: Empty input, max length, Unicode, malformed input
- **Use parametrize aggressively**:
  ```python
  @pytest.mark.parametrize("input,expected", [
      ("HELO example.com", ("HELO", "example.com")),
      ("helo EXAMPLE.COM", ("HELO", "EXAMPLE.COM")),
      ("EHLO [127.0.0.1]", ("EHLO", "[127.0.0.1]")),
  ])
  def test_parse_command(input, expected):
      assert parse_command(input) == expected
  ```

### 2. Integration Tests
- **Use testcontainers**: Spin up PostgreSQL/Redis in Docker for testing
- **Real network calls**: TCP connections, HTTP requests
- **Transaction isolation**: Rollback or table reset after each test
- **Example:**
  ```python
  @pytest.mark.integration
  async def test_smtp_session_stores_message(db_session, redis_client):
      """SMTP session completion → message stored in DB."""
      # Execute SMTP session via TCP client
      reader, writer = await asyncio.open_connection("localhost", 8025)

      # Verify banner
      banner = await reader.readline()
      assert banner.startswith(b"220")

      # EHLO → MAIL FROM → RCPT TO → DATA → QUIT
      writer.write(b"EHLO test.com\r\n")
      ...

      # Verify message in DB
      result = await db_session.execute(select(Message))
      messages = result.scalars().all()
      assert len(messages) == 1
  ```

### 3. E2E Tests
- **Full stack via docker compose**
- **Use real client libraries**: smtplib, imaplib
- **Scenario-based:**
  ```python
  @pytest.mark.e2e
  async def test_full_mail_flow():
      """External mail inbound → filter → store → IMAP fetch."""
      # 1. Send mail via SMTP
      with smtplib.SMTP("localhost", 25) as smtp:
          smtp.sendmail("external@other.com", "user@mydomain.com", raw_email)

      # 2. Wait briefly (filter processing)
      await asyncio.sleep(2)

      # 3. Verify via IMAP
      with imaplib.IMAP4_SSL("localhost", 993) as imap:
          imap.login("user", "password")
          imap.select("INBOX")
          _, data = imap.search(None, "ALL")
          assert len(data[0].split()) >= 1
  ```

---

## Per-Service Test Focus

### SMTP Inbound
- Command parsing accuracy (RFC 5321 compliance)
- State machine transitions (valid/invalid sequences)
- DATA reception logic (transparency, size limits)
- Concurrent connection handling
- Timeout behavior

### SMTP Outbound
- AUTH mechanisms (PLAIN, LOGIN, XOAUTH2)
- FROM address verification (confirm sender owns address via RBAC `mail:send` check)
- Port 587 STARTTLS: plaintext connect → EHLO → STARTTLS → TLS upgrade → EHLO → AUTH
- Port 465 implicit TLS (RFC 8314): direct TLS connect → EHLO → AUTH (no STARTTLS step)
- Both ports share the same session/auth/RBAC logic after TLS is established
- Relay / direct delivery logic
- Queue state transitions + retries
- DKIM signature generation/verification
- DSN bounce mail generation

### IMAP
- Protocol parser (tags, literals, parentheses, sequence sets)
- FETCH response formatting (most complex, intensive testing)
- BODYSTRUCTURE serialization
- IDLE behavior (Pub/Sub integration)
- SEARCH query → SQL translation
- Thunderbird compatibility (manual + automatable parts)

### Auth
- Argon2id hashing/verification
- JWT generation/verification/expiry
- OAuth2 Authorization Code Flow (mock provider)
- Generic OIDC integration (testcontainers with mock OIDC provider — Keycloak and all OIDC providers use the same implementation)
- Alias resolution algorithm
- Alias count limit logic

### Filter
- Pipeline execution order + score accumulation
- Accuracy of each built-in filter's verdict
- Pipeline halt on REJECT/ACCEPT actions
- Fail-open on filter errors
- Custom filter loading/execution
- Threshold verdicts (spam/quarantine)

---

## Mailbox Tests

### Unit
- **Model serialization**: Mailbox model to/from dict/JSON round-trip
- **Quota calculation**: `used_bytes` increment/decrement, quota overflow detection
- **Type validation**: `personal` / `shared` / `system` type enum enforcement, shared mailbox has `owner_id=None`

### Integration
- **Mailbox CRUD**: Create, read, update, delete mailbox via DB session
- **Auto-creation on user signup**: Creating a User automatically creates a personal Mailbox with `address == user.primary_email`
- **Alias → Mailbox resolution**: Create EmailAlias pointing to Mailbox → resolve alias address → returns correct Mailbox

### E2E
- **Shared mailbox lifecycle**: Admin creates shared mailbox `info@mydomain.com` → grants `mail:read` + `mail:send` access to a user → user accesses the shared mailbox via IMAP → reads and sends mail from the shared address

---

## API Key Tests

### Unit
- **Key generation**: Verify `ms_` prefix, correct length (32 random chars after prefix)
- **Argon2id hash/verify**: Hash raw key → verify hashed key matches → verify wrong key fails
- **Expiry check**: Expired key returns invalid, non-expired key returns valid, `expires_at=None` never expires
- **Protocol filter**: Key with `allowed_protocols=["smtp"]` rejects IMAP auth, key with `["smtp","imap"]` allows both

### Integration
- **SMTP auth with API key**: Create API key → authenticate SMTP session using `ms_...` as password → send mail → succeeds
- **IMAP auth with API key**: Create API key → authenticate IMAP session using `ms_...` as password → fetch mail → succeeds
- **Protocol restriction enforcement**: Create API key with `allowed_protocols=["smtp"]` → IMAP auth attempt → rejected with clear error
- **Key revocation**: Create key → revoke key → auth attempt with revoked key → rejected

### E2E
- **Full API key flow**: Admin dashboard → create API key for user → copy key → configure Thunderbird with key as password → send and receive mail successfully

---

## RBAC SMTP/IMAP Tests

### Unit
- **PolicyEngine evaluates mail:send**: Policy with `mail:send` on `mailbox:user@mydomain.com` → evaluate against matching address → allow
- **PolicyEngine denies unauthorized send**: No `mail:send` policy → evaluate → deny
- **Scope mailboxes filtering**: Role with `scope.mailboxes: ["info@mydomain.com"]` → `mail:read` on `info@` → allow, `mail:read` on `other@` → deny
- **Explicit deny overrides allow**: Allow `mail:send` on `mailbox:*` + Deny `mail:send` on `mailbox:system@` → `system@` is denied

### Integration
- **mail:read only user rejected on SMTP MAIL FROM**: User has only `mail:read` on their mailbox → SMTP `MAIL FROM:` → rejected (no `mail:send` permission)
- **mail:send on shared mailbox succeeds**: User granted `mail:send` on `mailbox:info@mydomain.com` → SMTP `MAIL FROM:<info@mydomain.com>` → accepted
- **IMAP SELECT enforces mail:read**: User without `mail:read` on a mailbox → IMAP `SELECT` → rejected
- **mailbox_user auto-assignment**: Create new user → verify `mailbox_user` role is auto-assigned → user can read/send from own mailbox

### E2E
- **Shared mailbox delegation flow**: Admin delegates shared mailbox `info@mydomain.com` to user via dashboard → user authenticates via SMTP → sends mail from `info@mydomain.com` → succeeds → message appears in recipient's inbox

---

## i18n Tests

### Dashboard (Vitest)
- **Language switcher**: Click language switcher → toggles between `ko` and `en` → all visible text updates accordingly
- **No missing translation keys**: Render every page in both `ko` and `en` → assert no missing translation key warnings
- **Persisted preference**: Switch to `ko` → refresh page → language remains `ko`

### API (pytest)
- **Accept-Language: ko**: Send request with `Accept-Language: ko` header → error response contains Korean message
- **Accept-Language: en**: Send request with `Accept-Language: en` header → error response contains English message
- **Fallback to default**: Send request without `Accept-Language` header → response uses default language (`en`)
- **User preferred_language**: User with `preferred_language=ko` → API responses respect user preference when `Accept-Language` is absent

---

## Execution Commands

```bash
# Run all tests
pytest

# Unit tests only (fast)
pytest -m unit

# Integration tests only (requires DB/Redis → testcontainers auto-start)
pytest -m integration

# E2E tests (requires docker compose)
pytest -m e2e

# Specific service tests
pytest tests/unit/test_smtp_inbound/
pytest tests/unit/test_imap/
pytest tests/unit/test_mailbox/
pytest tests/unit/test_rbac/

# Coverage
pytest --cov=src --cov-report=html

# Coverage targets
# Core logic (commands, session, pipeline, alias, rbac, mailbox): 90%+
# Overall: 80%+
```

---

## CI Pipeline (Reference)

```yaml
# .github/workflows/test.yml
jobs:
  unit:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v4
      - run: uv sync --all-packages
      - run: uv run pytest -m unit --cov

  integration:
    runs-on: ubuntu-latest
    services:
      postgres: ...
      redis: ...
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v4
      - run: uv sync --all-packages
      - run: uv run pytest -m integration

  lint:
    runs-on: ubuntu-latest
    steps:
      - run: uv run ruff check .
      - run: uv run mypy .

  e2e:
    runs-on: ubuntu-latest
    steps:
      - run: docker compose up -d
      - run: uv run pytest -m e2e
      - run: docker compose down
```
