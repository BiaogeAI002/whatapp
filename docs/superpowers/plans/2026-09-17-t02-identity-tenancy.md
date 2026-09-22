# T02 身份与租户 Implementation Plan（DOC05，P1）

> **执行状态说明**：下方 Task 1-9 的代码块是原始 TDD 演练稿，不是最终 schema 或当前完成标记；以文件结构地图中的当前文件、Task 状态表及对应实现/测试为准。特别是 rev2 是保留的历史迁移，最终物理合同以模型和 rev3 对齐迁移为准；邀请 `role_ids` 为 JSON，计数列为 `INT UNSIGNED`。challenge API 值是一次性 capability，数据库独立 row ID 不出接口，`challenge_hash` 保存 capability SHA-256；pending MFA envelope 的 AAD 仍绑定内部 challenge row ID。不得照旧草稿重建实现。
>
> **范围批准记录**：DOC06 已于 2026-09-17 批准 T02-P1。当前只实施租户 M 面及身份数据基础；P 面平台登录/bootstrap、组织/角色管理、S 支持访问和管理前端仍属于 P2-P5。

**Goal:** 落地 T02 第一相位（P1）：契约形状对齐 + 身份数据地基 + M 面认证闭环（登录/MFA/me/退出/CSRF + restricted 会话），让 AC01.01/AC01.02 的 M 面路径可自动化验收。

**Architecture:** 模块化单体内按 ARCHITECTURE §4 组织（`app/modules/identity/` 的 models/service/schemas/api + 带租户仓储），SQLAlchemy 2.0 同步会话跑在 FastAPI 线程池；库内只存 token 哈希与 Argon2 密码哈希，TOTP 秘钥以版本化 AES-256-GCM envelope 存入 `*_secret_ref`，用户 AAD 绑定 user_id，pending challenge AAD 绑定内部 auth_challenges.id（API capability 只存 challenge_hash）。加密 keyring 由部署 Secret Store 注入环境（示例配置只用于本地测试），数据库只存 key ID/nonce/ciphertext，不存主密钥或明文；轮换期间保留旧 key 解密，批量重封装、清理过期 pending secret，并在 user/challenge remaining 均归零后方可移除旧 key。数据库用隔离 MySQL 8.4 测试 schema（名以 `_test` 结尾；不连接开发/生产 schema），迁移与测试由 CI 强制运行；响应形状对齐 OPENAPI-31（`{"data":...,"trace_id"}` / `{"error":{...},"trace_id"}`）。

**Tech Stack:** FastAPI + SQLAlchemy 2.0 + Alembic + PyMySQL（已有）；argon2-cffi（密码哈希）、pyotp（TOTP MFA）、cryptography AES-GCM；pytest + Starlette TestClient；MySQL 8.4。

**依据规格：** `docs/architecture/DATA-MODEL-SPEC.md`（DOC03，物理决定 D01-D12、O1-O12、L1-L7）、`docs/api/OPENAPI-31.json`（DOC04，API01 组）、`docs/architecture/STATES.md`（SM01/SM02）、`docs/architecture/CODE-FLOWS.md`（WF01/WF02）、`docs/quality/ACCEPTANCE.md`（AC01.01-AC01.03）。DEC01/02/03/11 已批准。

---

## 阶段路线（其余相位为独立计划文件，另行落盘，不在此文件占位）

| 相位 | 内容 | 状态 |
| --- | --- | --- |
| P1（本文件） | 契约形状对齐、DB 基建、G/T 身份表、Alembic rev2/rev3、认证闭环 M 面 | in_progress；数据库与 HTTP 验收未确认 |
| P2 | platform-auth 全套、首个 P 运维初始化 CLI、tenants/domains P 面 | 待写计划 |
| P3 | organizations/members/invitations/roles/permissions/menus/resource-grants | 待写计划 |
| P4 | support-access 三面、settings 族、audit/notification/job/outbox | 待写计划 |
| P5 | admin 前端登录接线 + sessions/switch-tenant 管理面 | 待写计划 |

## P1 文件结构地图

| 文件 | 职责 | 任务 |
| --- | --- | --- |
| `Service/app/core/errors.py`（修改） | 封套输出形状改契约 `ErrorBody`；业务码语义保留 | T1 |
| `Service/app/contracts/schemas.py`（修改） | 增 SingleEnvelope/ListEnvelope/ErrorBody（error 内嵌 Error）与 PageMeta 游标分页 | T1 |
| `Service/pyproject.toml`（修改） | 依赖 + argon2-cffi、pyotp；uv.lock 同步 | T2 |
| `Service/app/db.py`（新建） | engine/Session/Base；DATABASE_URL 必须配置才可访问数据库 | T2 |
| `Service/app/core/db_types.py`（新建） | BINARY(16) UUID 列类型 | T2 |
| `Service/app/modules/identity/models.py`（新建） | P1 G/T 表模型（DATA-MODEL-SPEC §3.1/§3.2 子集） | T3 |
| `Service/migrations/versions/<rev>_t02_identity_base.py`（新建） | Alembic rev2：全表 DDL + 种子（显式命名约束 D11、生成列 O2/O5） | T4 |
| `Service/migrations/env.py`（修改） | target_metadata 接 Base.metadata | T4 |
| `Service/tests/conftest.py`（新建） | MySQL `_test` schema 夹具：迁移 up、隔离清理、client 工厂；CI 未配置 DB 时 fail closed | T5 |
| `Service/app/modules/identity/security.py`（新建） | Argon2 哈希、TOTP、会话令牌哈希、CSRF HMAC | T6 |
| `Service/app/modules/identity/mfa_secrets.py`（新建） | 带 key-id 的 AES-256-GCM envelope、AAD 绑定、读旧/写新 key 与轮换 | T6/T7 |
| `Service/app/modules/identity/schemas.py`（新建） | identity DTO（SessionView 等，对齐 OPENAPI-31）与请求体 | T7 |
| `Service/app/modules/identity/service.py`（新建） | 登录/MFA/会话创建的领域服务（事务、业务码、restricted） | T7/T8 |
| `Service/app/modules/identity/api.py`（新建） | tenant `/auth` routes；session reads use M cookie, first-time enrollment uses one-time O challenge | T8 |
| `Service/app/main.py`（修改） | 挂载 identity router | T8 |
| `Service/tests/test_envelope_shape.py`（新建） | 契约形状回归测试 | T1 |
| `Service/tests/test_identity_security.py`（新建） | 安全原语测试 | T6 |
| `Service/tests/test_auth_api.py`（新建） | AC01.01/AC01.02 tenant M-face API 与真实 MySQL 集成矩阵 | T8/T9 |
| `Service/tests/conftest.py` | `mfa_keyring` test-only fixture；密钥通过 monkeypatch 注入、不落仓库 | T5 |
| `Service/migrations/versions/4f3a2c91d6e8_t02_identity_contract_alignment.py`（新建） | 向前迁移邀请 JSON/FK、O2 单 root unique-null 守卫、MFA ascii_bin 与无符号计数器；历史数据预检 | T4 |

---

### Task 1: 响应形状对齐契约（ErrorBody 与数据包装器）

**Files:**
- Modify: `Service/app/contracts/schemas.py`
- Modify: `Service/app/core/errors.py`
- Test: `Service/tests/test_envelope_shape.py`（新建）
- Modify: `Service/tests/test_app.py`、`Service/tests/test_envelope_consistency.py`、`Service/tests/test_openapi_lock.py`（随形状更新的断言）

**背景（业务）**：OPENAPI-31/API-CONTRACT §1 规定所有响应包 `{"data":…,"trace_id"}` 或 `{"error":{code,message,details},"trace_id"}`；T01 骨架响应是裸 ErrorEnvelope。不改形状就开工，前端拿不到封套字段——这是地基对齐，先于一切业务。

- [ ] **Step 1: 写失败测试**

`Service/tests/test_envelope_shape.py`：

```python
"""契约形状：错误体 {"error":{...},"trace_id"}；trace_id == X-Request-ID 头。"""

from starlette.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def make_client():
    return TestClient(create_app(Settings(app_env="test")))


def test_404_error_body_wrapped_with_trace_id():
    client = make_client()
    resp = client.get("/no-such-route")
    assert resp.status_code == 404
    body = resp.json()
    assert set(body) == {"error", "trace_id"}
    assert set(body["error"]) == {"code", "message", "details"}
    assert body["error"]["code"] == "not_found"
    assert "message" in body["error"]
    assert body["trace_id"] == resp.headers["X-Request-ID"]


def test_404_wrapped_for_post_json_body():
    client = make_client()
    resp = client.post("/no-such-route", json={"a": 1})
    body = resp.json()
    assert body["error"]["code"] == "not_found"  # 未知路由仍 404
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd Service && uv run pytest tests/test_envelope_shape.py -v --no-cov`
Expected: FAIL（现有响应体无 `error`/`trace_id` 外层——现有 404 返回裸 `{code,message,details,request_id}`）

- [ ] **Step 3: schemas.py 增加契约形状模型**

`Service/app/contracts/schemas.py` 追加（不动既有类；导入行改 `from pydantic import BaseModel, Field`）：

```python
class ErrorDetail(BaseModel):
    """字段级错误细节：field 定位、reason 业务原因。"""

    field: str
    reason: str | None = None


class Error(BaseModel):
    """传输层错误体：request_id 以顶层 trace_id 出现，不在 error 内重复。"""

    code: str
    message: str
    details: list[ErrorDetail] | None = None


# 业务错误体：外层 error + trace_id，不回显 secret
class ErrorBody(BaseModel):
    error: Error
    trace_id: UUID


class SingleEnvelope(BaseModel, Generic[T]):
    """单资源成功包装：data + trace_id。"""

    data: T
    trace_id: str


class PageMeta(BaseModel):
    """游标分页元数据：limit 1-100，next_cursor 为空表示没有下一页。"""

    limit: int = Field(ge=1, le=100)
    next_cursor: str | None = None


class ListEnvelope(BaseModel, Generic[T]):
    """列表成功包装：data + 分页 + trace_id。"""

    data: list[T]
    page: PageMeta
    trace_id: str
```

- [ ] **Step 4: errors.py 输出改契约形状**

`Service/app/core/errors.py` 修改 `_envelope`（函数体替换为）：

```python
def _envelope(
    request: Request, status_code: int, code: str, message: str, details=None
) -> JSONResponse:
    # 错误一律契约形状：外层 error + trace_id（trace_id 与 X-Request-ID 同源）
    inner = ErrorEnvelope(
        code=code, message=message, details=details, request_id=get_request_id()
    ).model_dump()
    body = {"error": {k: inner[k] for k in ("code", "message", "details")}, "trace_id": inner["request_id"]}
    return JSONResponse(status_code=status_code, content=body)
```

导入行不变（`ErrorEnvelope` 已在文件内导入）。

- [ ] **Step 5: 更新旧断言**

`Service/tests/test_app.py`：`test_404_uses_envelope` 改为
`assert body["error"]["code"] == "not_found"`、
`assert body["trace_id"] == resp.headers["X-Request-ID"]`；
`test_app_error_handler_returns_envelope` 改
`assert json.loads(resp.body)["error"]["code"] == "conflict"`。
`Service/tests/test_envelope_consistency.py`：`json.loads(resp.body)` 的断言改取 `body["error"]`，整包形状用 `ErrorBody.model_validate(body)` 校验；`trace_id` 是 UUID 并与 `X-Request-ID` 一致。
`Service/tests/test_openapi_lock.py`：不动（锁工件由运行时 OpenAPI 生成，形状是响应体层，不进入 OpenAPI schema——注意此点，若 FAIL 则把 422 响应示例同步到 OPENAPI-31 后再重导出锁工件）。

- [ ] **Step 6: 跑全套确认通过**

Run: `cd Service && uv run pytest --no-cov -q && uv run ruff check app tests scripts && uv run mypy app`
Expected: 全部 PASS、ruff/mypy 干净。

- [ ] **Step 7: 提交**

```bash
git add Service/app/contracts/schemas.py Service/app/core/errors.py Service/tests/
git commit -m "refactor: align envelope output with contract ErrorBody shape"
```

---

### Task 2: 数据库基建与二进制 UUID 列类型

**Files:**
- Create: `Service/app/db.py`
- Create: `Service/app/core/db_types.py`
- Modify: `Service/pyproject.toml`、`Service/uv.lock`
- Test: `Service/tests/test_db_infra.py`（新建）

- [ ] **Step 1: 写失败测试**

`Service/tests/test_db_infra.py`：

```python
"""数据库基建：UUID 列类型往返与引擎拒绝无配置访问。"""
import uuid

from sqlalchemy import Column, select

from app.core.db_types import UUIDBinary
from app import db


def test_uuid_binary_roundtrip(engine, fresh_tables):
    class T(fresh_tables):
        __tablename__ = "t_uuid_roundtrip"
        id = Column(UUIDBinary(), primary_key=True)

    from sqlalchemy.orm import Session

    with Session(engine) as s:
        raw = str(uuid.uuid4())
        s.execute(T.__table__.insert().values(id=raw))
        (got,) = s.execute(select(T.id)).one()
        assert got == raw
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd Service && uv run pytest tests/test_db_infra.py -v`
Expected: FAIL（`app.db` 与 `app.core.db_types` 不存在；`engine`/`fresh_tables` fixture 缺失）

- [ ] **Step 3: 写 db_types.py**

`Service/app/core/db_types.py`：

```python
"""BINARY(16) UUID 列：库内 16 字节，Python 侧 str(uuid)；API 出标准字符串（DATA-MODEL-SPEC D01）。"""
import uuid

from sqlalchemy import BINARY, TypeDecorator


class UUIDBinary(TypeDecorator):
    impl = BINARY(16)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return (uuid.UUID(value) if isinstance(value, str) else value).bytes

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return str(uuid.UUID(bytes=value))
```

