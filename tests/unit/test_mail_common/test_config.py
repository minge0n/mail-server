"""Unit tests for mail_common.config module — BaseConfig and seed data loading."""

import pytest

from mail_common.config import BaseConfig, load_seed_data

# ===================================================================
# BaseConfig defaults
# ===================================================================


@pytest.mark.unit
class TestBaseConfigDefaults:
    """Verify default values for all BaseConfig fields."""

    def test_database_url(self) -> None:
        cfg = BaseConfig()
        assert cfg.database_url == "postgresql+asyncpg://mail:password@localhost/mailserver"

    def test_redis_url(self) -> None:
        cfg = BaseConfig()
        assert cfg.redis_url == "redis://localhost:6379"

    def test_kafka_bootstrap_servers(self) -> None:
        cfg = BaseConfig()
        assert cfg.kafka_bootstrap_servers == "localhost:9092"

    def test_auth_service_url(self) -> None:
        cfg = BaseConfig()
        assert cfg.auth_service_url == "http://localhost:8081"

    def test_mail_hostname(self) -> None:
        cfg = BaseConfig()
        assert cfg.mail_hostname == "localhost"

    def test_mail_log_level(self) -> None:
        cfg = BaseConfig()
        assert cfg.mail_log_level == "info"

    def test_admin_email_empty(self) -> None:
        cfg = BaseConfig()
        assert cfg.mail_admin_email == ""

    def test_admin_password_empty(self) -> None:
        cfg = BaseConfig()
        assert cfg.mail_admin_password == ""

    def test_jwt_private_key_path(self) -> None:
        cfg = BaseConfig()
        assert cfg.jwt_private_key_path == "/certs/jwt-private.pem"

    def test_jwt_public_key_path(self) -> None:
        cfg = BaseConfig()
        assert cfg.jwt_public_key_path == "/certs/jwt-public.pem"

    def test_jwt_access_expiry(self) -> None:
        cfg = BaseConfig()
        assert cfg.jwt_access_expiry == 900  # 15 minutes

    def test_jwt_refresh_expiry(self) -> None:
        cfg = BaseConfig()
        assert cfg.jwt_refresh_expiry == 604800  # 7 days

    def test_jwt_issuer(self) -> None:
        cfg = BaseConfig()
        assert cfg.jwt_issuer == "mail-server-auth"

    def test_jwt_audience(self) -> None:
        cfg = BaseConfig()
        assert cfg.jwt_audience == "mail-server"

    def test_default_language(self) -> None:
        cfg = BaseConfig()
        assert cfg.default_language == "en"


# ===================================================================
# BaseConfig from env
# ===================================================================


@pytest.mark.unit
class TestBaseConfigFromEnv:
    def test_override_via_constructor(self) -> None:
        cfg = BaseConfig(
            database_url="postgresql+asyncpg://test:test@db/test",
            jwt_access_expiry=1800,
            default_language="ko",
        )
        assert cfg.database_url == "postgresql+asyncpg://test:test@db/test"
        assert cfg.jwt_access_expiry == 1800
        assert cfg.default_language == "ko"

    def test_model_config(self) -> None:
        """Ensure env_prefix is empty and case-insensitive."""
        assert BaseConfig.model_config.get("env_prefix") == ""
        assert BaseConfig.model_config.get("case_sensitive") is False


# ===================================================================
# load_seed_data
# ===================================================================


@pytest.mark.unit
class TestLoadSeedData:
    def test_load_valid_yaml(self, tmp_path: object) -> None:
        from pathlib import Path

        p = Path(str(tmp_path)) / "config.seed.yaml"
        p.write_text(
            "server:\n"
            "  mode: both\n"
            "  hostname: mail.example.com\n"
            "domains:\n"
            "  - name: example.com\n"
            "  - name: test.org\n"
        )
        data = load_seed_data(p)
        assert data["server"]["mode"] == "both"
        assert data["server"]["hostname"] == "mail.example.com"
        assert len(data["domains"]) == 2
        assert data["domains"][0]["name"] == "example.com"

    def test_load_empty_yaml(self, tmp_path: object) -> None:
        from pathlib import Path

        p = Path(str(tmp_path)) / "empty.yaml"
        p.write_text("")
        data = load_seed_data(p)
        assert data == {}

    def test_load_yaml_with_nested_structures(self, tmp_path: object) -> None:
        from pathlib import Path

        p = Path(str(tmp_path)) / "nested.yaml"
        p.write_text(
            "filters:\n"
            "  spam_threshold: 5.0\n"
            "  quarantine_threshold: 3.0\n"
            "  weights:\n"
            "    spf: 1.0\n"
            "    dkim: 1.5\n"
            "    rbl: 2.0\n"
        )
        data = load_seed_data(p)
        assert data["filters"]["spam_threshold"] == 5.0
        assert data["filters"]["weights"]["dkim"] == 1.5

    def test_load_nonexistent_file_raises(self) -> None:
        with pytest.raises(FileNotFoundError):
            load_seed_data("/nonexistent/path/config.seed.yaml")

    def test_load_yaml_with_list_at_root(self, tmp_path: object) -> None:
        """YAML files with a list at root should return the list (not a dict),
        but load_seed_data returns {} for non-dict / None results via `or {}`."""
        from pathlib import Path

        p = Path(str(tmp_path)) / "list.yaml"
        p.write_text("- item1\n- item2\n")
        # yaml.safe_load returns a list, but `or {}` won't apply since the list is truthy
        data = load_seed_data(p)
        # A list is truthy, so it passes through `or {}`
        assert isinstance(data, list)
        assert data == ["item1", "item2"]

    def test_load_yaml_with_string_path(self, tmp_path: object) -> None:
        from pathlib import Path

        p = Path(str(tmp_path)) / "str_path.yaml"
        p.write_text("key: value\n")
        data = load_seed_data(str(p))
        assert data["key"] == "value"
