import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_mfa_rotation_has_an_operational_cli_entrypoint():
    import tomllib
    from pathlib import Path

    project = tomllib.loads(
        (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )

    assert project["project"]["scripts"]["wa-rotate-mfa-secrets"] == (
        "app.modules.identity.service:rotate_mfa_secrets_cli"
    )


def test_settings_default_env_is_development():
    s = Settings(app_env="development")
    assert s.app_env == "development"
    assert s.secret_key is None  # 开发态不强制 secret


def test_production_without_secret_raises():
    with pytest.raises(ValidationError):
        Settings(app_env="production", database_url="mysql+pymysql://u:p@h/db")


def test_production_without_database_url_raises():
    # 显式传 None 高于环境变量优先级：即使进程环境中带 DATABASE_URL(如 CI)，
    # 生产缺库连接串仍必须拒绝启动
    with pytest.raises(ValidationError):
        Settings(app_env="production", secret_key="x", database_url=None)


def test_production_complete_is_ok():
    s = Settings(
        app_env="production",
        secret_key="x",
        database_url="mysql+pymysql://u:p@h/db",
        mfa_encryption_keys={"active": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"},
        mfa_active_key_id="active",
    )
    assert s.secret_key == "x"


def test_production_requires_active_mfa_encryption_key():
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            secret_key="x",
            database_url="mysql+pymysql://u:p@h/db",
            mfa_encryption_keys={"old": "old-key"},
            mfa_active_key_id="missing",
        )


def test_development_signing_secret_is_environment_scoped():
    assert Settings(app_env="test").signing_secret == "dev-insecure-test"


def test_configured_signing_secret_is_used():
    assert Settings(app_env="test", secret_key="session-key").signing_secret == "session-key"


def test_unknown_env_rejected():
    with pytest.raises(ValidationError):
        Settings(app_env="staging")