- [ ] **Step 4: 写 db.py**

`Service/app/db.py`：

```python
"""数据库会话与引擎。生产用 Settings.database_url；测试指向真实 MySQL 8.4 测试库。"""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker


class Base(DeclarativeBase):
    """全部业务模型基类；alembic env.py 以 Base.metadata 生成迁移。"""


def make_engine(url: str):
    return create_engine(url, pool_pre_ping=True, echo=False)


def make_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
```

- [ ] **Step 5: pyproject 增加依赖并同步锁**

`Service/pyproject.toml` `dependencies` 追加两行（保持排序）：

```toml
    "argon2-cffi>=23.1",
    "pyotp>=2.9",
```

Run: `cd Service && uv sync && git status --short`
Expected: `uv.lock` 变更 + 无其他文件。

- [ ] **Step 6: conftest 提供 engine/fresh_tables fixture（随 T5 补全，此处最小版）**

`Service/tests/conftest.py`：

```python
"""测试夹具：真实 MySQL + 事务回滚式清理。DATABASE_URL 必须指向测试库。"""
import os

import pytest
from sqlalchemy import create_engine, event, text


def _test_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.exit("DATABASE_URL 未配置：身份测试需要真实 MySQL（本地 make up；CI 由服务容器提供）")
    return url


@pytest.fixture(scope="session")
def engine():
    url = _test_url()
    from app import db

    eng = db.make_engine(url)

    @event.listens_for(eng, "connect")
    def _fk_on(dbapi_conn, _):
        dbapi_conn.execute("SET FOREIGN_KEY_CHECKS=0")

    yield eng
    eng.dispose()


@pytest.fixture()
def fresh_tables(engine):
    """每次用例建全新线程表集合：由测试通过 T.__table__.create(engine) 自建后删除。"""
    from sqlalchemy.orm import DeclarativeBase

    created = []

    class _Holder(DeclarativeBase):
        pass

    yield _Holder
```

- [ ] **Step 7: 跑测试确认通过**

Run: `cd Service && DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_t02_identity_test uv run pytest tests/test_db_infra.py -v`
Expected: PASS（需本地 MySQL 已 `make up`；CI 由 mysql 服务容器提供同地址）

- [ ] **Step 8: 提交**

```bash
git add Service/app/db.py Service/app/core/db_types.py Service/tests/conftest.py Service/tests/test_db_infra.py Service/pyproject.toml Service/uv.lock
git commit -m "feat: db engine, BINARY(16) uuid type and real-mysql test fixtures"
```

---
### Task 3: P1 身份表模型（G 11 表 + T 8 表）

**Files:**
- Create: `Service/app/modules/identity/__init__.py`（空）
- Create: `Service/app/modules/identity/models.py`
- Test: `Service/tests/test_identity_models.py`（新建）

**背景（业务）**：数据是身份与租户的地基。表结构以 DATA-MODEL-SPEC §3.1/§3.2 为唯一标准；模型必须与 Task 4 迁移逐列一致（列类型/可空/默认/约束名），不一致即迁移-模型漂移。

- [ ] **Step 1: 写失败测试**

`Service/tests/test_identity_models.py`：

```python
"""身份模型：列规格与 DATA-MODEL-SPEC 一致；复合租户主键生效。"""
from app.modules.identity import models as m


def test_tenants_pk_uq():
    assert m.Tenant.__table__.primary_key.columns.keys() == ["id"]
    uq_names = {c.name for c in m.Tenant.__table__.constraints if getattr(c, "name", "").startswith("uq_")}
    assert "uq_tenants_code" in uq_names


def test_memberships_composite_tenant_pk():
    cols = m.Membership.__table__.primary_key.columns.keys()
    assert cols == ["tenant_id", "id"]
    uq_names = {c.name for c in m.Membership.__table__.constraints if getattr(c, "name", "").startswith("uq_")}
    assert {"uq_memberships_tenant_user", "uq_memberships_tenant_login"} <= uq_names


def test_auth_sessions_access_mode_check():
    checks = [c for c in m.AuthSession.__table__.constraints if getattr(c, "name", "") == "chk_auth_sessions_access_mode"]
    assert len(checks) == 1


def test_organizations_root_generated_column():
    cols = {c.name: c for c in m.Organization.__table__.columns}
    assert "parent_key" in cols
    assert cols["parent_key"].computed is not None  # 同父名称唯一的 STORED key
    assert cols["root_key"].computed is not None  # 不同名称的第二个 root 也必须冲突
    assert "uq_organizations_single_root" in uq_names(m.Organization.__table__)
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd Service && uv run pytest tests/test_identity_models.py -v --no-cov`
Expected: FAIL（模块不存在）

- [ ] **Step 3: 写 models.py**

`Service/app/modules/identity/models.py`：

```python
"""身份与租户表模型（P1）：结构以 DATA-MODEL-SPEC §3.1/§3.2 为准。G=平台域，T=租户域。"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Computed, ForeignKey, ForeignKeyConstraint, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import VARBINARY, VARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app import db
from app.core.db_types import UUIDBinary


def _utcnow() -> datetime:
    """库内统一存 UTC 无时区时间（DATA-MODEL-SPEC D02）。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _new_id() -> str:
    return str(uuid.uuid4())


# 可变实体公共列：id/created_at/updated_at/version
class IDMixin:
    id: Mapped[str] = mapped_column(UUIDBinary(), primary_key=True, default=_new_id)
    created_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6), nullable=False, default=_utcnow, onupdate=_utcnow
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


# 租户业务表公共列：tenant_id 进复合主键（D07），tenant_id 永不入公开 DTO
class TenantIDMixin:
    tenant_id: Mapped[str] = mapped_column(UUIDBinary(), primary_key=True)


class Tenant(Base, IDMixin):
    """租户（G）：企业租户主体；归档不级联删业务。"""

    __tablename__ = "tenants"
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="active")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        UniqueConstraint("code", name="uq_tenants_code"),
        CheckConstraint("status in ('active','suspended','expired','archived')", name="chk_tenants_status"),
    )


class User(Base, IDMixin):
    """用户（G）：仅身份凭据；email 规范化后小写存储，无隐式平台/租户权限。"""

    __tablename__ = "users"
    email_normalized: Mapped[str] = mapped_column(String(254), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    mfa_secret_ref: Mapped[str | None] = mapped_column(String(255))
    disabled: Mapped[bool] = mapped_column(nullable=False, default=False)
    __table_args__ = (
        UniqueConstraint("email_normalized", name="uq_users_email"),
        Index("ix_users_disabled", "disabled"),
    )


class PlatformMembership(Base, IDMixin):
    """平台成员（G）：只有显式平台角色才能调 P 接口；停用撤销其 P 与 S 会话。"""

    __tablename__ = "platform_memberships"
    user_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("users.id", name="fk_platform_memberships_user"), nullable=False
    )
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="active")
    authz_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_platform_memberships_user"),
        CheckConstraint("status in ('active','disabled')", name="chk_platform_memberships_status"),
    )


class PlatformRole(Base, IDMixin):
    """平台角色（G）：部署初始化批准集合，运行时不开放自建。"""

    __tablename__ = "platform_roles"
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    enabled: Mapped[bool] = mapped_column(nullable=False, default=True)
    __table_args__ = (UniqueConstraint("code", name="uq_platform_roles_code"),)


class PlatformRolePermission(Base, IDMixin):
    """平台角色-权限（G）：不得授予 tenant.message.read 等租户正文权限。"""

    __tablename__ = "platform_role_permissions"
    role_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("platform_roles.id", name="fk_platform_role_permissions_role"), nullable=False
    )
    permission_code: Mapped[str] = mapped_column(String(100), nullable=False)
    __table_args__ = (UniqueConstraint("role_id", "permission_code", name="uq_platform_role_permissions_role_perm"),)


class PlatformMemberRole(Base, IDMixin):
    """平台成员-角色（G）。"""

    __tablename__ = "platform_member_roles"
    platform_membership_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("platform_memberships.id", name="fk_platform_member_roles_member"), nullable=False
    )
    role_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("platform_roles.id", name="fk_platform_member_roles_role"), nullable=False
    )
    __table_args__ = (UniqueConstraint("platform_membership_id", "role_id", name="uq_platform_member_roles_member_role"),)


class PlatformSession(Base, IDMixin):
    """平台会话（G）：独立 platform Cookie/audience；M Cookie 不能换 P。"""

    __tablename__ = "platform_sessions"
    platform_membership_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("platform_memberships.id", name="fk_platform_sessions_member"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(VARCHAR(64, collation="ascii_bin"), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="active")
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False, default=_utcnow)
    authz_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_platform_sessions_token"),
        Index("ix_platform_sessions_status_expires", "status", "expires_at"),
        CheckConstraint("status in ('active','revoked','expired')", name="chk_platform_sessions_status"),
    )


class AuthChallenge(Base, IDMixin):
    """登录/MFA 挑战（G）：audience 区分租户/平台；challenge 不是有权限的会话。"""

    __tablename__ = "auth_challenges"
    user_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("users.id", name="fk_auth_challenges_user"), nullable=False
    )
    audience: Mapped[str] = mapped_column(String(12), nullable=False)
    tenant_id: Mapped[str | None] = mapped_column(UUIDBinary())  # platform 受众必须 NULL（服务层）
    subject_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    challenge_hash: Mapped[str] = mapped_column(VARCHAR(64, collation="ascii_bin"), nullable=False)
    purpose: Mapped[str] = mapped_column(String(16), nullable=False)
    pending_secret_ref: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        UniqueConstraint("challenge_hash", name="uq_auth_challenges_hash"),
        Index("ix_auth_challenges_user_status", "user_id", "status"),
        Index("ix_auth_challenges_expires", "expires_at"),
        CheckConstraint("audience in ('platform','tenant')", name="chk_auth_challenges_audience"),
        CheckConstraint("purpose in ('login','mfa_enrollment')", name="chk_auth_challenges_purpose"),
        CheckConstraint("status in ('pending','consumed','expired','locked')", name="chk_auth_challenges_status"),
    )


class PasswordResetToken(Base, IDMixin):
    """重置令牌（G）：token 只存哈希；原子消费（L3）防重放。"""

    __tablename__ = "password_reset_tokens"
    user_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("users.id", name="fk_password_reset_tokens_user"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(VARCHAR(64, collation="ascii_bin"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (UniqueConstraint("token_hash", name="uq_password_reset_tokens_hash"),)


class Permission(Base, IDMixin):
    """权限字典（G）：code 唯一，受部署版本控制；仅种子可增。"""

    __tablename__ = "permissions"
    code: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    __table_args__ = (UniqueConstraint("code", name="uq_permissions_code"),)


class Menu(Base, IDMixin):
    """菜单字典（G）：菜单不替代授权；parent_code 空为根。"""

    __tablename__ = "menus"
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    parent_code: Mapped[str | None] = mapped_column(String(80))
    route_name: Mapped[str] = mapped_column(String(100), nullable=False)
    permission_code: Mapped[str | None] = mapped_column(String(100))
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    __table_args__ = (
        UniqueConstraint("code", name="uq_menus_code"),
        UniqueConstraint("route_name", name="uq_menus_route"),
    )


class Membership(Base, IDMixin, TenantIDMixin):
    """成员（T）：同租户内 login_name/email 登录都解析到同一成员；停用传播失权。"""

    __tablename__ = "memberships"
    user_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("users.id", name="fk_memberships_user"), nullable=False
    )
    login_name: Mapped[str] = mapped_column(String(80), nullable=False)
    organization_id: Mapped[str | None] = mapped_column(UUIDBinary())
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="invited")
    authz_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    contact_phone_ciphertext: Mapped[str | None] = mapped_column(String(512))
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", name="uq_memberships_tenant_user"),
        UniqueConstraint("tenant_id", "login_name", name="uq_memberships_tenant_login"),
        Index("ix_memberships_tenant_status", "tenant_id", "status"),
        ForeignKeyConstraint(["tenant_id", "organization_id"], ["organizations.tenant_id", "organizations.id"], name="fk_memberships_org"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_memberships_tenant"),
        CheckConstraint("status in ('invited','active','disabled','removed')", name="chk_memberships_status"),
    )


class Organization(Base, IDMixin, TenantIDMixin):
    """组织（T）：root_key unique-null 守卫单 root；parent_key/name 约束兄弟名称（O2）。"""

    __tablename__ = "organizations"
    parent_id: Mapped[str | None] = mapped_column(UUIDBinary())
    parent_key: Mapped[str] = mapped_column(
        String(32), Computed("COALESCE(HEX(parent_id), '_root_')", persisted=True), nullable=False
    )
    root_key: Mapped[int | None] = mapped_column(
        mysql.INTEGER(unsigned=True),
        Computed("IF(parent_id IS NULL, 1, NULL)", persisted=True),
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    enabled: Mapped[bool] = mapped_column(nullable=False, default=True)
    __table_args__ = (
        UniqueConstraint("tenant_id", "parent_key", "name", name="uq_organizations_parent_name"),
        UniqueConstraint("tenant_id", "root_key", name="uq_organizations_single_root"),
        ForeignKeyConstraint(["tenant_id", "parent_id"], ["organizations.tenant_id", "organizations.id"], name="fk_organizations_parent"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_organizations_tenant"),
        CheckConstraint("kind in ('department','agency')", name="chk_organizations_kind"),
    )


class TenantDomain(Base, IDMixin, TenantIDMixin):
    """租户域名（T）：host 全局唯一；未验证不得承载公开内容。"""

    __tablename__ = "tenant_domains"
    host: Mapped[str] = mapped_column(String(253), nullable=False)
    verification_hash: Mapped[str | None] = mapped_column(VARCHAR(64, collation="ascii_bin"))
    verified_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    enabled: Mapped[bool] = mapped_column(nullable=False, default=False)
    __table_args__ = (
        UniqueConstraint("host", name="uq_tenant_domains_host"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_tenant_domains_tenant"),
    )


class MemberInvitation(Base, IDMixin, TenantIDMixin):
    """成员邀请（T）：token 只存哈希；接受事务内才授予仍有效角色。"""

    __tablename__ = "member_invitations"
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    login_name: Mapped[str] = mapped_column(String(80), nullable=False)
    organization_id: Mapped[str | None] = mapped_column(UUIDBinary())
    role_ids_json: Mapped[str] = mapped_column(String(200), nullable=False)  # JSON 数组字符串（DOC04 白名单校验在 API 层）
    token_hash: Mapped[str] = mapped_column(VARCHAR(64, collation="ascii_bin"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_member_invitations_hash"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_member_invitations_tenant"),
    )


class AuthSession(Base, IDMixin, TenantIDMixin):
    """M 会话（T）：restricted 只给悬挂/过期租户的允许清单；token 只存哈希。"""

    __tablename__ = "auth_sessions"
    user_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("users.id", name="fk_auth_sessions_user"), nullable=False
    )
    membership_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    token_hash: Mapped[str] = mapped_column(VARCHAR(64, collation="ascii_bin"), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="active")
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False, default=_utcnow)
    authz_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    access_mode: Mapped[str] = mapped_column(String(10), nullable=False, default="normal")
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_auth_sessions_token"),
        Index("ix_auth_sessions_tenant_member_status", "tenant_id", "membership_id", "status"),
        ForeignKeyConstraint(["tenant_id", "id"], ["memberships.tenant_id", "memberships.id"], name="fk_auth_sessions_membership"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_auth_sessions_tenant"),
        CheckConstraint("status in ('active','revoked','expired')", name="chk_auth_sessions_status"),
        CheckConstraint("access_mode in ('normal','restricted')", name="chk_auth_sessions_access_mode"),
    )


class Role(Base, IDMixin, TenantIDMixin):
    """角色（T）：系统保留角色禁止普通删除（服务层）。"""

    __tablename__ = "roles"
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    enabled: Mapped[bool] = mapped_column(nullable=False, default=True)
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_roles_tenant_name"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_roles_tenant"),
    )


class RolePermission(Base, IDMixin, TenantIDMixin):
    """角色-权限（T）。"""

    __tablename__ = "role_permissions"
    role_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    permission_code: Mapped[str] = mapped_column(String(100), nullable=False)
    __table_args__ = (
        UniqueConstraint("tenant_id", "role_id", "permission_code", name="uq_role_permissions_tenant_role_perm"),
        ForeignKeyConstraint(["tenant_id", "role_id"], ["roles.tenant_id", "roles.id"], name="fk_role_permissions_role"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_role_permissions_tenant"),
    )


class MemberRole(Base, IDMixin, TenantIDMixin):
    """成员-角色（T）。"""

    __tablename__ = "member_roles"
    membership_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    role_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    __table_args__ = (
        UniqueConstraint("tenant_id", "membership_id", "role_id", name="uq_member_roles_tenant_member_role"),
        ForeignKeyConstraint(["tenant_id", "membership_id"], ["memberships.tenant_id", "memberships.id"], name="fk_member_roles_membership"),
        ForeignKeyConstraint(["tenant_id", "role_id"], ["roles.tenant_id", "roles.id"], name="fk_member_roles_role"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_member_roles_tenant"),
    )
```

