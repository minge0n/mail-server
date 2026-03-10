# ─── Builder ───
FROM python:3.12-slim AS builder
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Install build dependencies for python3-saml (xmlsec)
RUN apt-get update && apt-get install -y --no-install-recommends \
    pkg-config gcc libxml2-dev libxmlsec1-dev libxmlsec1-openssl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock ./
COPY libs/mail-common/pyproject.toml libs/mail-common/
COPY services/auth/pyproject.toml services/auth/
RUN uv sync --frozen --no-dev --package mail-auth

COPY libs/mail-common/src libs/mail-common/src
COPY services/auth/src services/auth/src

# ─── Runtime ───
FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    libxml2 libxmlsec1 libxmlsec1-openssl \
    && rm -rf /var/lib/apt/lists/*
RUN groupadd -r mailserver && useradd -r -g mailserver mailserver
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/libs /app/libs
COPY --from=builder /app/services/auth/src /app/src
ENV PATH="/app/.venv/bin:$PATH"
USER mailserver
EXPOSE 8081
CMD ["python", "-m", "auth_service"]

# ─── Dev target (for docker-compose.dev.yml only) ───
FROM builder AS dev
CMD ["uv", "run", "--", "python", "-m", "auth_service", "--reload"]
