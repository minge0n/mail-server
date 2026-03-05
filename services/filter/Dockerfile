# ─── Builder ───
FROM python:3.12-slim AS builder
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock ./
COPY libs/mail-common/pyproject.toml libs/mail-common/
COPY services/filter/pyproject.toml services/filter/
RUN uv sync --frozen --no-dev --package mail-filter

COPY libs/mail-common/src libs/mail-common/src
COPY services/filter/src services/filter/src

# ─── Runtime ───
FROM python:3.12-slim
WORKDIR /app
RUN groupadd -r mailserver && useradd -r -g mailserver mailserver
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/libs /app/libs
COPY --from=builder /app/services/filter/src /app/src
ENV PATH="/app/.venv/bin:$PATH"
USER mailserver
CMD ["python", "-m", "filter_service"]

# ─── Dev target (for docker-compose.dev.yml only) ───
FROM builder AS dev
CMD ["uv", "run", "--", "python", "-m", "filter_service", "--reload"]