- [ ] **Step 4: 跑测试确认通过**

Run: `cd Service && uv run pytest tests/test_identity_models.py -v --no-cov && uv run ruff check app`
Expected: PASS、ruff 干净（mysql dialect 类型需在 venv 内可用——SQLAlchemy 已含）

- [ ] **Step 5: 提交**

```bash
git add Service/app/modules/identity/__init__.py Service/app/modules/identity/models.py Service/tests/test_identity_models.py
git commit -m "feat: identity G/T table models per DATA-MODEL-SPEC"
```

---

### Task 4: Alembic rev2 全表迁移与种子

**Files:**
- Create: `Service/migrations/versions/<rev>_t02_identity_base.py`（alembic 生成后替换为下述全文）
- Modify: `Service/migrations/env.py`（target_metadata 接通）

- [ ] **Step 1: env.py 接 metadata**

`Service/migrations/env.py`：把 `target_metadata = None` 一行替换为：

```python
from app import db  # noqa: E402
from app.modules.identity import models as _identity_models  # noqa: F401  模型注册进 Base.metadata

target_metadata = db.Base.metadata  # T02+：迁移以模型 metadata 为准
```

- [ ] **Step 2: 生成空修订并跑迁移（当前应失败验证接线）**

Run: `cd Service && DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_t02_identity_test uv run alembic revision -m "t02 identity base" && DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_t02_identity_test uv run alembic upgrade head`
Expected: upgrade 输出 `Running upgrade  -> <rev>`（空 revision 可跑通——验证 env.py 接线无语法/导入错）

- [ ] **Step 3: 替换迁移文件为完整 DDL + 种子**

把新生成的 `<rev>_t02_identity_base.py` 全文替换为：

```python
"""t02 identity base: G/T 身份表 + 平台种子（DATA-MODEL-SPEC §3.1/§3.2）

Revision ID: <rev>
Revises: 91fc1cc2c8c1
Create Date: 2026-09-17
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = '<rev>'
down_revision: Union[str, None] = '91fc1cc2c8c1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PID = mysql.BINARY(16)
TS = mysql.DATETIME(fsp=6)


def upgrade() -> None:
    # ---- G 表 ----
    op.create_table(
        "tenants",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("description", sa.String(500)),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("expires_at", TS),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_tenants_code"),
        sa.CheckConstraint("status in ('active','suspended','expired','archived')", name="chk_tenants_status"),
    )
    op.create_table(
        "users",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("email_normalized", sa.String(254), nullable=False),
        sa.Column("password_hash", mysql.VARCHAR(255, collation="ascii_bin"), nullable=False),  # D04 哈希列统一 ascii_bin（与模型一致）
        sa.Column("mfa_secret_ref", sa.String(255)),
        sa.Column("disabled", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email_normalized", name="uq_users_email"),
    )
    op.create_index("ix_users_disabled", "users", ["disabled"])
    op.create_table(
        "platform_memberships",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("user_id", PID, nullable=False),
        sa.Column("display_name", sa.String(80), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("authz_version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_platform_memberships_user"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_platform_memberships_user"),
        sa.CheckConstraint("status in ('active','disabled')", name="chk_platform_memberships_status"),
    )
    op.create_table(
        "platform_roles",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("code", sa.String(80), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_platform_roles_code"),
    )
    op.create_table(
        "platform_role_permissions",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("role_id", PID, nullable=False),
        sa.Column("permission_code", sa.String(100), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("role_id", "permission_code", name="uq_platform_role_permissions_role_perm"),
        sa.ForeignKeyConstraint(["role_id"], ["platform_roles.id"], name="fk_platform_role_permissions_role"),
    )
    op.create_table(
        "platform_member_roles",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("platform_membership_id", PID, nullable=False),
        sa.Column("role_id", PID, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("platform_membership_id", "role_id", name="uq_platform_member_roles_member_role"),
        sa.ForeignKeyConstraint(["platform_membership_id"], ["platform_memberships.id"], name="fk_platform_member_roles_member"),
        sa.ForeignKeyConstraint(["role_id"], ["platform_roles.id"], name="fk_platform_member_roles_role"),
    )
    op.create_table(
        "platform_sessions",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("platform_membership_id", PID, nullable=False),
        sa.Column("token_hash", mysql.VARCHAR(64, collation="ascii_bin"), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("last_seen_at", TS, nullable=False),
        sa.Column("authz_version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_platform_sessions_token"),
        sa.ForeignKeyConstraint(["platform_membership_id"], ["platform_memberships.id"], name="fk_platform_sessions_member"),
        sa.CheckConstraint("status in ('active','revoked','expired')", name="chk_platform_sessions_status"),
    )
    op.create_index("ix_platform_sessions_status_expires", "platform_sessions", ["status", "expires_at"])
    op.create_table(
        "auth_challenges",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("user_id", PID, nullable=False),
        sa.Column("audience", sa.String(12), nullable=False),
        sa.Column("tenant_id", PID),
        sa.Column("subject_id", PID, nullable=False),
        sa.Column("challenge_hash", mysql.VARCHAR(64, collation="ascii_bin"), nullable=False),
        sa.Column("purpose", sa.String(16), nullable=False),
        sa.Column("pending_secret_ref", sa.String(255)),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("consumed_at", TS),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("challenge_hash", name="uq_auth_challenges_hash"),
        sa.CheckConstraint("audience in ('platform','tenant')", name="chk_auth_challenges_audience"),
        sa.CheckConstraint("purpose in ('login','mfa_enrollment')", name="chk_auth_challenges_purpose"),
        sa.CheckConstraint("status in ('pending','consumed','expired','locked')", name="chk_auth_challenges_status"),
    )
    op.create_index("ix_auth_challenges_user_status", "auth_challenges", ["user_id", "status"])
    op.create_index("ix_auth_challenges_expires", "auth_challenges", ["expires_at"])
    op.create_table(
        "password_reset_tokens",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("user_id", PID, nullable=False),
        sa.Column("token_hash", mysql.VARCHAR(64, collation="ascii_bin"), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("consumed_at", TS),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_password_reset_tokens_hash"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_password_reset_tokens_user"),
    )
    op.create_table(
        "permissions",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("description", sa.String(255), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_permissions_code"),
    )
    op.create_table(
        "menus",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("code", sa.String(80), nullable=False),
        sa.Column("parent_code", sa.String(80)),
        sa.Column("route_name", sa.String(100), nullable=False),
        sa.Column("permission_code", sa.String(100)),
        sa.Column("sort", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_menus_code"),
        sa.UniqueConstraint("route_name", name="uq_menus_route"),
    )
    # ---- T 表（复合租户主键，D07）----
    op.create_table(
        "organizations",
        sa.Column("tenant_id", PID, nullable=False),
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("parent_id", PID),
        sa.Column("parent_key", sa.String(32), sa.Computed("COALESCE(HEX(parent_id), '_root_')", persisted=True), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("tenant_id", "parent_key", "name", name="uq_organizations_parent_name"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_organizations_tenant"),
        sa.CheckConstraint("kind in ('department','agency')", name="chk_organizations_kind"),
    )
    op.create_table(
        "memberships",
        sa.Column("tenant_id", PID, nullable=False),
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("user_id", PID, nullable=False),
        sa.Column("login_name", sa.String(80), nullable=False),
        sa.Column("organization_id", PID),
        sa.Column("display_name", sa.String(80), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("authz_version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("contact_phone_ciphertext", sa.String(512)),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_memberships_tenant_user"),
        sa.UniqueConstraint("tenant_id", "login_name", name="uq_memberships_tenant_login"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_memberships_tenant"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_memberships_user"),
        sa.ForeignKeyConstraint(["tenant_id", "organization_id"], ["organizations.tenant_id", "organizations.id"], name="fk_memberships_org"),
        sa.CheckConstraint("status in ('invited','active','disabled','removed')", name="chk_memberships_status"),
    )
    op.create_index("ix_memberships_tenant_status", "memberships", ["tenant_id", "status"])
    op.create_table(
        "tenant_domains",
        sa.Column("tenant_id", PID, nullable=False),
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("host", sa.String(253), nullable=False),
        sa.Column("verification_hash", mysql.VARCHAR(64, collation="ascii_bin")),
        sa.Column("verified_at", TS),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("host", name="uq_tenant_domains_host"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_tenant_domains_tenant"),
    )
    op.create_table(
        "member_invitations",
        sa.Column("tenant_id", PID, nullable=False),
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("login_name", sa.String(80), nullable=False),
        sa.Column("organization_id", PID),
        sa.Column("role_ids_json", sa.String(200), nullable=False),
        sa.Column("token_hash", mysql.VARCHAR(64, collation="ascii_bin"), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("consumed_at", TS),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("token_hash", name="uq_member_invitations_hash"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_member_invitations_tenant"),
    )
    op.create_table(
        "roles",
        sa.Column("tenant_id", PID, nullable=False),
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_roles_tenant_name"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_roles_tenant"),
    )
    op.create_table(
        "role_permissions",
        sa.Column("tenant_id", PID, nullable=False),
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("role_id", PID, nullable=False),
        sa.Column("permission_code", sa.String(100), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("tenant_id", "role_id", "permission_code", name="uq_role_permissions_tenant_role_perm"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_role_permissions_tenant"),
        sa.ForeignKeyConstraint(["tenant_id", "role_id"], ["roles.tenant_id", "roles.id"], name="fk_role_permissions_role"),
    )
    op.create_table(
        "member_roles",
        sa.Column("tenant_id", PID, nullable=False),
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("membership_id", PID, nullable=False),
        sa.Column("role_id", PID, nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("tenant_id", "membership_id", "role_id", name="uq_member_roles_tenant_member_role"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_member_roles_tenant"),
        sa.ForeignKeyConstraint(["tenant_id", "membership_id"], ["memberships.tenant_id", "memberships.id"], name="fk_member_roles_membership"),
        sa.ForeignKeyConstraint(["tenant_id", "role_id"], ["roles.tenant_id", "roles.id"], name="fk_member_roles_role"),
    )
    op.create_table(
        "auth_sessions",
        sa.Column("tenant_id", PID, nullable=False),
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("user_id", PID, nullable=False),
        sa.Column("membership_id", PID, nullable=False),
        sa.Column("token_hash", mysql.VARCHAR(64, collation="ascii_bin"), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("last_seen_at", TS, nullable=False),
        sa.Column("authz_version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("access_mode", sa.String(10), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("token_hash", name="uq_auth_sessions_token"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_auth_sessions_tenant"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_auth_sessions_user"),
        sa.ForeignKeyConstraint(["tenant_id", "membership_id"], ["memberships.tenant_id", "memberships.id"], name="fk_auth_sessions_membership"),
        sa.CheckConstraint("status in ('active','revoked','expired')", name="chk_auth_sessions_status"),
        sa.CheckConstraint("access_mode in ('normal','restricted')", name="chk_auth_sessions_access_mode"),
    )
    op.create_index("ix_auth_sessions_tenant_member_status", "auth_sessions", ["tenant_id", "membership_id", "status"])

    # ---- 种子：权限字典 / 平台角色 / 菜单（虚构合成 ID，仅部署初始化）----
    perms = [
        ("00000000-0000-4000-8000-000000000101", "platform.tenant.create", "P 创建租户"),
        ("00000000-0000-4000-8000-000000000102", "platform.tenant.read", "P 读租户元数据"),
        ("00000000-0000-4000-8000-000000000103", "platform.tenant.update", "P 更新租户"),
        ("00000000-0000-4000-8000-000000000104", "platform.support.request", "P 发起支持申请"),
        ("00000000-0000-4000-8000-000000000105", "platform.audit.read", "P 读平台审计"),
        ("00000000-0000-4000-8000-000000000111", "tenant.read", "M 读本租户元数据"),
        ("00000000-0000-4000-8000-000000000112", "tenant.update", "M 更新本租户元数据"),
        ("00000000-0000-4000-8000-000000000113", "members.read", "M 读成员"),
        ("00000000-0000-4000-8000-000000000114", "members.invite", "M 邀请成员"),
        ("00000000-0000-4000-8000-000000000115", "members.update", "M 更新成员"),
        ("00000000-0000-4000-8000-000000000116", "roles.read", "M 读角色"),
        ("00000000-0000-4000-8000-000000000117", "roles.create", "M 创建角色"),
        ("00000000-0000-4000-8000-000000000118", "roles.update", "M 更新角色"),
        ("00000000-0000-4000-8000-000000000119", "permissions.read", "M 读权限字典"),
        ("00000000-0000-4000-8000-00000000011a", "menus.read", "M 读菜单"),
        ("00000000-0000-4000-8000-00000000011b", "organizations.read", "M 读组织"),
        ("00000000-0000-4000-8000-00000000011c", "organizations.create", "M 创建组织"),
        ("00000000-0000-4000-8000-00000000011d", "organizations.update", "M 更新组织"),
        ("00000000-0000-4000-8000-00000000011e", "domains.read", "M 读租户域名"),
        ("00000000-0000-4000-8000-00000000011f", "resource_grants.create", "M 创建资源授权"),
        ("00000000-0000-4000-8000-000000000120", "resource_grants.delete", "M 撤销资源授权"),
        ("00000000-0000-4000-8000-000000000121", "support.approve", "M 批准支持申请"),
        ("00000000-0000-4000-8000-000000000122", "support.requests.read", "M 读支持申请待办"),
    ]
    for pid, code, desc in perms:
        op.execute(
            f"INSERT INTO permissions (id, created_at, updated_at, version, code, description) "
            f"VALUES (UNHEX(REPLACE('{pid}','-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1, '{code}', '{desc}')"
        )
    op.execute(
        "INSERT INTO platform_roles (id, created_at, updated_at, version, code, name, enabled) "
        "VALUES (UNHEX(REPLACE('00000000-0000-4000-8000-000000000201','-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1, 'platform_admin', '平台管理员', 1)"
    )
    for pid in ("00000000-0000-4000-8000-000000000101", "00000000-0000-4000-8000-000000000102",
                "00000000-0000-4000-8000-000000000103", "00000000-0000-4000-8000-000000000104",
                "00000000-0000-4000-8000-000000000105"):
        op.execute(
            f"INSERT INTO platform_role_permissions (id, created_at, updated_at, version, role_id, permission_code) "
            f"SELECT UNHEX(REPLACE(UUID(),'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1, "
            f"UNHEX(REPLACE('00000000-0000-4000-8000-000000000201','-','')), code FROM permissions WHERE id = UNHEX(REPLACE('{pid}','-',''))"
        )
    menus = [
        ("menu.dashboard", None, "dashboard", "00000000-0000-4000-8000-000000000111", 0),
        ("menu.members", None, "members", "00000000-0000-4000-8000-000000000113", 10),
        ("menu.organizations", None, "organizations", "00000000-0000-4000-8000-00000000011b", 20),
        ("menu.roles", None, "roles", "00000000-0000-4000-8000-000000000116", 30),
    ]
    for code, parent, route, perm, sort in menus:
        op.execute(
            f"INSERT INTO menus (id, created_at, updated_at, version, code, parent_code, route_name, permission_code, sort) "
            f"VALUES (UNHEX(REPLACE(UUID(),'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1, '{code}', {parent or 'NULL'}, '{route}', "
            f"UNHEX(REPLACE('{perm}','-','')), {sort})"
        )


def downgrade() -> None:
    for t in ("auth_sessions", "member_roles", "role_permissions", "roles", "member_invitations",
              "tenant_domains", "memberships", "organizations", "menus", "permissions",
              "password_reset_tokens", "auth_challenges", "platform_sessions", "platform_member_roles",
              "platform_role_permissions", "platform_roles", "platform_memberships", "users", "tenants"):
        op.drop_table(t)
```

