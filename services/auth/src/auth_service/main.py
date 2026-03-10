"""Auth service FastAPI application.

Handles authentication (local + API keys), JWT issuance, and admin bootstrap.
Runs on port 8081.

See .plans/00-mvp-dashboard.md (MVP-A) for specification.
"""

import asyncio
import contextlib
import logging
import signal
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI

from sqlalchemy import select

from auth_service.api import router
from auth_service.bootstrap import auto_create_admin, seed_config_data, seed_rbac_data
from mail_common.config import BaseConfig
from mail_common.database import create_engine, create_session_factory
from mail_common.logging import setup_logging
from mail_common.models.base import Base
from mail_common.models.oidc_provider import OidcProvider
from mail_common.models.saml_provider import SamlProvider as SamlProviderModel
from mail_common.redis import create_redis_pool

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# JWT key management
# ---------------------------------------------------------------------------


def _ensure_jwt_keys(config: BaseConfig) -> tuple[str, str]:
    """Load or generate RS256 JWT key pair.

    For development convenience, generates a key pair if the files don't exist.
    In production, mount pre-generated keys via volumes.

    Args:
        config: Application config with key file paths.

    Returns:
        (private_key_pem, public_key_pem) as strings.
    """
    private_path = Path(config.jwt_private_key_path)
    public_path = Path(config.jwt_public_key_path)

    if private_path.exists() and public_path.exists():
        private_key = private_path.read_text()
        public_key = public_path.read_text()
        logger.info("JWT keys loaded from %s and %s", private_path, public_path)
        return private_key, public_key

    logger.warning(
        "JWT key files not found at %s / %s — generating new key pair for development",
        private_path,
        public_path,
    )

    # Generate RSA 2048-bit key pair
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    private_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

    public_pem = (
        key.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("utf-8")
    )

    # Save for reuse across restarts (if directory is writable)
    try:
        private_path.parent.mkdir(parents=True, exist_ok=True)
        private_path.write_text(private_pem)
        public_path.write_text(public_pem)
        logger.info("JWT keys saved to %s and %s", private_path, public_path)
    except OSError:
        logger.warning("Cannot write JWT keys to disk — keys will be regenerated on restart")

    return private_pem, public_pem


# ---------------------------------------------------------------------------
# Identity provider loading from DB (OIDC + SAML)
# ---------------------------------------------------------------------------

# Reload interval for identity providers (seconds).
PROVIDER_RELOAD_INTERVAL = 60


async def load_oidc_providers_from_db(app: FastAPI) -> list[dict[str, Any]]:
    """Load active OIDC provider configs from the database.

    Reads OidcProvider rows, decrypts client secrets, and converts them
    to the dict format expected by OIDCProvider.__init__.

    Returns:
        List of provider config dicts, stored on app.state.oidc_providers.
    """
    session_factory = app.state.session_factory
    providers: list[dict[str, Any]] = []

    try:
        async with session_factory() as session:
            stmt = (
                select(OidcProvider)
                .where(OidcProvider.is_active.is_(True))
                .order_by(OidcProvider.display_order, OidcProvider.name)
            )
            result = await session.execute(stmt)
            rows = result.scalars().all()

            for row in rows:
                try:
                    client_secret = row.get_client_secret()
                except Exception:
                    logger.warning(
                        "Failed to decrypt client_secret for OIDC provider %s — skipping",
                        row.slug,
                    )
                    continue

                cfg: dict[str, Any] = {
                    "name": row.slug,
                    "display_name": row.name,
                    "issuer_url": row.issuer_url,
                    "client_id": row.client_id,
                    "client_secret": client_secret,
                    "scopes": row.scopes.split() if row.scopes else ["openid", "email", "profile"],
                    "redirect_uris": [],
                }

                if row.discovery_url:
                    cfg["discovery_url"] = row.discovery_url

                providers.append(cfg)

    except Exception:
        logger.exception("Failed to load OIDC providers from database")

    app.state.oidc_providers = providers
    logger.info("Loaded %d active OIDC provider(s) from database", len(providers))
    return providers


async def load_saml_providers_from_db(app: FastAPI) -> list[dict[str, Any]]:
    """Load active SAML provider configs from the database.

    Reads SamlProvider rows, instantiates SAMLProvider wrapper objects,
    and stores them on ``app.state.saml_providers`` as a list of dicts
    (each containing the slug, display_name, and ``_provider`` instance).

    Returns:
        List of provider config dicts stored on app.state.saml_providers.
    """
    from auth_service.providers.saml import SAMLProvider

    session_factory = app.state.session_factory
    config = app.state.config
    auth_service_url = getattr(config, "auth_service_url", "http://localhost:8081")
    providers: list[dict[str, Any]] = []

    try:
        async with session_factory() as session:
            stmt = (
                select(SamlProviderModel)
                .where(SamlProviderModel.is_active.is_(True))
                .order_by(SamlProviderModel.display_order, SamlProviderModel.name)
            )
            result = await session.execute(stmt)
            rows = result.scalars().all()

            for row in rows:
                try:
                    saml_provider = SAMLProvider(
                        model=row,
                        auth_service_url=auth_service_url,
                        redis=app.state.redis,
                    )
                    providers.append({
                        "slug": row.slug,
                        "display_name": row.name,
                        "_provider": saml_provider,
                    })
                except Exception:
                    logger.warning(
                        "Failed to initialise SAML provider %s — skipping",
                        row.slug,
                        exc_info=True,
                    )

    except Exception:
        logger.exception("Failed to load SAML providers from database")

    app.state.saml_providers = providers
    logger.info("Loaded %d active SAML provider(s) from database", len(providers))
    return providers


