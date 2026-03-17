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

# Install third-party deps only (cached layer)
RUN uv sync --frozen --no-dev --no-install-workspace --package mail-auth

COPY libs/mail-common/alembic.ini libs/mail-common/
COPY libs/mail-common/alembic libs/mail-common/alembic
COPY libs/mail-common/src libs/mail-common/src
COPY services/auth/src services/auth/src

# Copy source and build workspace packages as proper wheels
RUN uv sync --frozen --no-dev --no-editable --package mail-auth

# ─── Runtime ───
FROM python:3.12-slim AS runtime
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
ENV PATH="/app/.venv/bin:$PATH"
# Volume-mounted sources take priority over installed site-packages copy.
ENV PYTHONPATH="/app/src:/app/libs/mail-common/src"
CMD ["python", "-m", "auth_service"]