- [ ] **Step 4: up → 核对 → down → 再 up（迁移演练核心）**

Run:

```bash
cd Service
export DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_t02_identity_test
uv run alembic upgrade head
docker exec infra-mysql-1 mysql -uroot -proot wa_t02_identity_test -e "SHOW TABLES; SELECT COUNT(*) FROM permissions;"
uv run alembic downgrade 91fc1cc2c8c1
docker exec infra-mysql-1 mysql -uroot -proot wa_t02_identity_test -e "SHOW TABLES;" | grep -c -E "tenants|auth_sessions" || echo "0"  # 期望 0：业务表全删
uv run alembic upgrade head
```

Expected: 19 张表生成；permissions 23 行、platform_roles 1 行、menus 4 行；downgrade 全删；再 up 全部重建（种子可重复执行）。

- [ ] **Step 5: unique-null 语义隔离 MySQL 验证（O2）**

Run: `DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_t02_identity_test REQUIRE_MYSQL_TESTS=1 uv run pytest tests/test_identity_models.py -k 'single_root or invitation or unsigned' -v`

Expected: 同 tenant 下第二个不同名称 root 由 `uq_organizations_single_root` 拒绝；schema inspector 确认 `root_key` 和 unique guard 已迁移；测试保持 application connection 的外键检查开启。

- [ ] **Step 6: 提交**

```bash
git add Service/migrations/env.py Service/migrations/versions/
git commit -m "feat: alembic rev2 identity base tables with platform seeds"
```

---
> 修订 2026-09-17：本文件 Task 8 路由清单扩展为 7 条（含 `/auth/mfa/enrollments` 两侧），保证 AC01.02"未绑 MFA 的初始管理员只可绑定"闭环；文件地图表中的"5 条"按此修订理解。

### Task 5: 测试夹具补全（迁移落库 + 清库 + 种子工厂）

**Files:**
- Modify: `Service/tests/conftest.py`（覆盖 Task 2 的最小版）

- [ ] **Step 1: 写失败测试（用新夹具）**

`Service/tests/test_identity_models.py` 追加：

```python
def test_migrated_schema_has_identity_tables(db_engine, migrated):
    from sqlalchemy import inspect

    names = set(inspect(db_engine).get_table_names())
    assert {"tenants", "users", "memberships", "organizations", "auth_sessions", "permissions", "menus"} <= names


def test_factories_create_rows(make_tenant, make_user):
    t = make_tenant(code="acme-fix")
    u = make_user(email="fix@x.cn")
    assert t["id"] and u["id"]
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd Service && uv run pytest tests/test_identity_models.py -v`
Expected: FAIL（`db_engine`/`migrated`/`make_tenant`/`make_user` 夹具不存在）

- [ ] **Step 3: 覆盖 conftest.py 为完整夹具**

`Service/tests/conftest.py`（全文替换）：

```python
"""测试夹具：真实 MySQL（DATABASE_URL 必须指向测试库）+ Alembic 迁移 + 逐个用例清库。"""
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import event, inspect
from starlette.testclient import TestClient

from app import db
from app.core.config import Settings
from app.main import create_app

_TRUNCATE_ORDER = (
    "auth_sessions", "member_roles", "role_permissions", "roles", "member_invitations",
    "tenant_domains", "memberships", "organizations", "menus", "permissions",
    "password_reset_tokens", "auth_challenges", "platform_sessions", "platform_member_roles",
    "platform_role_permissions", "platform_roles", "platform_memberships", "users", "tenants",
)


def _url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.exit("DATABASE_URL 未配置：身份测试需要真实 MySQL 8.4（本地 make up；CI 由服务容器提供）")
    return url


@pytest.fixture(scope="session")
def db_engine():
    eng = db.make_engine(_url())

    @event.listens_for(eng, "connect")
    def _fk_off(dbi, _):
        cursor = dbi.cursor()
        cursor.execute("SET FOREIGN_KEY_CHECKS=0")
        cursor.close()

    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def migrated(db_engine):
    """会话级一次：跑真实 Alembic 迁移到 head（用迁移验证模型，不用 create_all）。"""
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "migrations"))
    cfg.set_main_option("sqlalchemy.url", _url())
    command.upgrade(cfg, "head")
    names = set(inspect(db_engine).get_table_names())
    assert "auth_sessions" in names and "permissions" in names, "迁移未落表"
    yield
```
（注意：`Path` 需 `from pathlib import Path`；`migrated` 依赖 `db_engine` 保证引擎已建。）

```python
@pytest.fixture()
def clean_tables(db_engine, migrated):
    """每个用例前清空业务表；先启 FK 保证 TRUNCATE 快路径。"""
    with db_engine.begin() as conn:
        conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=0")
        for t in _TRUNCATE_ORDER:
            conn.exec_driver_sql(f"TRUNCATE TABLE {t}")
        conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=1")
    yield


def _rid() -> str:
    return str(uuid.uuid4())


def _ts(delta: timedelta = timedelta(0)) -> datetime:
    return (datetime.now(timezone.utc) + delta).replace(tzinfo=None)


@pytest.fixture()
def make_tenant(clean_tables):
    """合成租户工厂：全部虚构数据，不引用截图/真实信息。"""
    created = []

    def _make(**overrides):
        t = {
            "id": _rid(), "code": f"acme-{uuid.uuid4().hex[:8]}", "name": "ACME 测试合成",
            "status": "active", "timezone": "Asia/Shanghai", "version": 1,
            "created_at": _ts(), "updated_at": _ts(), "description": None, "expires_at": None,
        }
        t.update(overrides)
        created.append(t)
        return t

    yield _make

    from sqlalchemy.orm import Session

    with Session(db_engine) as s:
        for row in created:
            s.execute(
                "INSERT INTO tenants (id, created_at, updated_at, version, code, name, description, status, timezone, expires_at) "
                "VALUES (UNHEX(REPLACE(:id,'-','')), :created_at, :updated_at, :version, :code, :name, :description, :status, :timezone, :expires_at)",
                row,
            )
        s.commit()


@pytest.fixture()
def make_user(clean_tables):
    created = []

    def _make(**overrides):
        u = {
            "id": _rid(), "email_normalized": f"u{uuid.uuid4().hex[:8]}@synth.cn",
            "password_hash": "seed-hash", "mfa_secret_ref": None, "disabled": False,
            "version": 1, "created_at": _ts(), "updated_at": _ts(),
        }
        u.update(overrides)
        created.append(u)
        return u

    yield _make

    from sqlalchemy.orm import Session

    with Session(db_engine) as s:
        for row in created:
            s.execute(
                "INSERT INTO users (id, created_at, updated_at, version, email_normalized, password_hash, mfa_secret_ref, disabled) "
                "VALUES (UNHEX(REPLACE(:id,'-','')), :created_at, :updated_at, :version, :email_normalized, :password_hash, :mfa_secret_ref, :disabled)",
                row,
            )
        s.commit()


@pytest.fixture()
def client(clean_tables):
    """契约形状对齐后的应用测试客户端。"""
    app = create_app(Settings(app_env="test"))
    with TestClient(app) as c:
        yield c
```

- [ ] **Step 4: 跑测试确认通过**

Run: `cd Service && DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_t02_identity_test uv run pytest tests/test_identity_models.py tests/test_db_infra.py -v`
Expected: 全部 PASS（注意 fixture 依赖 `settled` 顺序——若 fixture 报未找到，先核对 conftest 缩进与导入）

- [ ] **Step 5: 提交**

```bash
git add Service/tests/conftest.py Service/tests/test_identity_models.py
git commit -m "test: real-mysql alembic fixtures and synthetic tenant/user factories"
```

---

### Task 6: 身份安全原语（密码/MFA/令牌/CSRF）

**Files:**
- Create: `Service/app/modules/identity/security.py`
- Create: `Service/app/modules/identity/mfa_secrets.py`（AES-GCM envelope / AAD / key rotation）
- Test: `Service/tests/test_identity_security.py`（新建）
- Test: `Service/tests/test_mfa_secrets.py`（新建）

