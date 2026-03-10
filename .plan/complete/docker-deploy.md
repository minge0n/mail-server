# Docker Deployment Strategy (Microservices)

## Principles

**Independent container per service.** Orchestrated via Docker Compose.
Per-service independent scaling (e.g., 3 IMAP instances, 2 filter instances, etc.).

---

## docker-compose.yml

```yaml
services:
  # ─── Infrastructure ───
  postgres:
    image: postgres:16-alpine
    restart: unless-stopped
    environment:
      POSTGRES_DB: mailserver
      POSTGRES_USER: mail
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes:
      - postgres-data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U mail"]
      interval: 10s
      timeout: 5s
      retries: 5

  redis:
    image: redis:7-alpine
    restart: unless-stopped
    command: redis-server --appendonly yes --requirepass ${REDIS_PASSWORD}
    volumes:
      - redis-data:/data
    healthcheck:
      test: ["CMD", "redis-cli", "-a", "${REDIS_PASSWORD}", "ping"]
      interval: 10s
      timeout: 5s
      retries: 5

  kafka:
    image: bitnami/kafka:3.7
    restart: unless-stopped
    environment:
      KAFKA_CFG_NODE_ID: 1
      KAFKA_CFG_PROCESS_ROLES: broker,controller
      KAFKA_CFG_CONTROLLER_QUORUM_VOTERS: 1@kafka:9093
      KAFKA_KRAFT_CLUSTER_ID: ${KAFKA_KRAFT_CLUSTER_ID:-MkU3OEVBNTcwNTJENDM2Qg}  # Fixed ID recommended
      KAFKA_CFG_LISTENERS: PLAINTEXT://:9092,CONTROLLER://:9093
      KAFKA_CFG_ADVERTISED_LISTENERS: PLAINTEXT://kafka:9092
      KAFKA_CFG_LISTENER_SECURITY_PROTOCOL_MAP: CONTROLLER:PLAINTEXT,PLAINTEXT:PLAINTEXT
      KAFKA_CFG_CONTROLLER_LISTENER_NAMES: CONTROLLER
      KAFKA_CFG_AUTO_CREATE_TOPICS_ENABLE: "true"
    volumes:
      - kafka-data:/bitnami/kafka
    healthcheck:
      test: ["CMD-SHELL", "kafka-topics.sh --bootstrap-server localhost:9092 --list"]
      interval: 15s
      timeout: 10s
      retries: 5

  # ─── Migration (one-time on first boot) ───
  migrate:
    build:
      context: .
      dockerfile: services/auth/Dockerfile
    command: alembic upgrade head
    depends_on:
      postgres:
        condition: service_healthy
    environment:
      DATABASE_URL: postgresql+asyncpg://mail:${POSTGRES_PASSWORD}@postgres/mailserver

  # ─── Application Services ───
  smtp-inbound:
    build:
      context: .
      dockerfile: services/smtp-inbound/Dockerfile
    restart: unless-stopped
    ports:
      - "25:25"
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
      kafka:
        condition: service_healthy
      migrate:
        condition: service_completed_successfully
    environment:
      DATABASE_URL: postgresql+asyncpg://mail:${POSTGRES_PASSWORD}@postgres/mailserver
      REDIS_URL: redis://:${REDIS_PASSWORD}@redis:6379
      KAFKA_BOOTSTRAP_SERVERS: kafka:9092
      AUTH_SERVICE_URL: http://auth:8081
      MAIL_HOSTNAME: ${MAIL_HOSTNAME}
    volumes:
      - ./certs:/certs:ro
    healthcheck:
      test: ["CMD", "python", "-c", "import socket; s=socket.create_connection(('localhost',25),5); s.close()"]
      interval: 30s
      timeout: 5s
      retries: 3

  smtp-outbound:
    build:
      context: .
      dockerfile: services/smtp-outbound/Dockerfile
    restart: unless-stopped
    ports:
      - "587:587"
      - "465:465"
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
      kafka:
        condition: service_healthy
      migrate:
        condition: service_completed_successfully
    environment:
      DATABASE_URL: postgresql+asyncpg://mail:${POSTGRES_PASSWORD}@postgres/mailserver
      REDIS_URL: redis://:${REDIS_PASSWORD}@redis:6379
      KAFKA_BOOTSTRAP_SERVERS: kafka:9092
      AUTH_SERVICE_URL: http://auth:8081
      MAIL_HOSTNAME: ${MAIL_HOSTNAME}
      RELAY_HOST: ${RELAY_HOST:-}
      RELAY_PORT: ${RELAY_PORT:-587}
      RELAY_USERNAME: ${RELAY_USERNAME:-}
      RELAY_PASSWORD: ${RELAY_PASSWORD:-}
    volumes:
      - ./certs:/certs:ro
      - dkim-keys:/data/dkim:ro
    healthcheck:
      test: ["CMD", "python", "-c", "import socket; s=socket.create_connection(('localhost',587),5); s.close(); s=socket.create_connection(('localhost',465),5); s.close()"]
      interval: 30s
      timeout: 5s
      retries: 3

  imap:
    build:
      context: .
      dockerfile: services/imap/Dockerfile
    restart: unless-stopped
    ports:
      - "993:993"
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
    environment:
      DATABASE_URL: postgresql+asyncpg://mail:${POSTGRES_PASSWORD}@postgres/mailserver
      REDIS_URL: redis://:${REDIS_PASSWORD}@redis:6379
      KAFKA_BOOTSTRAP_SERVERS: kafka:9092
      AUTH_SERVICE_URL: http://auth:8081
    volumes:
      - ./certs:/certs:ro
    healthcheck:
      test: ["CMD", "python", "-c", "import socket; s=socket.create_connection(('localhost',993),5); s.close()"]
      interval: 30s
      timeout: 5s
      retries: 3
    # Scaling: docker compose up --scale imap=3
    deploy:
      replicas: 1

  auth:
    build:
      context: .
      dockerfile: services/auth/Dockerfile
    restart: unless-stopped
    # Internal only (no port exposed to host)
    expose:
      - "8081"
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
    environment:
      DATABASE_URL: postgresql+asyncpg://mail:${POSTGRES_PASSWORD}@postgres/mailserver
      REDIS_URL: redis://:${REDIS_PASSWORD}@redis:6379
      KAFKA_BOOTSTRAP_SERVERS: kafka:9092
      JWT_PRIVATE_KEY_PATH: /certs/jwt-private.pem
      JWT_PUBLIC_KEY_PATH: /certs/jwt-public.pem
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8081/health')"]
      interval: 30s
      timeout: 5s
      retries: 3

  filter:
    build:
      context: .
      dockerfile: services/filter/Dockerfile
    restart: unless-stopped
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
      kafka:
        condition: service_healthy
      migrate:
        condition: service_completed_successfully
    environment:
      DATABASE_URL: postgresql+asyncpg://mail:${POSTGRES_PASSWORD}@postgres/mailserver
      REDIS_URL: redis://:${REDIS_PASSWORD}@redis:6379
      KAFKA_BOOTSTRAP_SERVERS: kafka:9092
    healthcheck:
      # Filter is a Kafka consumer with no HTTP server. Check that the process is alive
      # by verifying PID 1 exists (the main filter process). For deeper health checks,
      # the filter service should write a heartbeat file (e.g., /tmp/filter-healthy)
      # updated on each successful Kafka poll cycle.
      test: ["CMD-SHELL", "test -f /tmp/filter-healthy && [ $(($(date +%s) - $(stat -c %Y /tmp/filter-healthy 2>/dev/null || echo 0))) -lt 60 ]"]
      interval: 30s
      timeout: 5s
      retries: 3
    # Scaling: docker compose up --scale filter=2
    deploy:
      replicas: 1

  api:
    build:
      context: .
      dockerfile: services/api/Dockerfile
    restart: unless-stopped
    ports:
      - "8080:8080"
    depends_on:
      auth:
        condition: service_healthy
    environment:
      DATABASE_URL: postgresql+asyncpg://mail:${POSTGRES_PASSWORD}@postgres/mailserver
      REDIS_URL: redis://:${REDIS_PASSWORD}@redis:6379
      KAFKA_BOOTSTRAP_SERVERS: kafka:9092
      AUTH_SERVICE_URL: http://auth:8081
      DEFAULT_LANGUAGE: ${DEFAULT_LANGUAGE:-en}
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8080/health')"]
      interval: 30s
      timeout: 5s
      retries: 3

  dashboard:
    build:
      context: .
      dockerfile: apps/dashboard/Dockerfile
      args:
        # VITE_API_URL is a build-time variable (Vite injects into import.meta.env at build time)
        # SPA runs in the browser, so Docker internal DNS (api:8080) cannot be used
        # nginx proxies /api/* to api:8080, so use a relative path
        VITE_API_URL: /api
    restart: unless-stopped
    ports:
      - "3000:80"
    depends_on:
      api:
        condition: service_started
    # NOTE: Dockerfile must include nginx.conf with:
    #   location /api/ { proxy_pass http://api:8080/; }
    #   location /auth/ { proxy_pass http://auth:8081/auth/; }
    # The dashboard calls both /api/* (Admin API) and /auth/* (login, refresh, OIDC callbacks).
    # Without the /auth/ proxy rule, dashboard authentication will fail in production.
    # NOTE: i18n locale files (ko.json, en.json) are bundled into the build artifact
    #   at build time. No runtime locale file mounting is needed.
    healthcheck:
      test: ["CMD-SHELL", "wget -qO /dev/null http://localhost:80 || exit 1"]
      interval: 30s
      timeout: 5s
      retries: 3

networks:
  default:
    name: mail-internal
    driver: bridge
    # Using 'default' network name means all services are automatically attached
    # without needing explicit 'networks: [mail-internal]' on each service

volumes:
  postgres-data:
  redis-data:
  kafka-data:
  dkim-keys:
```

