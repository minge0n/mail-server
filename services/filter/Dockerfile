# ─── Builder ───
FROM python:3.12-slim AS builder
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Copy dependency metadata first for layer caching
COPY pyproject.toml uv.lock ./
COPY libs/mail-common/pyproject.toml libs/mail-common/
COPY services/filter/pyproject.toml services/filter/

# Install third-party deps only (cached layer)
RUN uv sync --frozen --no-dev --no-install-workspace --package mail-filter

# Copy source and build workspace packages as proper wheels
COPY libs/mail-common/src libs/mail-common/src
COPY services/filter/src services/filter/src
RUN uv sync --frozen --no-dev --no-editable --package mail-filter

# ─── Runtime ───
FROM python:3.12-slim AS runtime
WORKDIR /app
RUN groupadd -r mailserver && useradd -r -g mailserver mailserver
COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"
USER mailserver
CMD ["python", "-m", "filter_service"]

# ─── Dev target (for docker-compose.dev.yml only) ───
FROM builder AS dev
ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONPATH="/app/src:/app/libs/mail-common/src"
CMD ["python", "-m", "filter_service"]
