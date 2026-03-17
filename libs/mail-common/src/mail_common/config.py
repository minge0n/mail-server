"""Configuration management: pydantic-settings for infra, DB for business settings."""

from pydantic_settings import BaseSettings


class BaseConfig(BaseSettings):
    """Base configuration loaded from environment variables.

    Infrastructure-level settings only (DB URL, Kafka, Redis, JWT, etc.).
    Business settings (hostname, language, admin account) are managed via
    the setup wizard and DB server_config table + Dashboard UI.
    """

    # Database
    database_url: str = "postgresql+asyncpg://mail:password@localhost/mailserver"

    # Redis
    redis_url: str = "redis://localhost:6379"

    # Kafka
    kafka_bootstrap_servers: str = "localhost:9092"

    # Auth service
    auth_service_url: str = "http://localhost:8081"

    # Logging
    mail_log_level: str = "info"

    # Environment (dev / staging / production)
    mail_env: str = "dev"

    # JWT (RS256)
    jwt_private_key_path: str = "/certs/jwt-private.pem"
    jwt_public_key_path: str = "/certs/jwt-public.pem"
    jwt_access_expiry: int = 900  # 15 minutes
    jwt_refresh_expiry: int = 604800  # 7 days
    jwt_issuer: str = "mail-server-auth"
    jwt_audience: str = "mail-server"

    model_config = {"env_prefix": "", "case_sensitive": False}