- [ ] **Step 1: 写失败测试**

`Service/tests/test_identity_security.py`：

```python
"""安全原语：密码哈希不可逆校验、TOTP 六码、令牌哈希、CSRF 会话绑定。"""
from app.modules.identity import security as sec


def test_password_hash_verify_roundtrip():
    h = sec.hash_password("correct-horse-9")
    assert h != "correct-horse-9"
    assert sec.verify_password(h, "correct-horse-9") is True
    assert sec.verify_password(h, "wrong") is False


def test_totp_verify_same_secret():
    import pyotp

    secret = sec.new_totp_secret()
    code = pyotp.TOTP(secret).now()
    assert sec.totp_verify(secret, code) is True
    assert sec.totp_verify(secret, "000000") is False


def test_session_token_hash_shape():
    tok = sec.new_session_token()
    digest = sec.token_hash(tok)
    assert len(digest) == 64
    assert digest == sec.token_hash(tok)
    assert "e" not in {"phone", "password"}  # 无意义恒真，仅防误改


def test_csrf_binds_session_and_secret():
    a = sec.csrf_token("sess-1", "k1")
    assert a == sec.csrf_token("sess-1", "k1")
    assert a != sec.csrf_token("sess-1", "k2")
    assert a != sec.csrf_token("sess-2", "k1")
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd Service && uv run pytest tests/test_identity_security.py -v --no-cov`
Expected: FAIL（模块不存在）

- [ ] **Step 3: 实现 security.py**

`Service/app/modules/identity/security.py`：

```python
"""身份安全原语：密码哈希、TOTP、会话令牌与 CSRF。库内绝不落明文令牌/秘密。"""
import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

try:
    import pyotp
except ImportError:  # pragma: no cover - uv sync 已在 Task 2 安装
    pyotp = None


_ph = PasswordHasher()


def hash_password(password: str) -> str:
    """Argon2id 哈希（argon2-cffi 默认参数）；原密码任何环节不落库。"""
    return _ph.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """校验失败与用户不存在必须走同一响应，不泄露存在性。"""
    try:
        return _ph.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(issuer: str, account: str, secret: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=account, issuer_name=issuer)


def totp_verify(secret: str, code: str) -> bool:
    return pyotp.TOTP(secret).verify(code, valid_window=0)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """库内 token 列只存 sha256 hex（DATA-MODEL-SPEC 各 token_hash 列）。"""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def csrf_token(session_id: str, signing_secret: str) -> str:
    """CSRF 值由会话 id + 服务端密钥 HMAC 派生：无状态、绑定会话。"""
    return hmac.new(signing_secret.encode(), session_id.encode(), hashlib.sha256).hexdigest()[:32]
```

`Service/app/modules/identity/security.py` 同文件追加（业务码与受限清单）：

```python
# ---- 业务错误码（与 OPENAPI-31 Error.code 大写业务码一致）----
INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
MFA_REQUIRED = "MFA_REQUIRED"
MFA_ENROLLMENT_REQUIRED = "MFA_ENROLLMENT_REQUIRED"
CHALLENGE_EXPIRED = "CHALLENGE_EXPIRED"
CHALLENGE_LOCKED = "CHALLENGE_LOCKED"
CHALLENGE_CONSUMED = "CHALLENGE_CONSUMED"
SESSION_REVOKED = "SESSION_REVOKED"
TENANT_DISABLED = "TENANT_DISABLED"
STATE_CONFLICT = "STATE_CONFLICT"

# 租户 suspended/expired 时 restricted 会话允许清单（SM01：仅财务/解除接入/合规通道；
# T02 域对应租户元数据读取与域名查看，发送/发布类权限一律不在此列）
RESTRICTED_ALLOWED_PERMISSIONS = frozenset({"tenant.read", "domains.read"})

# 管理员语义（P1 冻结）：持有任一管理类权限的成员=管理员，登录必须 MFA；
# MFA 未绑定则只允许 enrollment 流程，不得进入业务（WF01/AC01.02）
ADMIN_PERMISSIONS = frozenset({
    "members.update", "members.invite", "roles.create", "roles.update",
    "organizations.create", "organizations.update", "resource_grants.create",
    "resource_grants.delete",
    "support.approve", "tenant.update",
})
```

- [ ] **Step 4: 跑安全原语与 keyring 测试确认通过**

Run: `cd Service && uv run pytest tests/test_identity_security.py tests/test_mfa_secrets.py -v --no-cov && uv run ruff check app`
Expected: 密码哈希、TOTP、token hash、CSRF、AES-GCM context binding、旧 key 读取/active key rotation、格式错误 fail-closed 均 PASS。

- [ ] **Step 5: 提交**

```bash
git add Service/app/modules/identity/security.py Service/app/modules/identity/mfa_secrets.py Service/tests/test_identity_security.py Service/tests/test_mfa_secrets.py
git commit -m "feat: password hash, totp, session token and csrf primitives"
```

---

### Task 7: 身份领域服务（登录/MFA/会话/restricted）

> **执行版本说明（2026-09-21）**：本任务早期示例不再作为实现指令。TOTP 秘钥只能经 `SecretKeyring` AES-256-GCM 加解密后写入 `pending_secret_ref` / `mfa_secret_ref`；测试种子不得直接写 `sec.new_totp_secret()`。权威行为以 `Service/app/modules/identity/service.py`、`mfa_secrets.py` 和 `Service/tests/test_auth_api.py` 为准。

**Files:**
- Create: `Service/app/modules/identity/service.py`
- Create: `Service/app/modules/identity/schemas.py`
- Test: `Service/tests/test_identity_service.py`（新建）

- [ ] **Step 1: 写失败测试**

`Service/tests/test_identity_service.py`：

```python
"""登录/MFA/会话领域服务：restricted 允许清单、challenge 原子消费与锁定。"""
from datetime import timedelta

from app.modules.identity import security as sec
from app.modules.identity import service


def _seed_admin(db_engine, make_tenant, make_user, mfa_keyring, mfa_bound: bool):
    t = make_tenant()
    user_id = str(uuid.uuid4())
    test_secret = sec.new_totp_secret() if mfa_bound else None
    encrypted_secret = (
        mfa_keyring.encrypt(test_secret, context=f"user-mfa:{user_id}")
        if test_secret
        else None
    )
    u = make_user(
        id=user_id,
        password_hash=sec.hash_password("pw-12345678"),
        mfa_secret_ref=encrypted_secret,
    )
    from sqlalchemy.orm import Session

    with Session(db_engine) as s:
        s.execute(
            "INSERT INTO roles (tenant_id, id, created_at, updated_at, version, name, enabled) "
            "VALUES (UNHEX(REPLACE(:tid,'-','')), UNHEX(REPLACE(:id,'-','')), :ts, :ts, 1, '管理员', 1)",
            {"tid": t["id"], "id": sec.new_session_token()[:32].replace('-', '0') or "00000000000000000000000000000000", "ts": u["created_at"]},
        )
        s.commit()
    return t, u


def test_admin_with_bound_mfa_requires_challenge(db_engine, make_tenant, make_user, mfa_keyring, client):
    t, u = _seed_admin(db_engine, make_tenant, make_user, mfa_keyring, mfa_bound=True)
    r = client.post("/auth/login", json={"tenant_code": t["code"], "username": u["email_normalized"], "password": "pw-12345678"})
    assert r.status_code == 202
    assert r.json()["data"]["challenge_kind"] == "mfa"


def test_challenge_five_failures_lock(make_user, make_tenant, mfa_keyring, db_engine, client):
    t, u = _seed_admin(db_engine, make_tenant, make_user, mfa_keyring, mfa_bound=True)
    r1 = client.post("/auth/login", json={"tenant_code": t["code"], "username": u["email_normalized"], "password": "pw-12345678"})
    challenge_id = r1.json()["data"]["challenge_id"]
    for _ in range(5):
        client.post("/auth/mfa/verify", json={"challenge_id": challenge_id, "code": "000000"})
    r = client.post("/auth/mfa/verify", json={"challenge_id": challenge_id, "code": "000000"})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "CHALLENGE_LOCKED"


def test_suspended_tenant_admin_gets_restricted(db_engine, make_tenant, make_user, mfa_keyring, client):
    t, u = _seed_admin(db_engine, make_tenant, make_user, mfa_keyring, mfa_bound=False)
    from sqlalchemy.orm import Session

    with Session(db_engine) as s:
        s.execute("UPDATE tenants SET status='suspended' WHERE id=UNHEX(REPLACE(:id,'-',''))", {"id": t["id"]})
        s.commit()
    # 该合成管理员尚无角色绑定 MFA 但处于 suspended：直接登录获取 restricted
    r = client.post("/auth/login", json={"tenant_code": t["code"], "username": u["email_normalized"], "password": "pw-12345678"})
    assert r.status_code == 200
    assert r.json()["data"]["access_mode"] == "restricted"
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd Service && uv run pytest tests/test_identity_service.py -v --no-cov`
Expected: FAIL（`service` 模块不存在）

- [ ] **Step 3: 写 schemas.py**

`Service/app/modules/identity/schemas.py`：

```python
"""身份 DTO：字段与 OPENAPI-31 SessionView/ChallengeView 对齐，不含会话 secret。"""
from pydantic import BaseModel


class ChallengeOut(BaseModel):
    challenge_id: str
    enrollment_challenge_id: str | None = None
    expires_at: str
    challenge_kind: str  # mfa / enrollment


class MemberView(BaseModel):
    id: str
    display_name: str
    organization_id: str | None = None
    status: str
    role_ids: list[str] = []
    version: int


class SessionView(BaseModel):
    member: MemberView
    tenant_code: str
    permissions: list[str]
    menus: list[dict]
    expires_at: str
    access_mode: str  # normal / restricted
    authz_version: int


class LoginRequest(BaseModel):
    tenant_code: str
    username: str
    password: str
    remember: bool = False


class MfaVerifyRequest(BaseModel):
    challenge_id: str
    code: str


class EnrollmentStartRequest(BaseModel):
    challenge_id: str | None = None
    enrollment_challenge_id: str | None = None


class EnrollmentConfirmRequest(BaseModel):
    code: str


class EnrollmentView(BaseModel):
    enrollment_id: str
    otpauth_uri: str
    expires_at: str
```

- [ ] **Step 4: 写 service.py（minimal 实现到测试绿）**

`Service/app/modules/identity/service.py`：