> **NOTE (Environment Variable Conventions):**
> - Infrastructure connection info: `DATABASE_URL`, `REDIS_URL`, `KAFKA_BOOTSTRAP_SERVERS` — Docker Compose standard
> - App-level environment variables: `MAIL_` prefix (e.g., `MAIL_HOSTNAME`, `MAIL_LOG_LEVEL`) — using `pydantic-settings` `env_prefix`
> - `config.py`'s `BaseConfig` uses the `MAIL_` prefix pattern; infrastructure variables like DB URL are mapped directly without prefix
> - Business settings (mode, filter thresholds, etc.) are managed via the DB `server_config` table, not environment variables
> - **API key secrets are never stored in environment variables** — they exist only in the DB, hashed with Argon2id

---

## docker-compose.dev.yml (Development Override)

```yaml
services:
  postgres:
    ports:
      - "5432:5432"
    environment:
      POSTGRES_PASSWORD: devpassword

  redis:
    ports:
      - "6379:6379"

  smtp-inbound:
    build:
      context: .
      dockerfile: services/smtp-inbound/Dockerfile
      target: dev
    volumes:
      - ./services/smtp-inbound/src:/app/src:ro
      - ./libs/mail-common/src:/app/libs/mail-common/src:ro
    environment:
      MAIL_LOG_LEVEL: debug
      POSTGRES_PASSWORD: devpassword

  # Other services follow the same pattern: source mount + hot reload
```