async def _provider_reload_task(app: FastAPI) -> None:
    """Background task that periodically reloads OIDC and SAML providers from DB."""
    while True:
        await asyncio.sleep(PROVIDER_RELOAD_INTERVAL)
        try:
            await load_oidc_providers_from_db(app)
        except Exception:
            logger.exception("Error reloading OIDC providers")
        try:
            await load_saml_providers_from_db(app)
        except Exception:
            logger.exception("Error reloading SAML providers")


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan: startup and shutdown logic.

    Startup:
    1. Load config from env vars.
    2. Create async DB engine + session factory.
    3. Create Redis pool.
    4. Load or generate JWT key pair.
    5. Create DB tables (dev convenience — production uses Alembic migrations).
    6. Seed RBAC roles/policies if roles table empty.
    7. Seed server_config if empty.
    8. Auto-create admin user if users table empty + env vars set.

    Shutdown:
    - Dispose DB engine.
    - Close Redis pool.
    """
    # --- Config ---
    config = BaseConfig()
    app.state.config = config

    setup_logging("auth", level=config.mail_log_level)
    logger.info("Auth service starting...")

    # --- Database ---
    engine = create_engine(config.database_url)
    session_factory = create_session_factory(engine)
    app.state.engine = engine
    app.state.session_factory = session_factory

    # Create tables in dev mode (production should use Alembic)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    logger.info("Database connected: %s", config.database_url.split("@")[-1])

    # --- Redis ---
    redis = create_redis_pool(config.redis_url)
    app.state.redis = redis
    logger.info("Redis connected: %s", config.redis_url)

    # --- Kafka producer (optional at MVP — only needed for config changes) ---
    kafka_producer = None
    try:
        from mail_common.kafka import create_producer

        kafka_producer = await create_producer(config.kafka_bootstrap_servers)
        logger.info("Kafka producer started: %s", config.kafka_bootstrap_servers)
    except Exception:
        logger.warning("Kafka producer unavailable — config change events will not be published")
    app.state.kafka_producer = kafka_producer

    # --- JWT keys ---
    private_key, public_key = _ensure_jwt_keys(config)
    app.state.jwt_private_key = private_key
    app.state.jwt_public_key = public_key

    # --- Bootstrap ---
    async with session_factory() as session:
        try:
            await seed_rbac_data(session)
            await session.commit()
        except Exception:
            await session.rollback()
            logger.exception("Failed to seed RBAC data")

    async with session_factory() as session:
        try:
            seed_path = Path("config.seed.yaml")
            await seed_config_data(session, seed_path if seed_path.exists() else None)
            await session.commit()
        except Exception:
            await session.rollback()
            logger.exception("Failed to seed config data")

    async with session_factory() as session:
        try:
            await auto_create_admin(session, config)
            await session.commit()
        except Exception:
            await session.rollback()
            logger.exception("Failed to bootstrap admin user")

    # --- Load identity providers from DB ---
    await load_oidc_providers_from_db(app)
    await load_saml_providers_from_db(app)

    # Start background task to reload identity providers periodically
    provider_reload_handle = asyncio.create_task(_provider_reload_task(app))

    logger.info("Auth service ready on port 8081")

    # --- SIGTERM handling ---
    shutdown_event = asyncio.Event()

    def _handle_sigterm(*_: object) -> None:
        logger.info("SIGTERM received, initiating graceful shutdown...")
        shutdown_event.set()

    loop = asyncio.get_running_loop()
    with contextlib.suppress(NotImplementedError):
        # Windows doesn't support add_signal_handler
        loop.add_signal_handler(signal.SIGTERM, _handle_sigterm)

    yield

    # --- Shutdown ---
    logger.info("Auth service shutting down...")

    # Cancel identity provider reload background task
    provider_reload_handle.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await provider_reload_handle

    if kafka_producer is not None:
        await kafka_producer.stop()

    await redis.aclose()
    await engine.dispose()

    logger.info("Auth service stopped")


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------


def create_app() -> FastAPI:
    """Create the FastAPI application."""
    app = FastAPI(
        title="Mail Server Auth Service",
        version="0.1.0",
        lifespan=lifespan,
    )

    # Include auth routes
    app.include_router(router)

    # Health endpoint
    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "healthy", "service": "auth"}

    return app


app = create_app()