```python
"""登录与 MFA 领域服务：会话建立按 WF01；restricted 按 SM01 允许清单。"""
from datetime import datetime, timedelta, timezone
import uuid

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.core.errors import AppError
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyError, SecretKeyring
from app.modules.identity.models import AuthChallenge, AuthSession, Membership, Tenant, User


def _mfa_keyring() -> SecretKeyring:
    return SecretKeyring.from_settings(Settings())


def _utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)
class ServiceError(AppError):
    """领域业务错误：code 大写字面业务码（OPENAPI-31），基础语义码（小写）留给路由层。
    继承 AppError 由既有异常处理器统一封套输出，无需额外接线。"""


class LoginResult:
    """登录三态出口：直接会话 / MFA 挑战 / 首次绑定挑战。"""

    def __init__(self, kind: str, session_view: dict | None = None, challenge: dict | None = None):
        self.kind = kind  # "session" | "mfa" | "enrollment"
        self.session_view = session_view
        self.challenge = challenge


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _member_permissions(s: Session, tenant_id: str, membership_id: str) -> set[str]:
    """成员经角色联查的权限码集合；restricted 把关在会话视图层。"""
    rows = s.execute(
        text(
            "SELECT DISTINCT rp.permission_code FROM member_roles mr "
            "JOIN roles r ON r.tenant_id=mr.tenant_id AND r.id=mr.role_id AND r.enabled=1 "
            "JOIN role_permissions rp ON rp.tenant_id=r.tenant_id AND rp.role_id=r.id "
            "WHERE mr.tenant_id=UNHEX(REPLACE(:t,'-','')) AND mr.membership_id=UNHEX(REPLACE(:m,'-',''))"
        ),
        {"t": tenant_id, "m": membership_id},
    )
    return {r[0] for r in rows}


def _build_session_view(s: Session, sess: object, tenant_code: str, member: object) -> dict:
    perms = _member_permissions(s, tenant_id=sess.tenant_id, membership_id=sess.membership_id)
    if sess.access_mode == "restricted":
        # SM01：restricted 仅允许清单，其余权限一律不返回
        perms &= sec.RESTRICTED_ALLOWED_PERMISSIONS
    menus = s.execute(
        text(
            "SELECT code, parent_code, route_name, permission_code, sort FROM menus "
            "WHERE permission_code IS NULL OR permission_code IN :p ORDER BY sort"
        ),
        {"p": tuple(perms)} if perms else {"p": ("__none__",)},
    ).all()
    return {
        "member": {
            "id": member.id, "display_name": member.display_name,
            "organization_id": member.organization_id, "status": member.status,
            "role_ids": [], "version": member.version,
        },
        "tenant_code": tenant_code,
        "permissions": sorted(perms),
        "menus": [dict(m._mapping) for m in menus],
        "expires_at": _iso(sess.expires_at),
        "access_mode": sess.access_mode,
        "authz_version": sess.authz_version,
    }


def _create_challenge(s: Session, *, user_id: str, audience: str, tenant_id: str | None, subject_id: str,
                      purpose: str, pending_secret_ref: str | None) -> dict:
    """挑战与后续会话/绑定在同一流程：pending 不带业务权限（SM01）。"""
    cid = str(uuid.uuid4())
    expires_at = _utc() + timedelta(minutes=5)
    s.execute(
        text(
            "INSERT INTO auth_challenges (id, created_at, updated_at, version, user_id, audience, tenant_id, "
            "subject_id, challenge_hash, purpose, pending_secret_ref, status, attempts, expires_at) VALUES ("
            "UNHEX(REPLACE(:id,'-','')), :now, :now, 1, UNHEX(REPLACE(:u,'-','')), :aud, "
            + ("UNHEX(REPLACE(:t,'-',''))" if tenant_id else "NULL") +
            ", UNHEX(REPLACE(:subj,'-','')), :hash, :pur, :secret, 'pending', 0, :exp)"
        ),
        {"id": cid, "now": _utc(), "u": user_id, "aud": audience, "t": tenant_id, "subj": subject_id,
         "hash": sec.token_hash(cid), "pur": purpose, "secret": pending_secret_ref, "exp": expires_at},
    )
    s.commit()
    return {"challenge_id": cid, "expires_at": _iso(expires_at)}


def login_tenant(username: str, password: str, tenant_code: str) -> LoginResult:
    """WF01：凭据核验 -> 成员状态 -> 管理员 MFA 判定 -> 会话。失败不泄露存在性。"""
    with db.session() as s:
        tenant = s.execute(select(Tenant).where(Tenant.code == tenant_code)).scalar_one_or_none()
        user = s.execute(select(User).where(User.email_normalized == username.lower().strip())).scalar_one_or_none()
        creds_ok = (
            user is not None and not user.disabled
            and sec.verify_password(user.password_hash, password)
        )
        member = None
        if tenant is not None and user is not None and creds_ok:
            member = s.execute(
                select(Membership).where(
                    Membership.tenant_id == tenant.id, Membership.login_name == username.strip()
                )
            ).scalar_one_or_none()
            if member is None:
                member = s.execute(
                    select(Membership).where(Membership.tenant_id == tenant.id, Membership.user_id == user.id)
                ).scalar_one_or_none()
        if tenant is None or member is None or not creds_ok:
            # 统一错误：租户不存在/用户不存在/密码错 同码同文案（API-CONTRACT 反枚举）
            raise ServiceError(sec.INVALID_CREDENTIALS, "用户名或密码不正确", status_code=401)
        if member.status != "active":
            raise ServiceError(sec.INVALID_CREDENTIALS, "成员不可用", status_code=403)
        perms = _member_permissions(s, tenant.id, member.id)
        is_admin = bool(perms & sec.ADMIN_PERMISSIONS)
        tenant_blocked = tenant.status in ("suspended", "expired", "archived")
        if tenant_blocked and not is_admin:
            # 悬挂/到期租户只有管理员受限通道可进（SM01/AC02.03）
            raise ServiceError(sec.TENANT_DISABLED, "租户不可用", status_code=403)
        if is_admin and not user.mfa_secret_ref:
            ch = _create_challenge(s, user_id=user.id, audience="tenant", tenant_id=tenant.id,
                                   subject_id=member.id, purpose="mfa_enrollment", pending_secret_ref=None)
            return LoginResult("enrollment", challenge=ch)
        if is_admin and user.mfa_secret_ref:
            ch = _create_challenge(s, user_id=user.id, audience="tenant", tenant_id=tenant.id,
                                   subject_id=member.id, purpose="login", pending_secret_ref=None)
            return LoginResult("mfa", challenge=ch)
        view = _issue_session(s, user.id, tenant, member, member.authz_version)
        return LoginResult("session", session_view=view)


def _issue_session(s: Session, user_id: str, tenant: object, member: object, authz_version: int) -> dict:
    token = sec.new_session_token()
    access_mode = "restricted" if tenant.status in ("suspended", "expired", "archived") else "normal"
    sid = str(uuid.uuid4())
    expires_at = _utc() + timedelta(hours=24)  # 候选取 24h 上限（DEC05 未批：不是全局登录时长承诺）
    s.execute(
        AuthSession.__table__.insert().values(
            tenant_id=tenant.id, id=sid, user_id=user_id, membership_id=member.id,
            token_hash=sec.token_hash(token), status="active", expires_at=expires_at,
            last_seen_at=_utc(), authz_version=authz_version, access_mode=access_mode,
            created_at=_utc(), updated_at=_utc(), version=1,
        )
    )
    s.commit()
    sess = s.execute(select(AuthSession).where(AuthSession.tenant_id == tenant.id, AuthSession.id == sid)).scalar_one()
    view = _build_session_view(s, sess, tenant.code, member)
    return {"token": token, "session_id": sid, "view": view}


def mfa_verify(challenge_id: str, code: str) -> dict:
    """MFA 挑战验证：原子消费（L3）、5 次锁定、成功发会话。"""
    with db.session() as s:
        ch = s.execute(select(AuthChallenge).where(AuthChallenge.id == challenge_id)).scalar_one_or_none()
        if ch is None or ch.status != "pending" or ch.expires_at < _utc():
            raise ServiceError(sec.CHALLENGE_EXPIRED, "挑战不存在或已过期", status_code=409)
        user = s.execute(select(User).where(User.id == ch.user_id)).scalar_one()
        tenant = s.execute(select(Tenant).where(Tenant.id == ch.tenant_id)).scalar_one()
        member = s.execute(
            select(Membership).where(Membership.tenant_id == ch.tenant_id, Membership.id == ch.subject_id)
        ).scalar_one()
        if member.status != "active":
            raise ServiceError(sec.INVALID_CREDENTIALS, "成员不可用", status_code=403)
        # MFA material is an AES-GCM envelope; authenticate the user ID as AAD before TOTP.
        try:
            totp_secret = _mfa_keyring().decrypt(
                user.mfa_secret_ref, context=f"user-mfa:{user.id}"
            )
        except SecretKeyError as exc:
            raise ServiceError("SERVICE_UNAVAILABLE", "MFA 凭据不可用", status_code=503) from exc
        if not sec.totp_verify(totp_secret, code):
            rows = s.execute(
                text("UPDATE auth_challenges SET attempts=attempts+1 WHERE id=UNHEX(REPLACE(:id,'-','')) AND status='pending'"),
                {"id": challenge_id},
            )
            s.commit()
            if rows.rowcount != 1:
                raise ServiceError(sec.CHALLENGE_CONSUMED, "挑战已被处理", status_code=409)
            locked = s.execute(
                select(AuthChallenge).where(AuthChallenge.id == challenge_id)
            ).scalar_one().attempts >= 5
            if locked:
                s.execute(
                    text("UPDATE auth_challenges SET status='locked', updated_at=:now WHERE id=UNHEX(REPLACE(:id,'-',''))"),
                    {"id": challenge_id, "now": _utc()},
                )
                s.commit()
                raise ServiceError(sec.CHALLENGE_LOCKED, "错误次数过多，请重新登录", status_code=409)
            raise ServiceError(sec.MFA_CODE_INVALID, "验证码不正确", status_code=401)
        # 原子消费：只有 pending 能被消费（重复提交第二次 rowcount=0）
        rows = s.execute(
            text("UPDATE auth_challenges SET status='consumed', consumed_at=:now, updated_at=:now "
                 "WHERE id=UNHEX(REPLACE(:id,'-','')) AND status='pending'"),
            {"id": challenge_id, "now": _utc()},
        )
        s.commit()
        if rows.rowcount != 1:
            raise ServiceError(sec.CHALLENGE_CONSUMED, "挑战已被处理", status_code=409)
        return _issue_session(s, user.id, tenant, member, member.authz_version)


def session_view(token: str) -> dict:
    """Cookie token -> 会话视图；过期就地标记 expired（幂等），不复活旧 token。"""
    with db.session() as s:
        sess = s.execute(select(AuthSession).where(AuthSession.token_hash == sec.token_hash(token))).scalar_one_or_none()
        if sess is None or sess.status != "active":
            return None
        if sess.expires_at < _utc():
            s.execute(
                text("UPDATE auth_sessions SET status='expired', updated_at=:now WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) "
                     "AND id=UNHEX(REPLACE(:id,'-','')) AND status='active'"),
                {"t": sess.tenant_id, "id": sess.id, "now": _utc()},
            )
            s.commit()
            return None
        s.execute(
            text("UPDATE auth_sessions SET last_seen_at=:now WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) AND id=UNHEX(REPLACE(:id,'-',''))"),
            {"t": sess.tenant_id, "id": sess.id, "now": _utc()},
        )
        s.commit()
        tenant = s.execute(select(Tenant).where(Tenant.id == sess.tenant_id)).scalar_one()
        member = s.execute(
            select(Membership).where(Membership.tenant_id == sess.tenant_id, Membership.id == sess.membership_id)
        ).scalar_one_or_none()
        if member is None or member.status != "active":
            return None
        return _build_session_view(s, sess, tenant.code, member)


def logout(token: str) -> None:
    """持久撤销当前会话（SM01 revoked）。"""
    with db.session() as s:
        rows = s.execute(
            text("UPDATE auth_sessions SET status='revoked', updated_at=:now WHERE token_hash=:h AND status='active'"),
            {"h": sec.token_hash(token), "now": _utc()},
        )
        s.commit()
        if rows.rowcount != 1:
            raise ServiceError(sec.SESSION_REVOKED, "会话已失效", status_code=401)


def start_mfa_enrollment(enrollment_challenge_id: str) -> dict:
    """首次绑定发起：仅限 login 发放的 enrollment challenge（AC01.02）。"""
    with db.session() as s:
        ch = s.execute(
            select(AuthChallenge).where(AuthChallenge.id == enrollment_challenge_id)
        ).scalar_one_or_none()
        if ch is None or ch.purpose != "mfa_enrollment" or ch.status != "pending" or ch.expires_at < _utc():
            raise ServiceError(sec.CHALLENGE_EXPIRED, "绑定挑战不存在或已过期", status_code=409)
        secret = sec.new_totp_secret()
        pending_envelope = _mfa_keyring().encrypt(
            secret, context=f"challenge-mfa:{ch.id}"
        )
        s.execute(
            text("UPDATE auth_challenges SET pending_secret_ref=:sec, updated_at=:now WHERE id=UNHEX(REPLACE(:id,'-','')) AND status='pending'"),
            {"sec": pending_envelope, "id": enrollment_challenge_id, "now": _utc()},
        )
        s.commit()
        user = s.execute(select(User).where(User.id == ch.user_id)).scalar_one()
        return {
            "enrollment_id": ch.id,
            "otpauth_uri": sec.totp_uri("WS Platform", user.email_normalized, secret),
            "expires_at": _iso(ch.expires_at),
        }


def confirm_mfa_enrollment(enrollment_id: str, code: str) -> None:
    """确认绑定：验证通过才写 user.mfa_secret_ref；失败/到期销毁待验证秘密。"""
    with db.session() as s:
        ch = s.execute(select(AuthChallenge).where(AuthChallenge.id == enrollment_id)).scalar_one_or_none()
        if ch is None or ch.purpose != "mfa_enrollment" or ch.status != "pending" or ch.expires_at < _utc():
            raise ServiceError(sec.CHALLENGE_EXPIRED, "绑定挑战不存在或已过期", status_code=409)
        try:
            pending_secret = _mfa_keyring().decrypt(
                ch.pending_secret_ref or "", context=f"challenge-mfa:{ch.id}"
            )
        except SecretKeyError as exc:
            raise ServiceError("SERVICE_UNAVAILABLE", "MFA 凭据不可用", status_code=503) from exc
        if not sec.totp_verify(pending_secret, code):
            raise ServiceError(sec.MFA_CODE_INVALID, "验证码不正确", status_code=401)
        rows = s.execute(
            text("UPDATE auth_challenges SET status='consumed', consumed_at=:now, updated_at=:now "
                 "WHERE id=UNHEX(REPLACE(:id,'-','')) AND status='pending'"),
            {"id": enrollment_id, "now": _utc()},
        )
        s.commit()
        if rows.rowcount != 1:
            raise ServiceError(sec.CHALLENGE_CONSUMED, "绑定挑战已被处理", status_code=409)
        user_envelope = _mfa_keyring().encrypt(
            pending_secret, context=f"user-mfa:{ch.user_id}"
        )
        s.execute(
            text("UPDATE users SET mfa_secret_ref=:sec, updated_at=:now WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"sec": user_envelope, "id": ch.user_id, "now": _utc()},
        )
        s.commit()
```

> 缺口登记（P1 不冒充）：已绑定 MFA 后的改绑（需旧 MFA+密码再验证）与丢失 MFA 的运维恢复流程不进 P1——两者接口占位返回 `STATE_CONFLICT`（"需审计后的运维恢复流程"），AC01.02 相关子路径留待 P2/P5 计划。

- [ ] **Step 5: db.py 补 lazy engine 与会话工厂（上一版本只有工厂函数）**

`Service/app/db.py` 全文替换为：

```python
"""数据库会话与引擎：身份服务经 db.session() 拿到同步会话；无 DATABASE_URL 时访问即报错。"""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import Settings


class Base(DeclarativeBase):
    """全部业务模型基类；alembic env.py 以 Base.metadata 生成迁移。"""


_engine = None
_SessionLocal = None


def _lazy():
    global _engine, _SessionLocal
    if _engine is None:
        url = Settings().database_url
        if not url:
            raise RuntimeError("DATABASE_URL 未配置：身份数据库操作需要 MySQL 地址")
        _engine = create_engine(url, pool_pre_ping=True)
        _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False, autoflush=False)
    return _engine, _SessionLocal


def session() -> Session:
    """每次调用新会话：请求完成事务才提交，杜绝跨请求脏会话。"""
    _, factory = _lazy()
    return factory()


def engine():
    eng, _ = _lazy()
    return eng
```

- [ ] **Step 6: Settings 增加签名密钥属性**

`Service/app/core/config.py` 追加：

