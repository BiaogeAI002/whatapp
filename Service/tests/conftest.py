"""测试夹具：真实 MySQL（DATABASE_URL）+ 会话级 Alembic 迁移 + 逐用例清库 + 合成数据工厂。"""

import base64
import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from starlette.testclient import TestClient

from app import db
from app.core.config import Settings
from app.main import create_app

# 与迁移 head（rev5）相同的 22 张业务表（清库顺序无关：会话内已 SET FOREIGN_KEY_CHECKS=0）
_TABLES = (
    "auth_failure_counters",
    "auth_sessions",
    "member_roles",
    "role_permissions",
    "roles",
    "member_invitations",
    "tenant_domains",
    "memberships",
    "organizations",
    "menus",
    "permissions",
    "password_reset_tokens",
    "auth_challenges",
    "platform_sessions",
    "platform_member_roles",
    "platform_role_permissions",
    "platform_roles",
    "platform_memberships",
    "users",
    "tenants",
    "resource_grants",
    "job_runs",
)


def _url() -> str:
    # DB tests are optional locally but mandatory in the dedicated CI integration step.
    url = os.environ.get("DATABASE_URL")
    if not url:
        if os.environ.get("REQUIRE_MYSQL_TESTS") == "1":
            pytest.fail("REQUIRE_MYSQL_TESTS=1 requires DATABASE_URL")
        pytest.skip(
            "需要真实 MySQL；CI 独立 migration/integration job 通过 "
            "REQUIRE_MYSQL_TESTS=1 强制执行"
        )
    from sqlalchemy.engine import make_url

    schema = make_url(url).database or ""
    if not schema.endswith("_test"):
        pytest.fail("身份集成测试只允许连接以 _test 结尾的专用 MySQL schema")
    return url


@pytest.fixture(scope="session")
def db_engine():
    eng = db.make_engine(_url())

    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def migrated(db_engine):
    """会话级一次：跑真实 Alembic 迁移到 head——用迁移验证模型，不用 create_all。"""
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "migrations"))
    cfg.set_main_option("sqlalchemy.url", _url())
    command.upgrade(cfg, "head")
    names = set(inspect(db_engine).get_table_names())
    assert "auth_sessions" in names and "permissions" in names, "迁移未落表"
    yield


@pytest.fixture()
def clean_tables(db_engine, migrated):
    """每个用例前清空业务表：种子（permissions/menus/platform_roles 等）一并清掉，
    需要种子数据的用例须自行经工厂或 SQL 重建。
    TRUNCATE 为 DDL 隐式提交，外层事务非回滚保障：清库发生在用例开始前而非结束后，
    残留数据由下一个用例开头清掉。"""
    with db_engine.connect() as conn:
        conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=0")
        try:
            for t in _TABLES:
                conn.exec_driver_sql(f"TRUNCATE TABLE {t}")
        finally:
            conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=1")
            conn.commit()
    yield


def _rid() -> str:
    return str(uuid.uuid4())


def _ts(delta: timedelta = timedelta(0)) -> datetime:
    return (datetime.now(UTC) + delta).replace(tzinfo=None)


@pytest.fixture()
def make_tenant(clean_tables, db_engine):
    """合成租户工厂：创建即插入库中（返回行 dict 含 id）。全部虚构数据。"""

    def _make(**overrides):
        row = {
            "id": _rid(),
            "code": f"acme-{uuid.uuid4().hex[:8]}",
            "name": "ACME 测试合成",
            "description": None,
            "status": "active",
            "timezone": "Asia/Shanghai",
            "expires_at": None,
            "version": 1,
            "created_at": _ts(),
            "updated_at": _ts(),
        }
        unknown = overrides.keys() - row.keys()
        if unknown:
            # 拼错列名必须当场失败：静默丢弃会让用例在下游以费解方式失败甚至反向通过
            raise TypeError(f"未知列: {sorted(unknown)}")
        row.update(overrides)
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO tenants (id, created_at, updated_at, version, code, name,"
                    " description, status, timezone, expires_at)"
                    " VALUES (UNHEX(REPLACE(:id,'-','')), :created_at, :updated_at, :version,"
                    " :code, :name, :description, :status, :timezone, :expires_at)"
                ),
                row,
            )
        return row

    return _make


@pytest.fixture()
def make_user(clean_tables, db_engine):
    """合成用户工厂：创建即插入。password_hash 默认占位，MFA 相关用例自行覆盖。"""

    def _make(**overrides):
        row = {
            "id": _rid(),
            "email_normalized": f"u{uuid.uuid4().hex[:8]}@synth.cn",
            "password_hash": "seed-hash",
            "mfa_secret_ref": None,
            "disabled": False,
            "version": 1,
            "created_at": _ts(),
            "updated_at": _ts(),
        }
        unknown = overrides.keys() - row.keys()
        if unknown:
            # 拼错列名必须当场失败：静默丢弃会让用例在下游以费解方式失败甚至反向通过
            raise TypeError(f"未知列: {sorted(unknown)}")
        row.update(overrides)
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (id, created_at, updated_at, version, email_normalized,"
                    " password_hash, mfa_secret_ref, disabled)"
                    " VALUES (UNHEX(REPLACE(:id,'-','')), :created_at, :updated_at, :version,"
                    " :email_normalized, :password_hash, :mfa_secret_ref, :disabled)"
                ),
                row,
            )
        return row

    return _make


