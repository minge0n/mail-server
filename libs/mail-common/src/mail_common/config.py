"""Configuration management: pydantic-settings for infra, DB for business settings."""

from pathlib import Path
from typing import Any

import yaml
from pydantic_settings import BaseSettings


class BaseConfig(BaseSettings):
    """Base configuration loaded from environment variables.

    Infrastructure-level settings only (DB URL, Kafka, Redis, JWT, etc.).
    Business settings are managed via DB server_config table + Dashboard UI.
    """

    # Database
    database_url: str = "postgresql+asyncpg://mail:password@localhost/mailserver"

    # Redis
    redis_url: str = "redis://localhost:6379"

    # Kafka
    kafka_bootstrap_servers: str = "localhost:9092"

    # Auth service
    auth_service_url: str = "http://localhost:8081"

    # Server
    mail_hostname: str = "localhost"
    mail_log_level: str = "info"

    # Admin bootstrap (used only when DB is empty)
    mail_admin_email: str = ""
    mail_admin_password: str = ""

    # JWT (RS256)
    jwt_private_key_path: str = "/certs/jwt-private.pem"
    jwt_public_key_path: str = "/certs/jwt-public.pem"
    jwt_access_expiry: int = 900  # 15 minutes
    jwt_refresh_expiry: int = 604800  # 7 days
    jwt_issuer: str = "mail-server-auth"
    jwt_audience: str = "mail-server"

    # Default language
    default_language: str = "en"

    model_config = {"env_prefix": "", "case_sensitive": False}


def load_seed_data(path: str | Path) -> dict[str, Any]:
    """Load seed data from a YAML file.

    Args:
        path: Path to config.seed.yaml.

    Returns:
        Parsed YAML as a dictionary.
    """
    with open(path) as f:
        return yaml.safe_load(f) or {}