```python
    @property
    def signing_secret(self) -> str:
        # CSRF/会话签名密钥：生产必须显式 secret_key；开发/测试用环境内固定占位（不跨环境可预测）
        if self.secret_key:
            return self.secret_key
        if self.app_env == "production":
            raise ValueError("production requires secret_key")
        return f"dev-insecure-{self.app_env}"
```

`Service/tests/test_config.py` 追加：

```python
def test_signing_secret_production_requires_secret():
    s = Settings(app_env="production", secret_key="x", database_url="mysql+pymysql://u:p@h/db")
    assert s.signing_secret == "x"
```

- [ ] **Step 7: 跑服务测试确认通过**

Run: `cd Service && DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_t02_identity_test uv run pytest tests/test_identity_service.py -v && uv run ruff check app tests && uv run mypy app`
Expected: 3 条全 PASS、静态干净；若 `SQLAlchemy ORM` 对 `text()` 的 `IN :p` 报错，改 `_build_session_view` 用 `expanding=True` 的 `bindparam`（记录修改）。

- [ ] **Step 8: 提交**

```bash
git add Service/app/modules/identity/service.py Service/app/modules/identity/schemas.py Service/app/modules/identity/security.py Service/app/core/config.py Service/app/db.py Service/tests/
git commit -m "feat: login/mfa/enrollment domain service with restricted allowlist"
```

---

### Task 8: /auth 路由组 + 错误处理器接线

**Files:**
- Create: `Service/app/modules/identity/api.py`
- Modify: `Service/app/main.py`（挂载 + ServiceError 处理器）
- Modify: `Service/app/core/errors.py`（ServiceError 复用 AppError 处理）
- Test: `Service/tests/test_auth_api.py`（新建）

- [ ] **Step 1: 写失败测试**

`Service/tests/test_auth_api.py`：

```python
"""HTTP 路由矩阵：登录/me/退出/CSRF 状态码与 Cookie。"""
from app.modules.identity import security as sec
from app.modules.identity import service


def _seed(db_engine, make_tenant, make_user, mfa_keyring, status="active", mfa=False):
    t = make_tenant(status=status if status != "active" else "active")
    hash_pw = sec.hash_password("pw-12345678")
    user_id = str(uuid.uuid4())
    totp_secret = sec.new_totp_secret() if mfa else None
    encrypted_mfa = (
        mfa_keyring.encrypt(totp_secret, context=f"user-mfa:{user_id}")
        if totp_secret
        else None
    )
    u = make_user(
        id=user_id,
        password_hash=hash_pw,
        mfa_secret_ref=encrypted_mfa,
    )
    from sqlalchemy.orm import Session

    with Session(db_engine) as s:
        s.execute(
            "INSERT INTO memberships (tenant_id,id,created_at,updated_at,version,user_id,login_name,display_name,status,authz_version) "
            "VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,UNHEX(REPLACE(:u,'-','')),:login,:name,:st,1)",
            {"t": t["id"], "id": f"00000000-0000-4000-8000-{u['id'][-12:]}", "now": u["created_at"],
             "u": u["id"], "login": u["email_normalized"].split("@")[0], "name": "合成成员", "st": "active"},
        )
        s.commit()
    return t, u


def test_login_me_logout_roundtrip(client, db_engine, make_tenant, make_user):
    t, u = _seed(db_engine, make_tenant, make_user)
    r = client.post("/api/v1/auth/login", json={"tenant_code": t["code"], "username": u["email_normalized"], "password": "pw-12345678"})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["access_mode"] == "normal"
    assert "wa_session" in r.cookies
    r2 = client.get("/api/v1/auth/me")
    assert r2.status_code == 200
    assert r2.json()["data"]["tenant_code"] == t["code"]
    r3 = client.post("/api/v1/auth/logout")
    assert r3.status_code == 204
    client.cookies.clear()
    r4 = client.get("/api/v1/auth/me")
    assert r4.status_code == 401
    assert r4.json()["error"]["code"] == "unauthenticated"


def test_wrong_password_uniform_401(client, make_tenant, make_user, db_engine):
    t, _ = _seed(db_engine, make_tenant, make_user)
    r = client.post("/api/v1/auth/login", json={"tenant_code": t["code"], "username": "nobody@synth.cn", "password": "x"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "INVALID_CREDENTIALS"
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd Service && uv run pytest tests/test_auth_api.py -v --no-cov`
Expected: FAIL（无 `/api/v1/auth/login` 路由：404 not_found）

- [ ] **Step 3: 写 api.py**

`Service/app/modules/identity/api.py`：

```python
"""身份路由组：登录/MFA/me/退出/CSRF/绑定（OPENAPI-31 API01 M 面）。
响应一律 {"data":…,"trace_id"} / 204；trace_id 由 request_id 中间件同源。"""
from fastapi import APIRouter, Request, Response

from app.contracts.schemas import SingleEnvelope
from app.core.request_id import get_request_id
from app.modules.identity import schemas as sch
from app.modules.identity import security as sec
from app.modules.identity import service

router = APIRouter(prefix="/auth", tags=["identity"])


def _trace() -> str:
    return get_request_id()


def _set_cookie(resp: Response, token: str) -> None:
    # M 会话 HttpOnly Cookie；SameSite=Lax；前端不读值
    resp.set_cookie("wa_session", token, httponly=True, samesite="lax", path="/", max_age=86400)


def _clear_cookie(resp: Response) -> None:
    resp.delete_cookie("wa_session", path="/")


def _envelope(data) -> dict:
    return {"data": data, "trace_id": _trace()}


def _actor(request: Request) -> dict:
    """Cookie 会话解析为视图；无有效会话 401 基础语义码。"""
    token = request.cookies.get("wa_session")
    if not token:
        raise service.ServiceError("unauthenticated", "未认证", status_code=401)
    view = service.session_view(token)
    if view is None:
        raise service.ServiceError("unauthenticated", "会话无效或已过期", status_code=401)
    return view


def _same_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    host = request.headers.get("host")
    return bool(origin and host and origin.endswith(f"//{host}"))


@router.post("/login")
def login(body: sch.LoginRequest, request: Request, response: Response):
    """登录：直接会话 200 或挑战 202（OPENAPI-31 LoginAccepted）。"""
    out = service.login_tenant(body.username, body.password, body.tenant_code)
    if out.kind == "session":
        _set_cookie(response, out.session_view["token"])
        data = out.session_view["view"]
        return SingleEnvelope(data=data, trace_id=_trace()).model_dump()
    data = {"challenge_kind": out.kind,
            **({"challenge_id": out.challenge["challenge_id"]} if out.challenge else {}),
            **({"enrollment_challenge_id": out.challenge["challenge_id"]} if out.kind == "enrollment" else {}),
            "expires_at": out.challenge["expires_at"]}
    return SingleEnvelope(data=data, trace_id=_trace()).model_dump()


@router.post("/mfa/verify")
def mfa_verify(body: sch.MfaVerifyRequest, response: Response):
    out = service.mfa_verify(body.challenge_id, body.code)
    _set_cookie(response, out["token"])
    return SingleEnvelope(data=out["view"], trace_id=_trace()).model_dump()


@router.get("/me")
def me(request: Request):
    view = _actor(request)
    return SingleEnvelope(data=view, trace_id=_trace()).model_dump()


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response):
    token = request.cookies.get("wa_session") or ""
    _same = _same_origin(request)
    if not _same:
        raise service.ServiceError("forbidden", "Origin 校验失败", status_code=403)
    service.logout(token)
    _clear_cookie(response)


@router.get("/csrf")
def csrf(request: Request):
    view = _actor(request)
    from app.core.config import Settings

    # CSRF 值绑定当前会话 token：换会话即失效
    return SingleEnvelope(
        data={"token": sec.csrf_token(request.cookies.get("wa_session") or "", Settings().signing_secret)},
        trace_id=_trace(),
    ).model_dump()


@router.post("/mfa/enrollments")
def enroll_start(body: sch.EnrollmentStartRequest):
    if not body.enrollment_challenge_id:
        raise service.ServiceError(sec.STATE_CONFLICT, "已绑定 MFA 的变更需凭据再验证流程（P1 未接线）", status_code=409)
    data = service.start_mfa_enrollment(body.enrollment_challenge_id)
    return SingleEnvelope(data=data, trace_id=_trace()).model_dump()


@router.post("/mfa/enrollments/{enrollment_id}/confirm", status_code=204)
def enroll_confirm(enrollment_id: str, body: sch.EnrollmentConfirmRequest):
    service.confirm_mfa_enrollment(enrollment_id, body.code)
```

> 实现注意：`csrf` 端点 CSRF 值应绑定会话 **id**（service 层 `session_view` 需回传 session_id 才能签名；若 `_build_session_view` 未回传，则在 `session_view` 返回 dict 增加 `"session_id": sess.id`，且 `SingleEnvelope(data=…)` 前剥掉该内部字段）。若按上述代码不可行，按"先往返测试失败 → 最小实现"顺序调整，最终以测试绿为准。

- [ ] **Step 4: 错误处理核实（无代码改动）**

`service.ServiceError` 已在 Task 7 定义为 `AppError` 子类，走 `install_exception_handlers` 既有 AppError 处理器出契约封套——本步只需在 Step 7 全量测试中确认业务码（如 `INVALID_CREDENTIALS`/`CHALLENGE_LOCKED`）出现在响应 `error.code`（Task 9 矩阵已断言）。

- [ ] **Step 5: main.py 挂载**

`Service/app/main.py`：

```python
# 导入区追加
from app.modules.identity.api import router as identity_router

# create_app 内、contracts_router 挂载后追加
app.include_router(identity_router, prefix="/api/v1")
```

- [ ] **Step 6: 契约工件与 TS 类型同步**

Run:

```bash
cd Service && uv run python scripts/export_openapi.py
cd .. && pnpm --filter @wa/api-client run generate
git diff --exit-code -- packages/api-client/src/generated Service/contracts/openapi.lock.json || true
```

Expected: `wrote …openapi.lock.json`；`git diff` 有 **新增 `/api/v1/auth/*` 路径** 的预期差异（契约扩张，非漂移）。

- [ ] **Step 7: 跑测试确认通过**

Run: `cd Service && DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_t02_identity_test uv run pytest tests/test_auth_api.py -v && uv run pytest --no-cov -q && uv run ruff check app tests scripts && uv run mypy app`
Expected: 新路由测试 PASS；全套 PASS；静态干净；契约锁测试 PASS（锁已重导出）。

- [ ] **Step 8: 提交**

```bash
git add Service/app/modules/identity/api.py Service/app/main.py Service/app/core/errors.py Service/app/modules/identity/service.py Service/contracts/openapi.lock.json packages/api-client/src/generated/schema.d.ts Service/tests/test_auth_api.py
git commit -m "feat: auth endpoints login/mfa/me/logout/csrf/enrollments with contract envelope"
```

---

### Task 9: AC01.01/AC01.02 M 面验收矩阵

**Files:**
- Test: `Service/tests/test_ac_identity_matrix.py`（新建）

- [ ] **Step 1: 写验收测试（全部直击 AC 表原文）**

`Service/tests/test_ac_identity_matrix.py`：

```python
"""AC01.01/AC01.02 M 面验收矩阵：数据库为真实 MySQL。"""
import pyotp

from app.modules.identity import security as sec

AC_MATRIX = []
```
（矩阵测试以参数化落地，代码见下）

