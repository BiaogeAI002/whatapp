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

# 以 session 内 schema 不变为前提；夹具自建表必须在用例内 drop，否则会绕过后续所有清库。
_CLEAN_TABLES: tuple[str, ...] | None = None
_EXTRA_TABLES: set[str] = set()
_DB_URL: str | None = None  # DB 夹具真连过才非 None；结束态复查据此自建短连接

# 与运行时同一份显式密钥的唯一测试来源；见 `_test_signing_secret_env`。
TEST_SECRET_KEY = "test-signing-secret"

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


def _base_tables(conn) -> set[str]:
    """库内实际 BASE TABLE；alembic_version 不算业务表，必须排除。"""
    return set(
        conn.exec_driver_sql(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE' "
            "AND table_name <> 'alembic_version'"
        ).scalars().all()
    )


@pytest.fixture(scope="session")
def db_engine():
    global _DB_URL
    _DB_URL = _url()
    eng = db.make_engine(_DB_URL)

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
            # 清哪些表以库里实际存在的 BASE TABLE 为准，不用静态名单：
            # 静态名单曾漏掉 7 张表（consent_events / visitor_* / privacy_erase_* 等），
            # 表现为「单跑绿、整目录跑红」——前一条用例写的数据留给了后一条。
            # alembic_version 必须排除，否则迁移状态被清掉，后续用例全部失败。
            global _CLEAN_TABLES, _EXTRA_TABLES
            if _CLEAN_TABLES is None:
                found = _base_tables(conn)
                declared = set(db.Base.metadata.tables)
                missing = declared - found
                assert not missing, (
                    "迁移没有落库：模型里有、库里没有这些表 -> "
                    f"{sorted(missing)}（先确认 alembic upgrade head 真的跑到本库）"
                )
                # 库里多出来的表不算失败：fresh_tables 等夹具会在同一个库建临时表。
                _EXTRA_TABLES = found - declared
                _CLEAN_TABLES = tuple(sorted(found))
            for t in _CLEAN_TABLES:
                conn.exec_driver_sql(f"TRUNCATE TABLE {t}")
        finally:
            conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=1")
            conn.commit()
    yield


def pytest_terminal_summary(terminalreporter) -> None:
    """收尾复查：报告库内表清单与 metadata 声明集合的差集。

    本 hook 在用例失败、`--maxfail` 提前结束时同样执行：不读测试结果，只看库。
    三个方向的处置不同：起始态缺表 → assert 直接红；起始态多表 → 只报告；
    结束态多表/缺表 → 只报告，不 assert。因此：
    - 使用根 clean_tables 的目录，`起始多出表`/`结束态多出表`/`结束态缺失表` 三行都空才算干净；
    - 不使用该夹具的目录（如 contracts），只出结束态两行，两行都空即算干净。
    """
    if _CLEAN_TABLES is None:
        # 手工 -n（含 -n 1）时四行证据会静默消失，退出码仍是 0；这里必须显式打一行 SKIPPED。
        # 串行（numprocesses 为 None）与 -n 0（进程内跑）都不受影响，四行照常打印。
        processes = getattr(terminalreporter.config.option, "numprocesses", None)
        try:
            processes = int(processes) if processes is not None else None
        except (TypeError, ValueError):
            processes = None
        if processes is not None and processes >= 1:
            terminalreporter.write_line("[clean_tables] SKIPPED (xdist controller)")
            return
    if _CLEAN_TABLES is not None:
        terminalreporter.write_line(
            f"[clean_tables] 每例清表 {len(_CLEAN_TABLES)} 张（metadata "
            f"{len(db.Base.metadata.tables)} 张，已排除 alembic_version）"
        )
    # 起始态：清库缓存在首例算一次，这里只报告首例时库里多出来的表。
    # 没有 DB 用例时 cache 为 None，此时不打印这一行——打印 [] 会被读成「查过了、干净」。
    if _CLEAN_TABLES is not None:
        terminalreporter.write_line(f"[clean_tables] 起始多出表: {sorted(_EXTRA_TABLES)}")

    url = _DB_URL
    if url is None:
        return
    # 不复用 db_engine：此刻它已被 dispose，复用会抛 ResourceClosedError 并把
    # 汇总挤成 INTERNALERROR。这里自建一条短连接，查完立刻 dispose。
    try:
        eng = db.make_engine(url)
        try:
            with eng.connect() as conn:
                # 差集只跟 metadata 声明集合比：跟 _CLEAN_TABLES 缓存比永远相等。
                # 两个方向都算：多出表=夹具建表没 drop；缺失表=跑到中途 schema 被改坏。
                found_end = _base_tables(conn)
                declared = set(db.Base.metadata.tables)
                extra_end = found_end - declared
                missing_end = declared - found_end
        finally:
            eng.dispose()
    except Exception as exc:  # 吞掉异常等于假绿，必须打在汇总里
        terminalreporter.write_line(
            f"[clean_tables] 结束态复查=SKIPPED: {type(exc).__name__}: {exc}"
        )
        return
    terminalreporter.write_line(f"[clean_tables] 结束态多出表: {sorted(extra_end)}")
    terminalreporter.write_line(f"[clean_tables] 结束态缺失表: {sorted(missing_end)}")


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