For development: `docker compose -f docker-compose.yml -f docker-compose.dev.yml up`

---

## Dockerfile Template (Common for All Services)

```dockerfile
# ─── Builder ───
FROM python:3.12-slim AS builder
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock ./
COPY libs/mail-common/pyproject.toml libs/mail-common/
COPY services/<SERVICE>/pyproject.toml services/<SERVICE>/
RUN uv sync --frozen --no-dev --package <SERVICE_PACKAGE>

COPY libs/mail-common/src libs/mail-common/src
COPY services/<SERVICE>/src services/<SERVICE>/src

# ─── Runtime ───
FROM python:3.12-slim
WORKDIR /app
RUN groupadd -r mailserver && useradd -r -g mailserver mailserver
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/libs /app/libs
COPY --from=builder /app/services/<SERVICE>/src /app/src
ENV PATH="/app/.venv/bin:$PATH"
USER mailserver

# ─── Dev target (for docker-compose.dev.yml only) ───
FROM builder AS dev
CMD ["uv", "run", "--", "python", "-m", "<MODULE>", "--reload"]
```

---

## Port Mapping

| Port | Service | Protocol | Externally Exposed |
|------|---------|----------|--------------------|
| 25 | smtp-inbound | SMTP | Yes (inbound) |
| 587 | smtp-outbound | SMTP+STARTTLS | Yes (client submission) |
| 465 | smtp-outbound | SMTPS (implicit TLS, RFC 8314) | Yes (client submission) |
| 993 | imap | IMAPS | Yes (client read) |
| 8080 | api | HTTP | Yes (Admin API) |
| 3000 | dashboard | HTTP | Yes (Admin Dashboard) |
| 8081 | auth | HTTP | No (internal only) |
| 9092 | kafka | Kafka | No (internal only) |
| 5432 | postgres | PostgreSQL | No (dev only) |
| 6379 | redis | Redis | No (dev only) |

