# ─── Builder ───
FROM python:3.12-slim AS builder
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock ./
COPY libs/mail-common/pyproject.toml libs/mail-common/
COPY services/smtp-inbound/pyproject.toml services/smtp-inbound/
RUN uv sync --frozen --no-dev --package mail-smtp-inbound

COPY libs/mail-common/src libs/mail-common/src
COPY services/smtp-inbound/src services/smtp-inbound/src

# ─── Runtime ───
FROM python:3.12-slim
WORKDIR /app
RUN groupadd -r mailserver && useradd -r -g mailserver mailserver
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/libs /app/libs
COPY --from=builder /app/services/smtp-inbound/src /app/src
ENV PATH="/app/.venv/bin:$PATH"
USER mailserver
EXPOSE 25
CMD ["python", "-m", "smtp_inbound"]

# ─── Dev target (for docker-compose.dev.yml only) ───
FROM builder AS dev
CMD ["uv", "run", "--", "python", "-m", "smtp_inbound", "--reload"]