@pytest.fixture(scope="session", autouse=True)
def _test_signing_secret_env():
    """测试签名密钥的唯一来源：写入进程环境，供 API、worker 与直接 new Settings() 共用。

    仓库已取消固定后备密钥，任何 Settings() 访问 signing_secret 都必须拿到显式值；
    会话级 fixture 让本地与干净 CI 用同一份测试密钥，避免各用例各写一份。
    """
    previous = os.environ.get("SECRET_KEY")
    os.environ["SECRET_KEY"] = TEST_SECRET_KEY
    try:
        yield TEST_SECRET_KEY
    finally:
        if previous is None:
            os.environ.pop("SECRET_KEY", None)
        else:
            os.environ["SECRET_KEY"] = previous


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


@pytest.fixture()
def make_platform_membership(clean_tables, db_engine, make_user):
    """合成平台成员工厂：创建即插入；user_id 缺省时自建合成用户。"""

    def _make(**overrides):
        row = {
            "id": _rid(),
            "user_id": None,
            "display_name": "平台成员-合成",
            "status": "active",
            "authz_version": 1,
            "version": 1,
            "created_at": _ts(),
            "updated_at": _ts(),
        }
        unknown = overrides.keys() - row.keys()
        if unknown:
            # 拼错列名必须当场失败：静默丢弃会让用例在下游以费解方式失败甚至反向通过
            raise TypeError(f"未知列: {sorted(unknown)}")
        row.update(overrides)
        if row["user_id"] is None:
            row["user_id"] = make_user()["id"]
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO platform_memberships (id, created_at, updated_at, version,"
                    " user_id, display_name, status, authz_version)"
                    " VALUES (UNHEX(REPLACE(:id,'-','')), :created_at, :updated_at, :version,"
                    " UNHEX(REPLACE(:user_id,'-','')), :display_name, :status, :authz_version)"
                ),
                row,
            )
        return row

    return _make


@pytest.fixture()
def make_support_request(clean_tables, db_engine, make_tenant, make_platform_membership):
    """合成支持申请工厂：tenant_id/support_user_id 缺省自建；JSON 数组列自动序列化。"""

    def _make(**overrides):
        row = {
            "tenant_id": None,
            "id": _rid(),
            "support_user_id": None,
            "requested_actions": ["members.read"],
            "requested_resource_scope": ["all"],
            "reason": "支持访问申请理由-合成",
            "expires_at": _ts(timedelta(hours=1)),
            "decision": "pending",
            "decided_by": None,
            "grant_id": None,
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
        if row["support_user_id"] is None:
            row["support_user_id"] = make_platform_membership()["id"]
        # JSON 列经裸 SQL 落库：list 入参序列化，str 视为已序列化 JSON 直接透传
        params = {}
        for key, value in row.items():
            params[key] = (
                json.dumps(value, ensure_ascii=False) if isinstance(value, list) else value
            )
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO support_access_requests (tenant_id, id, created_at, updated_at,"
                    " version, support_user_id, requested_actions, requested_resource_scope,"
                    " reason, expires_at, decision, decided_by, grant_id)"
                    " VALUES (UNHEX(REPLACE(:tenant_id,'-','')), UNHEX(REPLACE(:id,'-','')),"
                    " :created_at, :updated_at, :version,"
                    " UNHEX(REPLACE(:support_user_id,'-','')), :requested_actions,"
                    " :requested_resource_scope, :reason, :expires_at, :decision,"
                    " UNHEX(REPLACE(:decided_by,'-','')), UNHEX(REPLACE(:grant_id,'-','')))"
                ),
                params,
            )
        return row

    return _make


@pytest.fixture()
def make_support_grant(
    clean_tables, db_engine, make_tenant, make_platform_membership, make_membership
):
    """合成支持授权工厂：tenant/support_user 缺省自建；approved_by 缺省给同租户 M 面成员；
    revoked_at 传 datetime 即置撤销位（列是 DATETIME，透传不经 UNHEX），缺省 None=未撤销。"""

    def _make(**overrides):
        row = {
            "tenant_id": None,
            "id": _rid(),
            "support_user_id": None,
            "approved_by": None,
            "reason": "支持授权理由-合成",
            "allowed_actions": ["members.read"],
            "resource_scope": ["all"],
            "expires_at": _ts(timedelta(hours=2)),
            "revoked_at": None,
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
        if row["support_user_id"] is None:
            row["support_user_id"] = make_platform_membership()["id"]
        if row["approved_by"] is None:
            row["approved_by"] = make_membership(tenant_id=row["tenant_id"])["id"]
        # JSON 列经裸 SQL 落库：list 入参序列化，str 视为已序列化 JSON 直接透传
        params = {}
        for key, value in row.items():
            params[key] = (
                json.dumps(value, ensure_ascii=False) if isinstance(value, list) else value
            )
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO support_access_grants (tenant_id, id, created_at, updated_at,"
                    " version, support_user_id, approved_by, reason, allowed_actions,"
                    " resource_scope, expires_at, revoked_at)"
                    " VALUES (UNHEX(REPLACE(:tenant_id,'-','')), UNHEX(REPLACE(:id,'-','')),"
                    " :created_at, :updated_at, :version,"
                    " UNHEX(REPLACE(:support_user_id,'-','')), UNHEX(REPLACE(:approved_by,'-','')),"
                    " :reason, :allowed_actions, :resource_scope, :expires_at, :revoked_at)"
                ),
                params,
            )
        return row

    return _make