---

## Scaling

```bash
# Scale IMAP server to 3 instances
docker compose up --scale imap=3 -d

# Scale filter service to 2 instances
docker compose up --scale filter=2 -d
```

### Scaling Considerations
- **smtp-inbound (25):** Port 25 can only be bound once. Requires HAProxy/nginx in front.
- **imap (993):** Same issue. Requires an L4 proxy with TLS passthrough support.
- **filter:** Automatically distributed via consumer groups → no separate proxy needed.
- **auth:** Stateless → load balancer behind multiple instances.

---

## Environment Variables (.env)

> **TODO:** At implementation time, create a `.env.example` file at the repo root containing the items below.
> `.env` is included in `.gitignore`; `.env.example` is committed.

```bash
# .env (auto-loaded by docker compose)
POSTGRES_PASSWORD=change-me
REDIS_PASSWORD=change-me
MAIL_HOSTNAME=mail.mydomain.com
KAFKA_BOOTSTRAP_SERVERS=kafka:9092
KAFKA_KRAFT_CLUSTER_ID=MkU3OEVBNTcwNTJENDM2Qg  # Generate with kafka-storage.sh random-uuid

# Default fallback language for API responses (ko or en)
DEFAULT_LANGUAGE=en

# Initial admin account (used only when DB is empty; manage via dashboard afterwards)
MAIL_ADMIN_EMAIL=admin@mydomain.com
MAIL_ADMIN_PASSWORD=change-me-immediately

# Relay (optional)
RELAY_HOST=email-smtp.us-east-1.amazonaws.com
RELAY_PORT=587
RELAY_USERNAME=AKIA...
RELAY_PASSWORD=...

# OIDC (optional — can also be configured via dashboard UI)
# Storing in DB via dashboard is recommended, but env vars are supported for initial boot
# OIDC_GOOGLE_CLIENT_ID=xxx
# OIDC_GOOGLE_CLIENT_SECRET=xxx

# NOTE: API key secrets are NEVER stored in environment variables.
# They are generated per-user, hashed with Argon2id, and stored only in the database.
```

---

## Production Deployment Checklist

- [ ] Provision VPS + static IP
- [ ] Configure PTR (reverse DNS): IP → mail.mydomain.com
- [ ] DNS records:
  - A: `mail.mydomain.com` → IP
  - MX: `mydomain.com` → `mail.mydomain.com` (priority 10)
  - TXT (SPF): `v=spf1 ip4:YOUR_IP include:amazonses.com ~all`
  - TXT (DKIM): `default._domainkey.mydomain.com` → public key
  - TXT (DMARC): `_dmarc.mydomain.com` → `v=DMARC1; p=quarantine; rua=...`
- [ ] TLS certificate: `certbot certonly --standalone -d mail.mydomain.com`
- [ ] Write `.env` file (passwords, JWT secret, etc.)
  - Initial admin: `MAIL_ADMIN_EMAIL=admin@mydomain.com`, `MAIL_ADMIN_PASSWORD=change-me`
  - Set `DEFAULT_LANGUAGE=en` (or `ko`)
- [ ] Write `config.seed.yaml` (initial seed data; used only when DB is empty)
- [ ] Generate DKIM keys: `docker compose exec smtp-outbound mail-server generate-dkim`
- [ ] Firewall: open only ports 25, 587, 465, 993, 3000, 8080
- [ ] `docker compose up -d`
- [ ] Health checks: verify all services are healthy
- [ ] Test inbound mail (external → internal)
- [ ] Test outbound mail (internal → external)
- [ ] Test submission via port 465 implicit TLS (in addition to port 587 STARTTLS)
- [ ] Configure Thunderbird client + verify (using API key as app password)
- [ ] Certificate auto-renewal cron: `certbot renew --post-hook "docker compose restart smtp-inbound imap smtp-outbound"`
