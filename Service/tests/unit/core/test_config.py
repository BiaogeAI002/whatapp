import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_mfa_rotation_has_an_operational_script_entrypoint():
    import tomllib
    from pathlib import Path

    service_root = Path(__file__).resolve().parents[3]
    project = tomllib.loads((service_root / "pyproject.toml").read_text(encoding="utf-8"))

    assert "scripts" not in project["project"]
    script = service_root / "scripts" / "rotate_mfa_secrets.py"
    assert script.exists()
    assert "rotate_mfa_secrets_cli" in script.read_text(encoding="utf-8")


def test_settings_default_env_is_development(monkeypatch):
    # 默认值测试不读取开发机 `.env`，也不继承进程里的 SECRET_KEY，避免外部环境覆盖模型默认值。
    monkeypatch.delenv("SECRET_KEY", raising=False)
    s = Settings(app_env="development", _env_file=None)
    assert s.app_env == "development"
    assert s.secret_key is None  # 开发态不强制 secret


def test_production_without_secret_raises(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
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
        files_private_dir="/srv/wa/private-files",
        mfa_encryption_keys={"active": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"},
        mfa_active_key_id="active",
    )
    assert s.secret_key == "x"


def test_production_stdout_logging_does_not_require_absolute_log_dir():
    s = Settings(
        app_env="production",
        secret_key="x",
        database_url="mysql+pymysql://u:p@h/db",
        files_private_dir="/srv/wa/private-files",
        mfa_encryption_keys={"active": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"},
        mfa_active_key_id="active",
    )
    assert s.log_output == "stdout"


def test_production_requires_absolute_private_file_dir():
    with pytest.raises(ValidationError, match="files_private_dir must be absolute"):
        Settings(
            app_env="production",
            secret_key="x",
            database_url="mysql+pymysql://u:p@h/db",
            files_private_dir="runtime/private-files",
            mfa_encryption_keys={
                "active": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
            },
            mfa_active_key_id="active",
        )


def test_production_requires_active_mfa_encryption_key():
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            secret_key="x",
            database_url="mysql+pymysql://u:p@h/db",
            mfa_encryption_keys={"old": "old-key"},
            mfa_active_key_id="missing",
        )


def test_signing_secret_requires_explicit_configuration(monkeypatch):
    # 进程环境里可能已有测试夹具注入的 SECRET_KEY；缺配置用例必须显式清掉，
    # 不能只靠 `_env_file=None`（它只跳过 .env，不跳过进程变量）。
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(ValueError, match="secret_key is required"):
        _ = Settings(app_env="test", _env_file=None).signing_secret
    assert (
        Settings(app_env="test", secret_key="explicit", _env_file=None).signing_secret
        == "explicit"
    )


def test_message_recovery_delay_is_bounded():
    assert Settings(app_env="test").message_recovery_delay_seconds == 120
    assert (
        Settings(
            app_env="test",
            message_recovery_delay_seconds=30,
        ).message_recovery_delay_seconds
        == 30
    )
    assert (
        Settings(
            app_env="test",
            message_recovery_delay_seconds=3600,
        ).message_recovery_delay_seconds
        == 3600
    )
    for invalid in (29, 3601):
        with pytest.raises(ValidationError):
            Settings(
                app_env="test",
                message_recovery_delay_seconds=invalid,
            )


def test_provider_message_reconciliation_settings_are_bounded():
    defaults = Settings(app_env="test")
    assert defaults.message_provider_reconciliation_batch_size == 20
    assert defaults.message_provider_reconciliation_retry_seconds == 300

    for invalid in (0, 101):
        with pytest.raises(ValidationError):
            Settings(
                app_env="test",
                message_provider_reconciliation_batch_size=invalid,
            )
    for invalid in (29, 86_401):
        with pytest.raises(ValidationError):
            Settings(
                app_env="test",
                message_provider_reconciliation_retry_seconds=invalid,
            )


def test_domain_verification_dns_settings_are_bounded():
    defaults = Settings(app_env="test")
    assert defaults.domain_verification_dns_nameservers is None
    assert defaults.domain_verification_dns_port == 53
    assert defaults.domain_verification_dns_timeout_seconds == 5.0

    for invalid in (0, 65_536):
        with pytest.raises(ValidationError):
            Settings(
                app_env="test",
                domain_verification_dns_port=invalid,
            )
    for invalid in (0.09, 30.01):
        with pytest.raises(ValidationError):
            Settings(
                app_env="test",
                domain_verification_dns_timeout_seconds=invalid,
            )


def test_configured_signing_secret_is_used():
    assert Settings(app_env="test", secret_key="session-key").signing_secret == "session-key"


def test_unknown_env_rejected():
    with pytest.raises(ValidationError):
        Settings(app_env="staging")
