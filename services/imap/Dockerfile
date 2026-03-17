# ─── Builder ───
FROM python:3.12-slim AS builder
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Copy dependency metadata first for layer caching
COPY pyproject.toml uv.lock ./
COPY libs/mail-common/pyproject.toml libs/mail-common/
COPY services/imap/pyproject.toml services/imap/

# Install third-party deps only (cached layer)
RUN uv sync --frozen --no-dev --no-install-workspace --package mail-imap

# Copy source and build workspace packages as proper wheels
COPY libs/mail-common/src libs/mail-common/src
COPY services/imap/src services/imap/src
RUN uv sync --frozen --no-dev --no-editable --package mail-imap

# ─── Runtime ───
FROM python:3.12-slim AS runtime
WORKDIR /app
RUN groupadd -r mailserver && useradd -r -g mailserver mailserver
COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"
USER mailserver
EXPOSE 993
CMD ["python", "-m", "imap_server"]

# ─── Dev target (for docker-compose.dev.yml only) ───
FROM builder AS dev
ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONPATH="/app/src:/app/libs/mail-common/src"
CMD ["python", "-m", "imap_server"]