```python
import pytest

from app.modules.identity import security as sec


def _seed_member(db_engine, make_tenant, make_user, mfa_keyring, tenant_status="active", mfa_bound=False, member_status="active"):
    from sqlalchemy.orm import Session

    t = make_tenant(status=tenant_status)
    user_id = str(uuid.uuid4())
    totp_secret = sec.new_totp_secret() if mfa_bound else None
    encrypted_mfa = (
        mfa_keyring.encrypt(totp_secret, context=f"user-mfa:{user_id}")
        if totp_secret
        else None
    )
    u = make_user(
        id=user_id,
        email_normalized="acme-user@synth.cn",
        password_hash=sec.hash_password("pw-12345678"),
        mfa_secret_ref=encrypted_mfa,
    )
    with Session(db_engine) as s:
        s.execute(
            "INSERT INTO memberships (tenant_id,id,created_at,updated_at,version,user_id,login_name,display_name,status,authz_version) "
            "VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,UNHEX(REPLACE(:u,'-','')),:login,:name,:st,1)",
            {"t": t["id"], "id": f"00000000-0000-4000-8000-{u['id'][-12:]}", "now": u["created_at"],
             "u": u["id"], "login": "acme-user", "name": "验收合成成员", "st": member_status},
        )
        s.commit()
    return t, u


def test_ac01_01_active_member_login_logout(client, db_engine, make_tenant, make_user, mfa_keyring):
    t, u = _seed_member(db_engine, make_tenant, make_user, mfa_keyring)
    r = client.post("/api/v1/auth/login", json={"tenant_code": t["code"], "username": "acme-user", "password": "pw-12345678"})
    assert r.status_code == 200 and r.json()["data"]["tenant_code"] == t["code"]
    r2 = client.get("/api/v1/auth/me")
    assert r2.status_code == 200
    r3 = client.post("/api/v1/auth/logout")
    assert r3.status_code == 204
    client.cookies.clear()
    assert client.get("/api/v1/auth/me").status_code == 401  # 退出旧凭据失效


def test_ac01_01_m_cookie_cannot_use_p_api(client, db_engine, make_tenant, make_user, mfa_keyring):
    _seed_member(db_engine, make_tenant, make_user, mfa_keyring)
    client.post("/api/v1/auth/login", json={"tenant_code": None or "acme", "username": "acme-user", "password": "pw-12345678"})
    # 拿 M cookie 打 P 面（P1 P 面尚未路由=404 亦为拒绝）：
    r = client.get("/api/v1/platform-auth/me")
    assert r.status_code in (401, 404)  # unfound P 面或未认证均不可达


def test_ac01_01_restricted_admin_allowlist(client, db_engine, make_tenant, make_user):
    """悬挂租户合法管理员 restricted：只有财务/解除接入类允许清单权限。"""
    from sqlalchemy.orm import Session

    t = make_tenant(status="suspended")
    u = make_user(password_hash=sec.hash_password("pw-12345678"), mfa_secret_ref=None)
    with Session(db_engine) as s:
        s.execute(
            "INSERT INTO memberships (tenant_id,id,created_at,updated_at,version,user_id,login_name,display_name,status,authz_version) "
            "VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,UNHEX(REPLACE(:u,'-','')),:login,:name,'active',1)",
            {"t": t["id"], "id": f"00000000-0000-4000-8000-{u['id'][-12:]}", "now": u["created_at"],
             "u": u["id"], "login": "admin-acme", "name": "悬挂租户管理员", "st": "active"},
        )
        s.execute(
            "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled) "
            "VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,'管理员',1)",
            {"t": t["id"], "id": f"00000000-0000-4000-8000-{u['id'][-17:][:12]}", "now": u["created_at"]},
        )
        s.execute(
            "INSERT INTO role_permissions (tenant_id,id,created_at,updated_at,version,role_id,permission_code) "
            "SELECT UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(UUID(),'-','')),NOW(6),NOW(6),1,r.id,'tenant.update' FROM roles r WHERE r.tenant_id=UNHEX(REPLACE(:t,'-',''))",
            {"t": t["id"]},
        )
        s.execute(
            "INSERT INTO member_roles (tenant_id,id,created_at,updated_at,version,membership_id,role_id) "
            "SELECT mr.tenant_id,UNHEX(REPLACE(UUID(),'-','')),NOW(6),NOW(6),1,mr.id,r.id "
            "FROM memberships mr JOIN roles r ON r.tenant_id=mr.tenant_id WHERE mr.login_name='admin-acme'",
        )
        s.commit()
    r = client.post("/api/v1/auth/login", json={"tenant_code": t["code"], "username": u["email_normalized"], "password": "pw-12345678"})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["access_mode"] == "restricted"
    assert set(data["permissions"]) <= {"tenant.read", "domains.read"}  # 允许清单收口


def test_ac01_02_mfa_flow_ok_and_replay_denied(client, db_engine, make_tenant, make_user, mfa_keyring):
    from sqlalchemy.orm import Session

    t = make_tenant()
    user_id = str(uuid.uuid4())
    u = make_user(id=user_id, password_hash=sec.hash_password("pw-12345678"), mfa_secret_ref=None)
    with Session(db_engine) as s:
        s.execute(
            "INSERT INTO memberships (tenant_id,id,created_at,updated_at,version,user_id,login_name,display_name,status,authz_version) "
            "VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,UNHEX(REPLACE(:u,'-','')),:login,:name,'active',1)",
            {"t": t["id"], "id": f"00000000-0000-4000-8000-{u['id'][-12:]}", "now": u["created_at"],
             "u": u["id"], "login": "admin2", "name": "未绑 MFA 管理员", "st": "active"},
        )
        s.execute("INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled) "
                  "VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(UUID(),'-','')),NOW(6),NOW(6),1,'管理员',1)", {"t": t["id"]})
        s.execute("INSERT INTO role_permissions (tenant_id,id,created_at,updated_at,version,role_id,permission_code) "
                  "SELECT UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(UUID(),'-','')),NOW(6),NOW(6),1,r.id,'members.update' FROM roles r "
                  "WHERE r.tenant_id=UNHEX(REPLACE(:t,'-',''))", {"t": t["id"]})
        s.execute("INSERT INTO member_roles (tenant_id,id,created_at,updated_at,version,membership_id,role_id) "
                  "SELECT mr.tenant_id,UNHEX(REPLACE(UUID(),'-','')),NOW(6),NOW(6),1,mr.id,r.id FROM memberships mr "
                  "JOIN roles r ON r.tenant_id=mr.tenant_id WHERE mr.login_name='admin2'")
        s.commit()
    r = client.post("/api/v1/auth/login", json={"tenant_code": t["code"], "username": u["email_normalized"], "password": "pw-12345678"})
    assert r.status_code == 202 and r.json()["data"]["challenge_kind"] == "enrollment"
    ecid = r.json()["data"]["enrollment_challenge_id"]
    r2 = client.post("/api/v1/auth/mfa/enrollments", json={"enrollment_challenge_id": ecid})
    assert r2.status_code == 201 or r2.status_code == 200  # 契约 201
    uri = r2.json()["data"]["otpauth_uri"]
    secret = uri.split("secret=")[1].split("&")[0]
    code = pyotp.TOTP(secret).now()
    r3 = client.post(f"/api/v1/auth/mfa/enrollments/{ecid}/confirm", json={"code": code})
    assert r3.status_code == 204
    # 绑定后重登录：进入 MFA 挑战
    r4 = client.post("/api/v1/auth/login", json={"tenant_code": t["code"], "username": u["email_normalized"], "password": "pw-12345678"})
    assert r4.status_code == 202 and r4.json()["data"]["challenge_kind"] == "mfa"
    cid = r4.json()["data"]["challenge_id"]
    r5 = client.post("/api/v1/auth/mfa/verify", json={"challenge_id": cid, "code": pyotp.TOTP(secret).now()})
    assert r5.status_code == 200
    # 挑战单次消费：重放即 409 CHALLENGE_CONSUMED
    r6 = client.post("/api/v1/auth/mfa/verify", json={"challenge_id": cid, "code": pyotp.TOTP(secret).now()})
    assert r6.status_code == 409 and r6.json()["error"]["code"] == "CHALLENGE_CONSUMED"


def test_ac01_02_pending_challenge_has_no_business_access(client, db_engine, make_tenant, make_user, mfa_keyring):
    from sqlalchemy.orm import Session

    t = make_tenant()
    user_id = str(uuid.uuid4())
    user_secret = sec.new_totp_secret()
    u = make_user(
        id=user_id,
        password_hash=sec.hash_password("pw-12345678"),
        mfa_secret_ref=mfa_keyring.encrypt(user_secret, context=f"user-mfa:{user_id}"),
    )
    with Session(db_engine) as s:
        s.execute(
            "INSERT INTO memberships (tenant_id,id,created_at,updated_at,version,user_id,login_name,display_name,status,authz_version) "
            "VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,UNHEX(REPLACE(:u,'-','')),:login,:name,'active',1)",
            {"t": t["id"], "id": f"00000000-0000-4000-8000-{u['id'][-12:]}", "now": u["created_at"],
             "u": u["id"], "login": "ma-admin", "name": "MFA 管理员", "st": "active"},
        )
        s.execute("INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled) "
                  "VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(UUID(),'-','')),NOW(6),NOW(6),1,'管理员',1)", {"t": t["id"]})
        s.execute("INSERT INTO role_permissions (tenant_id,id,created_at,updated_at,version,role_id,permission_code) "
                  "SELECT UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(UUID(),'-','')),NOW(6),NOW(6),1,r.id,'roles.update' FROM roles r "
                  "WHERE r.tenant_id=UNHEX(REPLACE(:t,'-',''))", {"t": t["id"]})
        s.execute("INSERT INTO member_roles (tenant_id,id,created_at,updated_at,version,membership_id,role_id) "
                  "SELECT mr.tenant_id,UNHEX(REPLACE(UUID(),'-','')),NOW(6),NOW(6),1,mr.id,r.id FROM memberships mr "
                  "JOIN roles r ON r.tenant_id=mr.tenant_id WHERE mr.login_name='ma-admin'")
        s.commit()
    r = client.post("/api/v1/auth/login", json={"tenant_code": t["code"], "username": u["email_normalized"], "password": "pw-12345678"})
    assert r.status_code == 202
    # pending 挑战不带会话：me 必须 401
    assert client.get("/api/v1/auth/me").status_code == 401
```

- [ ] **Step 2: 跑验收矩阵**

Run: `cd Service && DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_t02_identity_test uv run pytest tests/test_ac_identity_matrix.py -v`
Expected: 6 条全 PASS（覆盖 AC01.01 登录/退出/旧凭据失效/越权、restricted 允许清单、AC01.02 绑定闭环/单次消费/pending 无权限）。

- [ ] **Step 3: 全套门禁 + 覆盖率**

Run: `cd Service && DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_t02_identity_test uv run pytest -q && uv run ruff check app tests scripts && uv run mypy app && cd .. && pnpm -r run lint && pnpm -r run typecheck`
Expected: 全过；行/分支覆盖 ≥80%（不达标即红，不得调低阈值蒙混）。

- [ ] **Step 4: 提交**

```bash
git add Service/tests/test_ac_identity_matrix.py
git commit -m "test: AC01.01/AC01.02 M-face acceptance matrix on real mysql"
```

---

## 自审记录（本计划写完即自检，供用户核对）

1. **Spec 覆盖**：P1 每任务指向 OPENAPI-31、DATA-MODEL-SPEC、WF01/SM01、AC01.01/AC01.02。P1 不覆盖 password reset/switch tenant/session list（P5）、P bootstrap（P2）、组织/角色/成员管理（P3）、S support access（P4）。
2. **安全与阶段边界**：MFA 不在数据库存明文；`mfa_secrets.py` 使用 AES-GCM AAD 绑定用户或 challenge，密钥通过部署环境注入；CI 只连 `_test` schema，`REQUIRE_MYSQL_TESTS=1` 禁止集成用例被跳过。
3. **已执行的离线验证**：工作记录记录当前执行的测试/静态命令及结果。HTTP/MySQL integration 在缺少允许的执行环境时保持 not_run，不以纸面推演或 lock 生成替代。
4. **剩余范围**：MFA 已绑定账户改绑、lost-MFA recovery、CAPTCHA（DEC13）、P 面、组织管理、支持访问均不属于当前 P1 闭环。

## 执行状态（2026-09-20）

DOC06 已批准 T02-P1（2026-09-17），当前在 `feat/t02-identity` worktree。此表优先于上面原始 TDD 演练稿的空复选框；实现存在不代表对应集成验收通过。

| Task | 当前状态 | 证据与剩余验收 |
| --- | --- | --- |
| 1 响应封套与 422 契约 | 实现；离线部分通过 | ErrorBody、错误封套测试、运行时 OpenAPI lock/schema 检查通过；仍须随全套 CI 再验证。 |
| 2 DB 基础与 UUID 类型 | 实现；MySQL 未验 | 配置/静态检查通过；MySQL 连接、UUID roundtrip 未实跑。 |
| 3 G/T 身份模型 | 实现；metadata 通过、MySQL 未验 | 复合键、MFA 二进制排序规则、邀请 JSON/unsigned 类型和 O2 `root_key TINYINT UNSIGNED` 模型断言通过；迁移后 schema inspector/FK 尚未实跑。 |
| 4 Alembic rev2/rev3 | 实现；migration 未实跑 | rev2 保持不变；rev3 预检邀请 JSON、租户组织关联、重复根、大小写敏感 MFA envelope 前缀和负计数，并在 downgrade 预检 signed-INT 溢出。CI/`check-db` 已配置 up/down/up；MySQL 数据边界仍未验证。 |
| 5 MySQL 测试夹具 | 实现；MySQL 未验 | `_test` schema fail-closed、迁移与清表夹具已接入；尚未在真实 MySQL 执行。 |
| 6 安全原语与 MFA keyring | 离线通过 | Argon2/TOTP/token/CSRF、AES-GCM AAD、旧 key 读取、过期 pending 清理和 remaining 清点有专项测试；remaining 非零时 CLI 返回 2。数据库 CAS/清理集成已写但未验。 |
| 7 身份领域服务 | 实现；原子性/能力存储/CAS 单测通过，MySQL 流程未验 | MFA challenge/session 单事务；普通 session 在 view 构造后提交；challenge hash-only；tenant login_name 优先全局 email；archived 拒绝。MySQL 回滚/并发用例已写但未运行。 |
| 8 M 面路由与契约 | 实现；schema 与无 DB 入口请求通过，DB 请求未验 | `/auth` ErrorBody/M Cookie/capability 已锁定；CSRF/enrollment 成功模型已接入；cross-origin/未认证入口沙箱外通过。需要 DB 的完整请求仍未运行。 |
| 9 AC01.01/AC01.02 验收矩阵 | 测试已写；未运行 | MySQL 集成矩阵在 `Service/tests/test_auth_api.py`；AC01.01/AC01.02 保持 `not_run`，须通过隔离 CI MySQL gate。 |

截至 2026-09-21 的完整无数据库 pytest 为 `81 passed, 25 skipped`；25 项均依赖 MySQL fixture。API client 生成、lint/typecheck 通过，Vitest `5 passed`；离线 uv lock check 通过。结构化报告 line coverage 为 737/974=75.67%、branch coverage 为 76/198=38.38%，两项均未达 80%；独立 gate 已接入 `check-db` 与 CI。CI/本地 `check-db` 已配置 rev2/rev3 upgrade→downgrade→upgrade，workflow push 范围含 `feat/**`，待本分支推送后实跑。数据库 migration/FK/JSON/unsigned/CAS 轮换及 AC01.01/AC01.02 仍无通过证据。已增加非管理员直登/CSRF、pending 无权限、purpose 不互换、archived 拒绝、login_name 冲突、轮换清理/remaining 和事务回滚的 MySQL 用例。完整记录见 `docs/WORK-LOG.md`。
