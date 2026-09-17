import pytest
from pydantic import ValidationError

from app.core.config import Settings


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
    s = Settings(app_env="production", secret_key="x", database_url="mysql+pymysql://u:p@h/db")
    assert s.secret_key == "x"


def test_unknown_env_rejected():
    with pytest.raises(ValidationError):
        Settings(app_env="staging")