@pytest.fixture()
def make_organization(clean_tables, db_engine, make_tenant):
    """合成组织工厂：未给 tenant_id 时挂到新合成租户；生成列 parent_key/root_key 不进 INSERT。"""

    def _make(**overrides):
        row = {
            "tenant_id": None,
            "id": _rid(),
            "parent_id": None,
            "name": "组织-合成",
            "kind": "department",
            "enabled": True,
            "version": 1,
            "created_at": _ts(),
            "updated_at": _ts(),
        }
        unknown = overrides.keys() - row.keys()
        if unknown:
            # 拼错列名必须当场失败：静默丢弃会让用例在下游以费解方式失败甚至反向通过
            raise TypeError(f"未知列: {sorted(unknown)}")
        row.update(overrides)
        if row["tenant_id"] is None:
            row["tenant_id"] = make_tenant()["id"]
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO organizations (tenant_id, id, created_at, updated_at, version,"
                    " parent_id, name, kind, enabled)"
                    " VALUES (UNHEX(REPLACE(:tenant_id,'-','')), UNHEX(REPLACE(:id,'-','')),"
                    " :created_at, :updated_at, :version,"
                    " UNHEX(REPLACE(:parent_id,'-','')), :name, :kind, :enabled)"
                ),
                row,
            )
        return row

    return _make


@pytest.fixture()
def make_membership(clean_tables, db_engine, make_tenant, make_user):
    """合成成员工厂：未给 tenant_id/user_id 时自建合成租户与用户；organization_id 可空挂靠。"""

    def _make(**overrides):
        row = {
            "tenant_id": None,
            "id": _rid(),
            "user_id": None,
            "login_name": f"m{uuid.uuid4().hex[:8]}",
            "organization_id": None,
            "display_name": "成员-合成",
            "status": "invited",
            "authz_version": 1,
            "contact_phone_ciphertext": None,
            "version": 1,
            "created_at": _ts(),
            "updated_at": _ts(),
        }
        unknown = overrides.keys() - row.keys()
        if unknown:
            # 拼错列名必须当场失败：静默丢弃会让用例在下游以费解方式失败甚至反向通过
            raise TypeError(f"未知列: {sorted(unknown)}")
        row.update(overrides)
        if row["tenant_id"] is None:
            row["tenant_id"] = make_tenant()["id"]
        if row["user_id"] is None:
            row["user_id"] = make_user()["id"]
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO memberships (tenant_id, id, created_at, updated_at, version,"
                    " user_id, login_name, organization_id, display_name, status,"
                    " authz_version, contact_phone_ciphertext)"
                    " VALUES (UNHEX(REPLACE(:tenant_id,'-','')), UNHEX(REPLACE(:id,'-','')),"
                    " :created_at, :updated_at, :version, UNHEX(REPLACE(:user_id,'-','')),"
                    " :login_name, UNHEX(REPLACE(:organization_id,'-','')), :display_name,"
                    " :status, :authz_version, :contact_phone_ciphertext)"
                ),
                row,
            )
        return row

    return _make


@pytest.fixture()
def mfa_test_settings(monkeypatch):
    monkeypatch.setenv(
        "MFA_ENCRYPTION_KEYS",
        json.dumps(
            {
                "test-v1": base64.urlsafe_b64encode(bytes([17]) * 32)
                .decode()
                .rstrip("=")
            }
        ),
    )
    monkeypatch.setenv("MFA_ACTIVE_KEY_ID", "test-v1")


@pytest.fixture()
def mfa_keyring(mfa_test_settings):
    from app.modules.identity.mfa_secrets import SecretKeyring

    return SecretKeyring.from_settings(Settings(app_env="test"))


@pytest.fixture()
def client(clean_tables, mfa_test_settings):
    """应用测试客户端：create_app 不依赖请求级 DB 会话
    （服务层经 db.session() 自取，该会话工厂 Task 7 拟建）。"""
    app = create_app(Settings(app_env="test"))
    with TestClient(app) as c:
        yield c


# ---- 兼容旧用例：test_db_infra 以自管表方式验证底层类型往返，继续复用同一引擎 ----


@pytest.fixture(scope="session")
def engine(db_engine):
    """旧名别名：与 db_engine 同一引擎实例，避免双连接池；
    test_db_infra 改用 db_engine 后即可删除。"""
    return db_engine


@pytest.fixture()
def fresh_tables(engine):
    """每次用例给一个干净的声明基类：测试通过 T.__table__.create/drop 自管表生命周期。"""

    from sqlalchemy.orm import DeclarativeBase

    class _Holder(DeclarativeBase):
        pass

    yield _Holder
