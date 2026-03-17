"""Admin API — FastAPI application for the mail-server dashboard backend."""

import logging
import secrets
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select

from admin_api.middleware.i18n import I18nMiddleware
from admin_api.routes import (
    apikeys,
    config,
    domains,
    health,
    mailboxes,
    mailing_lists,
    metrics,
    oidc_providers,
    portal_me,
    queue,
    rbac,
    saml_providers,
    sending,
    setup,
    stats,
    suppressions,
    templates,
    unsubscribe,
    users,
    webhooks,
)
from mail_common.config import BaseConfig
from mail_common.database import create_engine, create_session_factory
from mail_common.kafka import create_producer
from mail_common.logging import setup_logging
from mail_common.models import ServerConfig
from mail_common.redis import create_redis_pool

logger = logging.getLogger(__name__)

CSRF_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

# Paths that are always accessible regardless of setup state.
_SETUP_ALLOWED_PREFIXES = ("/health", "/setup")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Startup/shutdown lifecycle: create DB engine, Redis pool, Kafka producer."""
    settings = BaseConfig()
    setup_logging("admin-api", level=settings.mail_log_level)

    # Database
    engine = create_engine(settings.database_url)
    session_factory = create_session_factory(engine)

    # Redis
    redis = create_redis_pool(settings.redis_url)

    # Kafka producer
    kafka_producer = await create_producer(settings.kafka_bootstrap_servers)

    # Store on app.state for dependency injection
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.redis = redis
    app.state.kafka_producer = kafka_producer
    app.state.settings = settings

    # Generate CSRF secret for this process lifetime
    app.state.csrf_secret = secrets.token_urlsafe(32)

    # Detect setup mode: query DB for system.setup_completed
    setup_completed = False
    try:
        async with session_factory() as session:
            result = await session.execute(
                select(ServerConfig.value).where(
                    ServerConfig.namespace == "system",
                    ServerConfig.key == "setup_completed",
                )
            )
            value = result.scalar_one_or_none()
            setup_completed = value is True
    except Exception:
        logger.warning("Could not query setup status — assuming setup not completed")

    app.state.setup_completed = setup_completed
    logger.info("Admin API started (setup_completed=%s)", setup_completed)
    yield

    # Shutdown
    await kafka_producer.stop()
    await redis.aclose()
    await engine.dispose()
    logger.info("Admin API stopped")


app = FastAPI(
    title="Mail Server Admin API",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS — allow dashboard origin
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def setup_guard_middleware(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
    """Block all non-setup/health traffic when setup has not been completed.

    If ``app.state.setup_completed`` is False, only ``/health*`` and ``/setup*``
    requests are allowed through.  Everything else receives 503 with a JSON body
    indicating that setup is required.
    """
    if not getattr(request.app.state, "setup_completed", False):
        path = request.url.path
        if not any(path.startswith(prefix) for prefix in _SETUP_ALLOWED_PREFIXES):
            return JSONResponse(
                status_code=503,
                content={"detail": "Setup not completed", "setup_required": True},
            )

    return await call_next(request)


@app.middleware("http")
async def csrf_middleware(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
    """CSRF protection via double-submit cookie pattern.

    On every response, set a CSRF-Token cookie (readable by JS).
    For state-changing methods, validate X-CSRF-Token header matches the cookie.
    Setup endpoints are exempt (no cookie exists before first visit).
    """
    # Validate on state-changing requests (exempt setup routes)
    if request.method not in CSRF_SAFE_METHODS:
        path = request.url.path
        if not path.startswith("/setup"):
            cookie_token = request.cookies.get("CSRF-Token")
            header_token = request.headers.get("X-CSRF-Token")
            if not cookie_token or not header_token or cookie_token != header_token:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "CSRF token missing or mismatch"},
                )

    response: Response = await call_next(request)

    # Set CSRF cookie on every response if not already present
    if "CSRF-Token" not in request.cookies:
        csrf_token = secrets.token_urlsafe(32)
        response.set_cookie(
            key="CSRF-Token",
            value=csrf_token,
            httponly=False,
            samesite="lax",
            secure=False,  # Set True in production behind TLS
            path="/",
        )

    return response


# I18n middleware
app.add_middleware(I18nMiddleware)

# Include routers
app.include_router(health.router)
app.include_router(setup.router)
app.include_router(config.router)
app.include_router(mailboxes.router)
app.include_router(domains.router)
app.include_router(users.router)
app.include_router(queue.router)
app.include_router(apikeys.router)
app.include_router(rbac.router)
app.include_router(metrics.router)
app.include_router(portal_me.router)
app.include_router(oidc_providers.router)
app.include_router(saml_providers.router)
app.include_router(sending.router)
app.include_router(webhooks.router)
app.include_router(templates.router)
app.include_router(suppressions.router)
app.include_router(stats.router)
app.include_router(mailing_lists.router)
app.include_router(unsubscribe.router)
