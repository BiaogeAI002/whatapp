# T02-P2 平台身份（P 面）+ 登录节流 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 交付 T02-P2：平台成员（P）认证闭环（bootstrap CLI + platform-auth 路由组 + 平台 enrollment），同时落地共享登录节流原语并清偿 T02-P1 终审加固批（LOW-1/3/5）。

**Architecture:** 复用 P1 已铺好的地基——`auth_challenges.audience='platform'`（表列已就位，`tenant_id` 对 platform 受众为 NULL）、`users` 表共享（MFA 密文同一 keyring/AAD 体系）、`platform_*` 五表 rev2 已落库并含 `platform_admin` 种子角色。新增 `auth_failure_counters` 表承载登录失败节流（scope+identity_hash，不论账号是否存在都计数，防锁定行为探测账号存在性）。服务层新增 `services/{throttle,platform_auth,platform_admin}.py`；路由新增 `platform_api.py`（独立 `wa_platform_session` Cookie，M Cookie 不被 P 端点接受）。

**Tech Stack:** FastAPI + SQLAlchemy 2.0 sync + Alembic（rev4）+ MySQL 8.4（`*_test` schema）+ pyotp/argon2（复用 `security.py` 原语）。

**契约依据（implementer 必读）:** `docs/api/API-CONTRACT.md` §1（错误表，含 429 RATE_LIMITED+Retry-After）、§2 `PlatformSessionView` 字段白名单、API01 平台认证段（platform-auth/login 必 MFA、202 挑战、enrollment challenge 不与 tenant 互换、无公开 bootstrap API）、SM01（P 始终需要 MFA；challenge 5 分钟/5 次）；`docs/api/OPENAPI-31.json` 已含 `/platform-auth/*` 全组路径（以其中 schema 为响应字段权威）。AC 对应 `docs/quality/ACCEPTANCE.md` AC01.01 的 P 子范围与 AC01.02 的 audience 隔离。

**范围外（不做）:** P 业务接口（/tenants 等，属后续相位）、CAPTCHA（DEC13 pending，收到 captcha 字段一律 400 拒绝，与 tenant 现行一致）、已绑定 MFA 改绑/lost-MFA 恢复、过期挑战行清理（挂 DEC05 保留期）、`__Host-` 前缀与反代约定（已登记 §6 上线门槛）。

---

## 文件结构地图

| 文件 | 动作 | 职责 |
| --- | --- | --- |
| `Service/app/core/errors.py` | 改 | AppError 支持 headers（Retry-After） |
| `Service/app/modules/identity/models.py` | 改 | 新增 AuthFailureCounter |
| `Service/migrations/versions/<rev4>.py` | 建 | auth_failure_counters 建表/删表 |
| `Service/app/modules/identity/services/throttle.py` | 建 | 失败计数/锁定/重置 |
| `Service/app/modules/identity/services/authentication.py` | 改 | 节流接线、时序等量化、create_challenge audience 参数、`_pending_challenge` 抽取 |
| `Service/app/modules/identity/services/enrollment.py` | 改 | audience 参数化（tenant/platform 共用） |
| `Service/app/modules/identity/services/rotation.py` | 改 | 坏信封逐行跳过 |
| `Service/app/modules/identity/services/platform_auth.py` | 建 | 平台登录/验证/会话视图/退出 |
| `Service/app/modules/identity/services/platform_admin.py` | 建 | bootstrap 事务（user+membership+role+enrollment challenge） |
| `Service/scripts/bootstrap_platform_admin.py` | 建 | 运维一次性初始化 CLI |
| `Service/app/modules/identity/platform_api.py` | 建 | /platform-auth 路由组 |
| `Service/app/modules/identity/schemas.py` | 改 | PlatformLoginRequest / PlatformSessionView |
| `Service/app/main.py` | 改 | 挂载 platform router |
| `Service/tests/conftest.py` | 改 | _TABLES 加 auth_failure_counters、platform 工厂 |
| `Service/tests/**` | 建/改 | 各任务测试（见任务内路径） |

---

### Task 1: 终审加固批（LOW-3 / LOW-1 / LOW-5）

**Files:**
- Modify: `Service/app/modules/identity/api.py:71-77`（`_check_csrf`）
- Modify: `Service/app/modules/identity/services/authentication.py:60-96`（`login_tenant`）
- Modify: `Service/app/modules/identity/services/rotation.py:42-60,82-104`
- Test: `Service/tests/unit/identity/test_identity_api_unit.py`、`Service/tests/integration/identity/test_throttle_timing.py`（本任务先建该文件放时序/轮换用例，Task 2 续用）

- [x] **Step 1: 失败测试——非 ASCII CSRF 头必须 403 而非 500**

在 `tests/unit/identity/test_identity_api_unit.py` 追加（该文件已有 `_request`/`_assert_service_error` 辅助，直接复用）：

```python
def test_csrf_rejects_non_ascii_token_as_403_not_500():
    # 非 ASCII 头值会让 compare_digest(str,str) 抛 TypeError 走兜底 500；
    # 语义应是校验失败 403（fail-closed 不变，只是错误级别正确）
    from starlette.requests import Request as StarletteRequest

    scope = {
        "type": "http", "method": "POST", "path": "/",
        "headers": [(b"x-csrf-token", "令牌-非ascii".encode())],
    }
    request = StarletteRequest(scope)
    _assert_service_error(
        FORBIDDEN,
        lambda: api._check_csrf(request, "session-id"),
    )
```

- [x] **Step 2: 运行确认失败**

Run: `cd Service && uv run pytest -q --no-cov tests/unit/identity/test_identity_api_unit.py -k non_ascii`
Expected: FAIL（当前抛 TypeError 走 500 路径）

- [x] **Step 3: 实现——比较前先做 ASCII 检查**

`api.py` `_check_csrf` 改为：

```python
def _check_csrf(request: Request, session_id: str) -> None:
    if not _same_origin(request):
        raise service.ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    provided = request.headers.get("X-CSRF-Token")
    # 非 ASCII 头值在 compare_digest(str, str) 抛 TypeError 会变 500；先挡在比较前，保持 403 语义
    if provided is None or not provided.isascii():
        raise service.ServiceError(FORBIDDEN, "CSRF 校验失败", status_code=403)
    expected = sec.csrf_token(session_id, request.app.state.settings.signing_secret)
    if not hmac.compare_digest(provided, expected):
        raise service.ServiceError(FORBIDDEN, "CSRF 校验失败", status_code=403)
```

- [x] **Step 4: 过测**

Run: `uv run pytest -q --no-cov tests/unit/identity/test_identity_api_unit.py`
Expected: PASS（原有用例 + 新用例）

- [x] **Step 5: 失败测试——租户缺失路径查询数与密码错路径一致**

新建 `Service/tests/integration/identity/test_throttle_timing.py`：

```python
"""时序侧信道等量化：租户不存在与密码错误的 SQL 次数必须一致。"""

import pytest
from sqlalchemy import event
from starlette.testclient import TestClient


@pytest.fixture()
def query_counter(db_engine, migrated, clean_tables):
    counter = {"n": 0}

    def _incr(*_a, **_k):
        counter["n"] += 1

    event.listen(db_engine, "before_cursor_execute", _incr)
    yield counter
    event.remove(db_engine, "before_cursor_execute", _incr)


def _login(client: TestClient, tenant_code: str, username: str, password: str):
    return client.post(
        "/api/v1/auth/login",
        json={"tenant_code": tenant_code, "username": username, "password": password},
        headers={"origin": "http://testserver"},
    )


def test_missing_tenant_executes_same_query_count_as_wrong_password(
    client, query_counter, make_tenant, make_user
):
    tenant = make_tenant()
    make_user(email_normalized="known@synth.cn")

    # 路径 A：租户不存在
    query_counter["n"] = 0
    missing = _login(client, "ghost-tenant", "known@synth.cn", "wrong-password")
    assert missing.status_code == 401
    count_missing = query_counter["n"]

    # 路径 B：租户存在、成员不存在（同用户名走 email 兜底查询链）
    query_counter["n"] = 0
    wrong = _login(client, tenant["code"], "known@synth.cn", "wrong-password")
    assert wrong.status_code == 401
    count_wrong = query_counter["n"]

    # 两条失败路径 SQL 次数必须相等（响应体已统一；这里抹平查询数差异）
    assert count_missing == count_wrong, (count_missing, count_wrong)
```

- [x] **Step 6: 运行确认失败**

Run: `DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test' REQUIRE_MYSQL_TESTS=1 uv run pytest -q --no-cov tests/integration/identity/test_throttle_timing.py`
Expected: FAIL（租户缺失路径少 2 条查询）

- [x] **Step 7: 实现——tenant 为 None 时执行等量空查询**

`services/authentication.py`：模块顶部加 `_ZERO_ID = "00000000-0000-4000-8000-000000000000"`；`login_tenant` 的 `else`（`tenant is None`）分支补等量查询：

```python
        if tenant is not None:
            # ……原 member/user 查找链不动
        else:
            # 租户不存在也执行等量查询：响应体已统一，这里抹平与“租户存在”路径的
            # 语句数差异，不给时序侧信道留可测缝隙
            session.execute(
                select(Membership).where(Membership.id == _ZERO_ID)
            ).scalar_one_or_none()
            session.execute(select(User).where(User.id == _ZERO_ID)).scalar_one_or_none()
```

（若 Step 5 两条路径语句数仍不齐，以测试为准补齐到相等——测试断言两路径相等，不是绝对数。）

- [x] **Step 8: 过测 + 全量回归**

Run: `REQUIRE_MYSQL_TESTS=1 uv run pytest -q --no-cov`
Expected: 全部 PASS

- [x] **Step 9: 失败测试——轮换遇坏信封跳过并留在 remaining**

`tests/integration/identity/test_throttle_timing.py` 追加：

```python
def test_rotation_skips_envelopes_with_unknown_key(make_user, clean_tables, db_engine):
    from sqlalchemy import text

    from app.modules.identity import security as sec
    from app.modules.identity.services.common import keyring
    from app.modules.identity.services.rotation import rotate_mfa_secrets

    good = make_user(mfa_secret_ref=None)
    ghost = make_user(mfa_secret_ref=None)
    enc = keyring().encrypt(sec.new_totp_secret(), context=f"user-mfa:{good['id']}")
    with db_engine.begin() as conn:
        conn.execute(
            text("UPDATE users SET mfa_secret_ref=:r WHERE id=UNHEX(REPLACE(:i,'-',''))"),
            {"r": enc, "i": good["id"]},
        )
        # 幽灵 key id：密文形态合法但 keyring 不含该 key
        conn.execute(
            text("UPDATE users SET mfa_secret_ref=:r WHERE id=UNHEX(REPLACE(:i,'-',''))"),
            {"r": "enc:v1:ghostkey:AAAA:BBBB", "i": ghost["id"]},
        )

    result = rotate_mfa_secrets(batch_size=10)
    assert result["users_rotated"] == 1          # 只有可解密行被轮换
    assert result["users_remaining"] == 1        # 坏信封留在 remaining，不抛异常、不卡批
```

- [x] **Step 10: 运行确认失败**

Run: `REQUIRE_MYSQL_TESTS=1 uv run pytest -q --no-cov tests/integration/identity/test_throttle_timing.py -k rotation`
Expected: FAIL（当前 SecretKeyError 令整批抛出）

- [x] **Step 11: 实现——rotation 逐行容错**

`services/rotation.py` 顶部补导入 `from app.modules.identity.mfa_secrets import SecretKeyError`；users 循环体与 challenges 循环体的 `keys.rotate(...)` 调用分别包裹：

```python
        for user in users:
            old_envelope = user.mfa_secret_ref
            if old_envelope is None:
                continue
            try:
                replacement = keys.rotate(old_envelope, context=f"user-mfa:{user.id}")
            except SecretKeyError:
                # 引用未配置旧 key 的信封：跳过该行并留在 remaining，不让单行卡死整批重跑
                continue
            if replacement == old_envelope:
                continue
            # ……原 UPDATE 不变
```

challenges 循环同理（context 为 `challenge-mfa:{challenge.id}`）。

- [x] **Step 12: 过测 + 提交**

Run: `REQUIRE_MYSQL_TESTS=1 uv run pytest -q --no-cov && uv run ruff check app tests scripts && uv run mypy app`
Expected: 全过

```bash
git add Service/app/modules/identity/api.py Service/app/modules/identity/services/authentication.py Service/app/modules/identity/services/rotation.py Service/tests/unit/identity/test_identity_api_unit.py Service/tests/integration/identity/test_throttle_timing.py
git commit -m "fix: P1 终审加固批——CSRF 非 ASCII 403、登录时序等量、轮换坏信封逐行跳过"
```

---

### Task 2: 登录节流（auth_failure_counters + 服务原语 + tenant 接线）

**Files:**
- Modify: `Service/app/core/errors.py`（AppError.headers）
- Modify: `Service/app/modules/identity/models.py`（AuthFailureCounter）
- Create: `Service/migrations/versions/<rev4>_auth_failure_counters.py`
- Create: `Service/app/modules/identity/services/throttle.py`
- Modify: `Service/app/modules/identity/services/authentication.py`（login_tenant 接线）
- Modify: `Service/tests/conftest.py`（_TABLES）

- [x] **Step 1: 失败测试——AppError 携带 Retry-After 头**

`tests/unit/contracts/test_app.py` 追加：

```python
def test_app_error_headers_reach_response():
    # 429 类业务错误必须能把 Retry-After 透传到响应头（契约 §1）
    from app.core.errors import AppError, RATE_LIMITED

    app = create_app(Settings(app_env="test"))
    handler = app.exception_handlers[AppError]

    async def call():
        req = Request(scope={"type": "http", "method": "GET", "path": "/x", "headers": []})
        return await handler(
            req,
            AppError(RATE_LIMITED, "过频", status_code=429, headers={"Retry-After": "900"}),
        )

    import asyncio
    import json

    resp = asyncio.run(call())
    assert resp.status_code == 429
    assert resp.headers["retry-after"] == "900"
    assert json.loads(resp.body)["error"]["code"] == "RATE_LIMITED"
```

- [x] **Step 2: 运行确认失败**

Run: `uv run pytest -q --no-cov tests/unit/contracts/test_app.py -k headers_reach`
Expected: FAIL（AppError 无 headers 参数）

- [x] **Step 3: 实现——AppError/封套支持 headers**

`app/core/errors.py`：

```python
class AppError(Exception):
    """业务错误：code 为锁定机器码，message 用户可读（不含 secret）；
    headers 携带契约要求的响应头（如 429 RATE_LIMITED 的 Retry-After）。"""

    def __init__(
        self, code: str, message: str, status_code: int = 400, details=None,
        headers: dict[str, str] | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details
        self.headers = headers
```

`_envelope` 签名加 `headers: dict[str, str] | None = None`，`JSONResponse(..., headers=headers)`；`_app_error_handler` 传 `exc.headers`。`ServiceError`（common.py）无自有 `__init__`，自动继承。

- [x] **Step 4: 过测**；Run 同 Step 2，Expected: PASS

- [x] **Step 5: 失败测试——表结构（先写 inspector 用例）**

`tests/integration/identity/test_throttle_timing.py` 追加：

```python
def test_auth_failure_counters_table_exists_with_expected_shape(db_engine, migrated):
    from sqlalchemy import inspect

    cols = {c["name"] for c in inspect(db_engine).get_columns("auth_failure_counters")}
    assert cols == {"scope", "identity_hash", "failures", "locked_until", "updated_at"}
    pk = inspect(db_engine).get_pk_constraint("auth_failure_counters")
    assert set(pk["constrained_columns"]) == {"scope", "identity_hash"}
```

- [x] **Step 6: 确认失败**；Run: `REQUIRE_MYSQL_TESTS=1 uv run pytest -q --no-cov tests/integration/identity/test_throttle_timing.py -k counters_table`
Expected: FAIL（表不存在）

- [x] **Step 7: 实现——模型 + rev4 迁移 + conftest**

`models.py`（sqlalchemy 导入块若缺 `PrimaryKeyConstraint` 则补）：

```python
class AuthFailureCounter(Base):
    """登录失败计数（G）：按 scope+identity_hash 计数锁定。identity 是所提交凭据的
    sha256，账号不存在同样计数——防止用锁定行为探测账号存在性。"""

    __tablename__ = "auth_failure_counters"
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    identity_hash: Mapped[str] = mapped_column(
        VARCHAR(64, collation="ascii_bin"), nullable=False
    )
    failures: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    updated_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False, default=_utcnow)
    __table_args__ = (
        PrimaryKeyConstraint("scope", "identity_hash", name="pk_auth_failure_counters"),
    )
```

迁移：**先建模型，再 `uv run alembic revision --autogenerate -m "auth_failure_counters"` 生成 rev4**（down_revision=4f3a2c91d6e8），核对生成文件与本目标一致：

```python
def upgrade() -> None:
    op.create_table(
        "auth_failure_counters",
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("identity_hash", mysql.VARCHAR(length=64, collation="ascii_bin"), nullable=False),
        sa.Column("failures", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("locked_until", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("scope", "identity_hash", name="pk_auth_failure_counters"),
    )


def downgrade() -> None:
    op.drop_table("auth_failure_counters")
```

`tests/conftest.py` 的 `_TABLES` 头部插入 `"auth_failure_counters",`。

- [x] **Step 8: 零漂移核验**；Run:
`DATABASE_URL=... uv run alembic upgrade head && uv run alembic check && REQUIRE_MYSQL_TESTS=1 uv run pytest -q --no-cov tests/integration/identity/test_throttle_timing.py`
Expected: `No new upgrade operations detected` + PASS

- [x] **Step 9: 失败测试——节流语义（5 锁 15 分钟、不存在身份同锁、成功清零）**

`tests/integration/identity/test_throttle_timing.py` 追加：

```python
def test_login_locks_after_five_failures_with_retry_after(client, make_tenant):
    tenant = make_tenant()
    body = {"tenant_code": tenant["code"], "username": "nobody@synth.cn", "password": "x" * 8}
    for _ in range(5):
        r = _login(client, body["tenant_code"], body["username"], body["password"])
        assert r.status_code == 401
    sixth = _login(client, body["tenant_code"], body["username"], body["password"])
    assert sixth.status_code == 429
    assert sixth.json()["error"]["code"] == "RATE_LIMITED"
    assert int(sixth.headers["retry-after"]) > 0


def test_lock_applies_to_nonexistent_identity_too(client, make_tenant):
    # 不存在的租户/账号也必须同样锁定：否则锁定行为本身成为账号存在性预言
    make_tenant()
    for _ in range(5):
        _login(client, "ghost-tenant", "nobody@synth.cn", "x" * 8)
    assert _login(client, "ghost-tenant", "nobody@synth.cn", "x" * 8).status_code == 429


def test_reset_clears_counter(db_engine, clean_tables):
    from sqlalchemy import text

    from app.modules.identity.services.throttle import record_failure, reset
    from app import db as appdb

    with appdb.session() as s:
        record_failure(s, "tenant", "acme|mira@synth.cn")
        reset(s, "tenant", "acme|mira@synth.cn")
        assert s.execute(text("SELECT failures FROM auth_failure_counters")).scalar_one() == 0
```

- [x] **Step 10: 确认失败**；Run: `REQUIRE_MYSQL_TESTS=1 uv run pytest -q --no-cov tests/integration/identity/test_throttle_timing.py`
Expected: 新用例 FAIL（无节流）

- [x] **Step 11: 实现——throttle 服务 + login_tenant 接线**

新建 `services/throttle.py`：

```python
"""登录失败节流：按 scope+所提交身份的哈希计数锁定；账号不存在同样计数。
锁定期满自动清零重开；成功认证立即清零。锁阈值/窗口是产品参数，收敛于本文件。"""

from datetime import timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.modules.identity import security as sec
from app.modules.identity.models import AuthFailureCounter
from app.modules.identity.services.common import now

LOCK_THRESHOLD = 5
LOCK_SECONDS = 15 * 60


def _hash(scope: str, raw: str) -> str:
    return sec.token_hash(f"{scope}|{raw.strip().lower()}")


def check(session: Session, scope: str, raw: str) -> int | None:
    """已锁定返回剩余秒数；未锁/锁已过期（顺带清零）返回 None。"""
    row = session.execute(
        select(AuthFailureCounter).where(
            AuthFailureCounter.scope == scope,
            AuthFailureCounter.identity_hash == _hash(scope, raw),
        )
    ).scalar_one_or_none()
    if row is None or row.locked_until is None:
        return None
    current = now()
    if row.locked_until <= current:
        session.execute(
            text(
                "UPDATE auth_failure_counters SET failures=0, locked_until=NULL, updated_at=:now "
                "WHERE scope=:scope AND identity_hash=:h"
            ),
            {"scope": scope, "h": _hash(scope, raw), "now": current},
        )
        session.commit()
        return None
    return max(1, int((row.locked_until - current).total_seconds()))


def record_failure(session: Session, scope: str, raw: str) -> None:
    """失败 +1；达到阈值置 15 分钟锁定窗。单条 UPSERT 原子完成，无并发竞态。"""
    current = now()
    session.execute(
        text(
            "INSERT INTO auth_failure_counters (scope, identity_hash, failures, locked_until, updated_at) "
            "VALUES (:scope, :h, 1, NULL, :now) "
            "ON DUPLICATE KEY UPDATE failures=failures+1, "
            "locked_until=CASE WHEN failures>=:threshold THEN :lock_until ELSE locked_until END, "
            "updated_at=:now"
        ),
        {
            "scope": scope,
            "h": _hash(scope, raw),
            "now": current,
            "threshold": LOCK_THRESHOLD,
            "lock_until": current + timedelta(seconds=LOCK_SECONDS),
        },
    )
    session.commit()


def reset(session: Session, scope: str, raw: str) -> None:
    session.execute(
        text(
            "UPDATE auth_failure_counters SET failures=0, locked_until=NULL, updated_at=:now "
            "WHERE scope=:scope AND identity_hash=:h"
        ),
        {"scope": scope, "h": _hash(scope, raw), "now": now()},
    )
    session.commit()
```

（MySQL `ON DUPLICATE KEY UPDATE` 赋值按声明顺序生效：先 `failures=failures+1`，后置 `locked_until` 的 CASE 读到的是已增值——第 5 次失败置锁。）

`services/authentication.py` `login_tenant`：函数体开头（`with db.session() as session:` 之后第一句）：

```python
        identity = f"{tenant_code}|{username.strip().lower()}"
        retry_after = throttle.check(session, "tenant", identity)
        if retry_after is not None:
            raise ServiceError(
                sec.RATE_LIMITED, "尝试次数过多，请稍后再试", status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
```

在两处 `raise ServiceError(sec.INVALID_CREDENTIALS, ...401)` 之前各插一行 `throttle.record_failure(session, "tenant", identity)`；在三个 `return`（session 直发 / MFA 挑战 / enrollment 挑战——密码已验证通过）之前插 `throttle.reset(session, "tenant", identity)`。文件顶部补 `from app.modules.identity.services import throttle`。

- [x] **Step 12: 过测 + 全量 + 门禁**；Run:
`REQUIRE_MYSQL_TESTS=1 uv run pytest -q --cov-report=json:coverage.json && uv run python scripts/check_coverage.py coverage.json && uv run ruff check app tests scripts && uv run mypy app`
Expected: 全过（覆盖率不降）

- [x] **Step 13: 提交**

```bash
git add Service/app/core/errors.py Service/app/modules/identity/models.py Service/migrations/versions Service/app/modules/identity/services/throttle.py Service/app/modules/identity/services/authentication.py Service/tests/conftest.py Service/tests/integration/identity/test_throttle_timing.py Service/tests/unit/contracts/test_app.py
git commit -m "feat: 登录失败节流——auth_failure_counters 表、429 RATE_LIMITED+Retry-After、tenant 登录接线"
```

---

### Task 3: 挑战 audience 参数化 + 平台认证服务（含平台 enrollment）

**Files:**
- Modify: `Service/app/modules/identity/services/authentication.py`（`_pending_challenge` 抽取、`create_challenge` audience 参数）
- Modify: `Service/app/modules/identity/services/enrollment.py`（audience 参数）
- Create: `Service/app/modules/identity/services/platform_auth.py`
- Test: `Service/tests/unit/identity/test_platform_service.py`

- [x] **Step 1: 失败测试——服务面关键行为**

新建 `Service/tests/unit/identity/test_platform_service.py`（桩式或集成式由实现者定，与文件内既有风格一致；两条最低断言）：

```python
"""平台认证服务：P 恒返挑战（必 MFA）、audience 不可互换。"""


def test_platform_login_never_returns_session_directly(...):
    # SM01：P 始终需要 MFA——已绑定→login 挑战；未绑定→enrollment 挑战；绝不直发会话
    outcome = platform_auth.platform_login("ops@synth.cn", "Passw0rd!123")
    assert outcome.kind in {"mfa", "enrollment"}
    assert outcome.challenge_id


def test_tenant_challenge_rejected_on_platform_verify(...):
    # tenant audience 的挑战用于 platform 验证必须 409 CHALLENGE_EXPIRED
    with pytest.raises(ServiceError) as err:
        platform_auth.verify_platform_mfa(tenant_challenge_capability, "123456")
    assert err.value.code == "CHALLENGE_EXPIRED"
```

- [x] **Step 2: 确认失败**；Run: `uv run pytest -q --no-cov tests/unit/identity/test_platform_service.py`
Expected: FAIL（platform_auth 不存在）

- [x] **Step 3: 实现——抽取 `_pending_challenge` + audience 参数**

`authentication.py` 的 `create_challenge` 改签名（调用方同步改）：

```python
def create_challenge(
    session: Session,
    *,
    user_id: str,
    subject_id: str,
    purpose: str,
    audience: str = "tenant",
    tenant_id: str | None = None,
) -> tuple[str, Any]:
```

函数体内 `audience=audience`、`tenant_id=tenant_id`（platform 受众传 None，模型注释已约定该列语义）。

新增共享守卫（tenant verify 与 enrollment 现有重复块全部替换为对它的调用，拒绝语义/文案/状态码不变）：

```python
def _pending_challenge(
    session: Session, capability: str, *, audience: str, purpose: str
) -> AuthChallenge:
    """按 capability 哈希取挑战并统一做 audience/purpose/状态/过期守卫；
    tenant 与 platform 两条验证路径共用，保证拒绝语义完全一致。"""
    challenge = session.execute(
        select(AuthChallenge).where(AuthChallenge.challenge_hash == sec.token_hash(capability))
    ).scalar_one_or_none()
    if challenge is None or challenge.audience != audience or challenge.purpose != purpose:
        raise ServiceError(sec.CHALLENGE_EXPIRED, "挑战不存在或已过期", status_code=409)
    if challenge.status == "locked":
        raise ServiceError(sec.CHALLENGE_LOCKED, "错误次数过多，请重新登录", status_code=409)
    if challenge.status == "consumed":
        raise ServiceError(sec.CHALLENGE_CONSUMED, "挑战已被处理", status_code=409)
    if challenge.status != "pending":
        raise ServiceError(sec.CHALLENGE_EXPIRED, "挑战不存在或已过期", status_code=409)
    if challenge.expires_at <= now():
        expire_challenge(session, challenge)
        raise ServiceError(sec.CHALLENGE_EXPIRED, "挑战不存在或已过期", status_code=409)
    return challenge
```

`enrollment.py` 两个函数签名加 `audience: str = "tenant"`，守卫块换 `_pending_challenge(session, capability, audience=audience, purpose="mfa_enrollment")`；subject 校验分支化：

```python
def _enrollment_subject_active(session: Session, challenge: AuthChallenge) -> bool:
    user = session.execute(select(User).where(User.id == challenge.user_id)).scalar_one_or_none()
    if user is None or user.disabled:
        return False
    if challenge.audience == "platform":
        membership = session.execute(
            select(PlatformMembership).where(PlatformMembership.id == challenge.subject_id)
        ).scalar_one_or_none()
        return membership is not None and membership.status == "active"
    member = session.execute(
        select(Membership).where(
            Membership.tenant_id == challenge.tenant_id,
            Membership.id == challenge.subject_id,
        )
    ).scalar_one_or_none()
    return member is not None and member.status == "active"
```

（保留原“身份不可用 → 409”对外行为不变。）

- [x] **Step 4: 实现——platform_auth.py 全文**

```python
"""平台成员（P）认证：无租户依赖，登录必 MFA（SM01）。
会话独立于 tenant（platform_sessions 表），M Cookie 不能换取 P 会话。"""

from datetime import timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import db
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyError
from app.modules.identity.models import PlatformMembership, PlatformSession, User
from app.modules.identity.services import throttle
from app.modules.identity.services.authentication import (
    _DUMMY_PASSWORD_HASH,
    _pending_challenge,
    create_challenge,
    record_challenge_failure,
)
from app.modules.identity.services.common import (
    LoginResult,
    ServiceError,
    iso,
    keyring,
    now,
    rowcount,
)


def platform_login(email: str, password: str) -> LoginResult:
    identity = email.strip().lower()
    with db.session() as session:
        retry_after = throttle.check(session, "platform", identity)
        if retry_after is not None:
            raise ServiceError(
                sec.RATE_LIMITED, "尝试次数过多，请稍后再试", status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
        user = session.execute(
            select(User).where(User.email_normalized == identity)
        ).scalar_one_or_none()
        membership = None
        if user is not None:
            membership = session.execute(
                select(PlatformMembership).where(PlatformMembership.user_id == user.id)
            ).scalar_one_or_none()
        password_hash = user.password_hash if user is not None else _DUMMY_PASSWORD_HASH
        password_ok = sec.verify_password(password_hash, password)
        if (
            user is None
            or membership is None
            or membership.status != "active"
            or user.disabled
            or not password_ok
        ):
            throttle.record_failure(session, "platform", identity)
            raise ServiceError(sec.INVALID_CREDENTIALS, "邮箱或密码不正确", status_code=401)
        throttle.reset(session, "platform", identity)
        # P 始终需要 MFA：已绑定走 login 挑战，未绑定只允许 enrollment（WF01/SM01）
        purpose = "login" if user.mfa_secret_ref else "mfa_enrollment"
        challenge_id, expires_at = create_challenge(
            session,
            user_id=user.id,
            subject_id=membership.id,
            purpose=purpose,
            audience="platform",
            tenant_id=None,
        )
        return LoginResult(
            "mfa" if purpose == "login" else "enrollment",
            challenge_id=challenge_id,
            expires_at=expires_at,
        )


def platform_permissions(session: Session, membership_id: str) -> set[str]:
    rows = session.execute(
        text(
            "SELECT DISTINCT rp.permission_code FROM platform_member_roles mr "
            "JOIN platform_roles r ON r.id=mr.role_id AND r.enabled=1 "
            "JOIN platform_role_permissions rp ON rp.role_id=r.id "
            "WHERE mr.platform_membership_id=UNHEX(REPLACE(:mid,'-',''))"
        ),
        {"mid": membership_id},
    )
    return {row[0] for row in rows}


def verify_platform_mfa(challenge_id: str, code: str, *, settings=None) -> dict[str, Any]:
    with db.session() as session:
        challenge = _pending_challenge(session, challenge_id, audience="platform", purpose="login")
        user = session.execute(select(User).where(User.id == challenge.user_id)).scalar_one()
        membership = session.execute(
            select(PlatformMembership).where(PlatformMembership.id == challenge.subject_id)
        ).scalar_one_or_none()
        if user.disabled or membership is None or membership.status != "active":
            raise ServiceError(sec.INVALID_CREDENTIALS, "身份不可用", status_code=403)
        try:
            secret = keyring(settings).decrypt(
                user.mfa_secret_ref or "", context=f"user-mfa:{user.id}"
            )
        except SecretKeyError as exc:
            raise ServiceError(sec.SERVICE_UNAVAILABLE, "MFA 凭据不可用", status_code=503) from exc
        if not sec.totp_verify(secret, code):
            record_challenge_failure(session, challenge)
            raise ServiceError(sec.MFA_CODE_INVALID, "验证码不正确", status_code=401)
        consumed = session.execute(
            text(
                "UPDATE auth_challenges SET status='consumed',consumed_at=:now,updated_at=:now "
                "WHERE challenge_hash=:h AND status='pending' AND purpose='login' "
                "AND audience='platform' AND expires_at>:now"
            ),
            {"h": sec.token_hash(challenge_id), "now": now()},
        )
        if rowcount(consumed) != 1:
            session.rollback()
            raise ServiceError(sec.CHALLENGE_CONSUMED, "挑战已被处理", status_code=409)
        token = sec.new_session_token()
        current = now()
        expires_at = current + timedelta(hours=24)  # 会话时长候选，DEC11 冻结前与 tenant 一致
        ps = PlatformSession(
            id=str(uuid4()),
            platform_membership_id=membership.id,
            token_hash=sec.token_hash(token),
            status="active",
            expires_at=expires_at,
            last_seen_at=current,
            authz_version=membership.authz_version,
            created_at=current,
            updated_at=current,
            version=1,
        )
        session.add(ps)
        session.flush()
        view = _platform_view(session, ps, membership)
        session.commit()
        return {"token": token, "view": view}


def _platform_view(
    session: Session, ps: PlatformSession, membership: PlatformMembership
) -> dict[str, Any]:
    # PlatformSessionView 字段白名单（契约 §2）：无 tenant_code/membership 身份、无 secret
    return {
        "platform_member_id": membership.id,
        "display_name": membership.display_name,
        "permissions": sorted(platform_permissions(session, membership.id)),
        "authz_version": ps.authz_version,
        "expires_at": iso(ps.expires_at),
        "_session_id": ps.id,
    }


def platform_session_view(token: str) -> dict[str, Any] | None:
    with db.session() as session:
        ps = session.execute(
            select(PlatformSession).where(PlatformSession.token_hash == sec.token_hash(token))
        ).scalar_one_or_none()
        current = now()
        if ps is None or ps.status != "active":
            return None
        if ps.expires_at <= current:
            session.execute(
                text(
                    "UPDATE platform_sessions SET status='expired',updated_at=:now "
                    "WHERE id=UNHEX(REPLACE(:id,'-','')) AND status='active'"
                ),
                {"id": ps.id, "now": current},
            )
            session.commit()
            return None
        membership = session.execute(
            select(PlatformMembership).where(
                PlatformMembership.id == ps.platform_membership_id
            )
        ).scalar_one_or_none()
        if (
            membership is None
            or membership.status != "active"
            # 授权版本变化（停用/改角色）即失效：不复活旧授权
            or membership.authz_version != ps.authz_version
        ):
            return None
        session.execute(
            text(
                "UPDATE platform_sessions SET last_seen_at=:now "
                "WHERE id=UNHEX(REPLACE(:id,'-','')) AND status='active'"
            ),
            {"id": ps.id, "now": current},
        )
        session.commit()
        return _platform_view(session, ps, membership)


def platform_logout(token: str) -> None:
    with db.session() as session:
        result = session.execute(
            text(
                "UPDATE platform_sessions SET status='revoked',updated_at=:now "
                "WHERE token_hash=:h AND status='active'"
            ),
            {"h": sec.token_hash(token), "now": now()},
        )
        session.commit()
        if rowcount(result) != 1:
            raise ServiceError(sec.SESSION_REVOKED, "会话已失效", status_code=401)
```

- [x] **Step 5: 过测**；Run: `uv run pytest -q --no-cov tests/unit/identity/test_platform_service.py && REQUIRE_MYSQL_TESTS=1 uv run pytest -q --no-cov`
Expected: 全过（tenant 既有行为不变——特别是 enrollment 重构后的 AC01.02 既有用例）

- [x] **Step 6: 提交**

```bash
git add Service/app/modules/identity/services/authentication.py Service/app/modules/identity/services/enrollment.py Service/app/modules/identity/services/platform_auth.py Service/tests/unit/identity/test_platform_service.py
git commit -m "feat: 挑战 audience 参数化与平台认证服务（P 必 MFA、独立会话、audience 不可互换）"
```

---

### Task 4: 平台管理员 bootstrap（服务事务 + 运维 CLI）

**Files:**
- Create: `Service/app/modules/identity/services/platform_admin.py`
- Create: `Service/scripts/bootstrap_platform_admin.py`
- Test: `Service/tests/unit/identity/test_platform_service.py`（追加）

- [x] **Step 1: 失败测试**

`tests/unit/identity/test_platform_service.py` 追加：

```python
def test_create_platform_admin_rejects_duplicate_email(mfa_keyring, ...):
    from app.modules.identity.services.platform_admin import create_platform_admin

    first = create_platform_admin("ops@synth.cn", "运维管理员", "Passw0rd!123")
    assert first["enrollment_challenge_id"]
    assert first["platform_member_id"]

    # 邮箱已存在：整体拒绝且零部分写入
    with pytest.raises(ServiceError) as err:
        create_platform_admin("ops@synth.cn", "再来一个", "Passw0rd!456")
    assert err.value.code == "STATE_CONFLICT"
```

- [x] **Step 2: 确认失败**；Run 同上，Expected: FAIL（模块不存在）

- [x] **Step 3: 实现——platform_admin.py**

```python
"""平台管理员一次性初始化（契约 API01：经授权运维执行，无公开 bootstrap API）。
先查重再单事务创建 user+platform_membership+platform_member_role，随后发 platform
enrollment 挑战；重复邮箱整体拒绝、零部分写入。"""

from typing import Any
from uuid import uuid4

from sqlalchemy import select, text

from app import db
from app.modules.identity import security as sec
from app.modules.identity.models import PlatformRole, User
from app.modules.identity.services.authentication import create_challenge
from app.modules.identity.services.common import ServiceError, iso, now

DEFAULT_ROLE_CODE = "platform_admin"


def create_platform_admin(
    email: str,
    display_name: str,
    password: str,
    *,
    role_code: str = DEFAULT_ROLE_CODE,
    settings=None,
) -> dict[str, Any]:
    normalized = email.strip().lower()
    with db.session() as session:
        exists = session.execute(
            select(User.id).where(User.email_normalized == normalized)
        ).scalar_one_or_none()
        if exists is not None:
            raise ServiceError(sec.STATE_CONFLICT, "该邮箱已是用户，禁止重复初始化", status_code=409)
        role = session.execute(
            select(PlatformRole).where(
                PlatformRole.code == role_code, PlatformRole.enabled.is_(True)
            )
        ).scalar_one_or_none()
        if role is None:
            raise ServiceError(sec.STATE_CONFLICT, f"平台角色不存在或未启用: {role_code}", status_code=409)

        current = now()
        user_id = str(uuid4())
        membership_id = str(uuid4())
        session.execute(
            text(
                "INSERT INTO users (id, created_at, updated_at, version, email_normalized,"
                " password_hash, mfa_secret_ref, disabled) VALUES"
                " (UNHEX(REPLACE(:i,'-','')), :t, :t, 1, :e, :p, NULL, 0)"
            ),
            {"i": user_id, "t": current, "e": normalized, "p": sec.hash_password(password)},
        )
        session.execute(
            text(
                "INSERT INTO platform_memberships (id, created_at, updated_at, version,"
                " user_id, display_name, status, authz_version) VALUES"
                " (UNHEX(REPLACE(:m,'-','')), :t, :t, 1, UNHEX(REPLACE(:u,'-','')),"
                " :n, 'active', 1)"
            ),
            {"m": membership_id, "t": current, "u": user_id, "n": display_name},
        )
        session.execute(
            text(
                "INSERT INTO platform_member_roles (id, created_at, updated_at, version,"
                " platform_membership_id, role_id) VALUES"
                " (UNHEX(REPLACE(UUID(),'-','')), :t, :t, 1,"
                " UNHEX(REPLACE(:m,'-','')), UNHEX(REPLACE(:r,'-','')))"
            ),
            {"t": current, "m": membership_id, "r": role.id},
        )
        session.commit()  # 主体原子落库；挑战独立事务，失败可重发不影响主体

        capability, expires_at = create_challenge(
            session,
            user_id=user_id,
            subject_id=membership_id,
            purpose="mfa_enrollment",
            audience="platform",
            tenant_id=None,
        )
        return {
            "email": normalized,
            "platform_member_id": membership_id,
            "enrollment_challenge_id": capability,
            "expires_at": iso(expires_at),
        }
```

（注：`create_challenge` 与 keyring 无关，`settings` 参数保留为签名一致性占位可删；实现时若未用即去掉，勿留未用参数。）

CLI `Service/scripts/bootstrap_platform_admin.py`：

```python
#!/usr/bin/env python3
"""经授权运维一次性初始化平台管理员（无公开 bootstrap API；契约 API01）。

用法：uv run python scripts/bootstrap_platform_admin.py --email ops@example.cn --display-name 运维
密码经隐藏输入读取（getpass），不出现在命令行参数与日志。
输出 enrollment_challenge_id（5 分钟单次有效）：随后匿名调用
POST /api/v1/platform-auth/mfa/enrollments 完成首次 MFA 绑定。
退出码：0 成功；3 邮箱已存在/角色缺失；2 配置/环境错误。
"""

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import Settings  # noqa: E402
from app.modules.identity.services.common import ServiceError  # noqa: E402
from app.modules.identity.services.platform_admin import create_platform_admin  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--email", required=True)
    parser.add_argument("--display-name", required=True)
    parser.add_argument("--role", default="platform_admin")
    args = parser.parse_args()
    password = getpass.getpass("初始密码: ")
    try:
        result = create_platform_admin(
            args.email, args.display_name, password, role_code=args.role
        )
    except ServiceError as exc:
        print(f"初始化失败：{exc.message}", file=sys.stderr)
        return 3
    print(f"平台管理员已创建：{result['email']}（platform_member_id={result['platform_member_id']}）")
    print(
        f"enrollment_challenge_id={result['enrollment_challenge_id']}"
        f"（{result['expires_at']} 前有效，单次使用）"
    )
    print("下一步：匿名 POST /api/v1/platform-auth/mfa/enrollments 完成首次 MFA 绑定。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

（`Settings` 导入若触发配置校验报错按退出码 2 处理：包 try/except 打印 stderr。）

- [x] **Step 4: 过测 + ruff/mypy**；Run: `uv run pytest -q --no-cov tests/unit/identity/test_platform_service.py && uv run ruff check app tests scripts && uv run mypy app`
Expected: 全过

- [x] **Step 5: 提交**

```bash
git add Service/app/modules/identity/services/platform_admin.py Service/scripts/bootstrap_platform_admin.py Service/tests/unit/identity/test_platform_service.py
git commit -m "feat: 平台管理员一次性初始化（事务式服务 + 运维 CLI，重复邮箱整体拒绝）"
```

---

### Task 5: /platform-auth 路由组 + 契约工件再生成

**Files:**
- Modify: `Service/app/modules/identity/schemas.py`
- Create: `Service/app/modules/identity/platform_api.py`
- Modify: `Service/app/modules/identity/service.py`（facade 透传 audience）
- Modify: `Service/app/main.py:53-54`
- Test: `Service/tests/integration/identity/test_platform_auth_api.py`

- [x] **Step 1: 读权威契约**

Run: `python3 -c "import json; d=json.load(open('docs/api/OPENAPI-31.json')); print([p for p in d['paths'] if 'platform-auth' in p])"`，并逐路径核对其 requestBody/response schema——**响应字段以 OPENAPI-31 为准**，下方代码与之一致则照抄，不一致改代码就契约。

- [x] **Step 2: 失败测试——路由矩阵**

新建 `Service/tests/integration/identity/test_platform_auth_api.py`（沿用 `test_auth_api.py` 的 Origin/工厂套路，断言写全）：

```python
"""P 面路由：独立 Cookie、必 MFA、M Cookie 不被接受、CSRF/Origin 守卫、audience 隔离。"""


def test_platform_login_returns_202_challenge(client, make_user):
    make_user(email_normalized="ops@synth.cn")  # 无 MFA → enrollment 挑战
    r = client.post(
        "/api/v1/platform-auth/login",
        json={"email": "OPS@synth.cn", "password": "whatever"},
        headers={"origin": "http://testserver"},
    )
    assert r.status_code == 202
    assert r.json()["data"]["enrollment_challenge_id"]


def test_platform_endpoints_reject_tenant_cookie(client):
    # M Cookie 不能换取 P 会话（DEC11/SM01）：tenant Cookie 名不被读取
    client.cookies.set("wa_session", "any-value")
    r = client.get("/api/v1/platform-auth/me")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "AUTH_REQUIRED"


def test_platform_verify_rejects_tenant_challenge(client, ...):
    # tenant 登录得到的 challenge_id 用于 platform mfa/verify → 409
    ...


def test_platform_logout_requires_csrf_and_origin(client, ...):
    # 缺 Origin 403；缺 X-CSRF-Token 403；齐全正确 → 204 且旧凭据 /me 401
    ...


def test_platform_login_throttles_after_five_failures(client, ...):
    # 节流对 platform 生效：第 6 次 429 + Retry-After
    ...
```

- [x] **Step 3: 确认失败**；Run: `REQUIRE_MYSQL_TESTS=1 uv run pytest -q --no-cov tests/integration/identity/test_platform_auth_api.py`
Expected: FAIL（404 路由不存在）

- [x] **Step 4: 实现——schemas + platform_api.py + 挂载**

`schemas.py` 追加：

```python
class PlatformLoginRequest(StrictRequest):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)
    captcha: CaptchaAnswer | None = Field(
        default=None,
        description="DEC13 candidate only; rejected until that decision is approved",
    )


class PlatformSessionView(BaseModel):
    # 契约 §2 白名单：无 tenant_code/membership_id/secret；_session_id 在 API 层 pop
    platform_member_id: UUID
    display_name: str
    permissions: list[str]
    authz_version: int
    expires_at: str
```

`platform_api.py`（守卫从 `api.py` 顶部导入复用，**不复制实现**；所有 import 放文件顶部）：

```python
"""Platform P-face authentication endpoints (API01); independent cookie and audience."""

from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import APIKeyCookie

from app.contracts.schemas import ErrorBody, SingleEnvelope
from app.core.errors import AUTH_REQUIRED, FORBIDDEN, INVALID_REQUEST
from app.core.request_id import get_request_id
from app.modules.identity import schemas as sch
from app.modules.identity import security as sec
from app.modules.identity import service
from app.modules.identity.api import _check_csrf, _same_origin
from app.modules.identity.services import platform_auth
from app.modules.identity.services.common import ServiceError, iso

router = APIRouter(prefix="/platform-auth", tags=["identity-platform"])
PLATFORM_SESSION_COOKIE = "wa_platform_session"
P_SESSION = APIKeyCookie(name=PLATFORM_SESSION_COOKIE, scheme_name="P", auto_error=False)
AUTH_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: {"model": ErrorBody} for status in (400, 401, 403, 404, 409, 429, 500, 503)
}


def _envelope(data: object) -> dict[str, object]:
    return SingleEnvelope(data=data, trace_id=get_request_id()).model_dump()


def _actor(request: Request) -> tuple[dict[str, object], str]:
    token = request.cookies.get(PLATFORM_SESSION_COOKIE)  # 只认 P Cookie，M Cookie 不读
    if not token:
        raise ServiceError(AUTH_REQUIRED, "未认证", status_code=401)
    view = platform_auth.platform_session_view(token)
    if view is None:
        raise ServiceError(AUTH_REQUIRED, "会话无效或已过期", status_code=401)
    session_id = str(view.pop("_session_id"))
    return view, session_id


def _set_cookie(response: Response, request: Request, token: str) -> None:
    production = request.app.state.settings.app_env == "production"
    response.set_cookie(
        PLATFORM_SESSION_COOKIE,
        token,
        httponly=True,
        secure=production,
        samesite="lax",
        path="/",
        max_age=86400,
    )


@router.post(
    "/login",
    responses={
        202: {"model": SingleEnvelope[sch.ChallengeView]},
        **cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    },
)
def login(body: sch.PlatformLoginRequest, request: Request, response: Response):
    if not _same_origin(request):
        raise ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    if body.captcha is not None:
        raise ServiceError(INVALID_REQUEST, "图形验证码暂未启用", status_code=400)
    outcome = platform_auth.platform_login(body.email, body.password)
    if outcome.expires_at is None:
        raise RuntimeError("challenge login result is missing expires_at")
    challenge = outcome.challenge_id or ""
    data = {
        "challenge_kind": outcome.kind,
        "challenge_id": challenge if outcome.kind == "mfa" else None,
        "enrollment_challenge_id": challenge if outcome.kind == "enrollment" else None,
        "expires_at": iso(outcome.expires_at),
    }
    response.status_code = 202
    response.headers["Cache-Control"] = "no-store"
    return _envelope(data)


@router.post(
    "/mfa/verify",
    responses={
        200: {"model": SingleEnvelope[sch.PlatformSessionView]},
        **cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    },
)
def mfa_verify(body: sch.MfaVerifyRequest, request: Request, response: Response):
    if not _same_origin(request):
        raise ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    result = platform_auth.verify_platform_mfa(
        str(body.challenge_id), body.code, settings=request.app.state.settings
    )
    _set_cookie(response, request, str(result["token"]))
    view = dict(cast(dict[str, object], result["view"]))
    view.pop("_session_id", None)
    response.headers["Cache-Control"] = "no-store"
    return _envelope(view)


@router.get(
    "/me",
    response_model=SingleEnvelope[sch.PlatformSessionView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(P_SESSION)],
)
def me(request: Request, response: Response):
    view, _ = _actor(request)
    response.headers["Cache-Control"] = "no-store"
    return _envelope(view)


@router.get(
    "/csrf",
    response_model=SingleEnvelope[sch.CsrfView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(P_SESSION)],
)
def csrf(request: Request, response: Response):
    _, session_id = _actor(request)
    response.headers["Cache-Control"] = "no-store"
    return _envelope(
        {"token": sec.csrf_token(session_id, request.app.state.settings.signing_secret)}
    )


@router.post(
    "/logout",
    status_code=204,
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(P_SESSION)],
)
def logout(request: Request, response: Response):
    _, session_id = _actor(request)
    _check_csrf(request, session_id)  # Origin+CSRF 守卫与 tenant 完全同源
    platform_auth.platform_logout(request.cookies.get(PLATFORM_SESSION_COOKIE) or "")
    response.delete_cookie(
        PLATFORM_SESSION_COOKIE, path="/", httponly=True, samesite="lax"
    )


@router.post(
    "/mfa/enrollments",
    status_code=201,
    response_model=SingleEnvelope[sch.EnrollmentView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    openapi_extra={"security": []},
)
def start_enrollment(body: sch.EnrollmentStartRequest, request: Request, response: Response):
    if not _same_origin(request):
        raise ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    if body.challenge_id:
        raise ServiceError(
            sec.STATE_CONFLICT, "已绑定 MFA 的变更需要独立的再验证流程", status_code=409
        )
    result = service.start_mfa_enrollment(
        str(body.enrollment_challenge_id),
        settings=request.app.state.settings,
        audience="platform",
    )
    response.headers["Cache-Control"] = "no-store"
    return _envelope(result)


@router.post(
    "/mfa/enrollments/{enrollment_id}/confirm",
    status_code=204,
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    openapi_extra={"security": []},
)
def confirm_enrollment(
    enrollment_id: UUID,
    body: sch.EnrollmentConfirmRequest,
    request: Request,
    response: Response,
):
    if not _same_origin(request):
        raise ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    service.confirm_mfa_enrollment(
        str(enrollment_id),
        body.code,
        settings=request.app.state.settings,
        audience="platform",
    )
    response.headers["Cache-Control"] = "no-store"
```

`service.py` facade 的 `start_mfa_enrollment/confirm_mfa_enrollment` 签名加 `audience: str = "tenant"` 透传（两行改动）。`main.py`：

```python
from app.modules.identity.platform_api import router as platform_router
...
    app.include_router(identity_router, prefix="/api/v1")
    app.include_router(platform_router, prefix="/api/v1")
```

- [x] **Step 5: 过测**；Run: `REQUIRE_MYSQL_TESTS=1 uv run pytest -q --no-cov tests/integration/identity/test_platform_auth_api.py`
Expected: PASS

- [x] **Step 6: 契约工件再生成 + 零漂移**；Run（仓库根）:
```bash
cd Service && uv run python scripts/export_openapi.py
cd .. && pnpm --filter @wa/api-client run generate
git diff --exit-code packages/api-client/src/generated Service/contracts/openapi.lock.json || git add Service/contracts/openapi.lock.json packages/api-client/src/generated
```
Expected: lock 新增 platform-auth 路径、TS 同步生成、工作区无未预期漂移

- [x] **Step 7: 提交**

```bash
git add Service/app/modules/identity/schemas.py Service/app/modules/identity/platform_api.py Service/app/modules/identity/service.py Service/app/main.py Service/contracts/openapi.lock.json packages/api-client/src/generated Service/tests/integration/identity/test_platform_auth_api.py
git commit -m "feat: /platform-auth 路由组（独立 Cookie、必 MFA、audience 隔离）+ 契约工件再生成"
```

---

### Task 6: AC01.01（P 子范围）/AC01.02（平台挑战隔离）验收矩阵 + 文档同步

**Files:**
- Test: `Service/tests/integration/identity/test_platform_acceptance.py`
- Modify: `docs/quality/ACCEPTANCE.md`、`docs/delivery/TASKS.md`、`docs/WORK-LOG.md`、本计划勾选

- [x] **Step 1: 验收矩阵测试（无租户环境下的 P 全闭环）**

```python
"""AC01.01 P 子范围 + AC01.02 平台挑战隔离：空租户库下 P 闭环、M/P 凭据互斥、
audience 不可互换、节流生效。"""
import time

import pyotp
from sqlalchemy import text


def _totp_now(secret: str) -> str:
    return pyotp.TOTP(secret).now()


def test_ac0101_platform_full_flow_without_any_tenant(client, mfa_keyring, make_user, clean_tables, db_engine):
    # 前置：业务表全空（无任何租户）——P 不依赖租户存在
    with db_engine.begin() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM tenants")).scalar_one() == 0

    from app.modules.identity.services.platform_admin import create_platform_admin
    from app.modules.identity.services.enrollment import confirm_enrollment, start_enrollment

    admin = create_platform_admin("ops@synth.cn", "运维", "Passw0rd!123")
    started = start_enrollment(admin["enrollment_challenge_id"], audience="platform")
    secret = started["otpauth_uri"].split("secret=")[1].split("&")[0]
    confirm_enrollment(admin["enrollment_challenge_id"], _totp_now(secret), audience="platform")

    # 登录 → 必 MFA → verify → me → csrf → logout → 旧凭据失效
    r = client.post(
        "/api/v1/platform-auth/login",
        json={"email": "ops@synth.cn", "password": "Passw0rd!123"},
        headers={"origin": "http://testserver"},
    )
    assert r.status_code == 202
    challenge_id = r.json()["data"]["challenge_id"]
    time.sleep(1)  # 与 confirm 的码错开 30s 窗，避免同窗同码被判重放
    v = client.post(
        "/api/v1/platform-auth/mfa/verify",
        json={"challenge_id": challenge_id, "code": _totp_now(secret)},
        headers={"origin": "http://testserver"},
    )
    assert v.status_code == 200
    data = v.json()["data"]
    assert data["platform_member_id"]
    assert "platform.tenant.read" in data["permissions"]  # platform_admin 种子角色 5 权限

    assert client.get("/api/v1/platform-auth/me").status_code == 200
    csrf = client.get("/api/v1/platform-auth/csrf").json()["data"]["token"]
    out = client.post(
        "/api/v1/platform-auth/logout",
        headers={"origin": "http://testserver", "X-CSRF-Token": csrf},
    )
    assert out.status_code == 204
    assert client.get("/api/v1/platform-auth/me").status_code == 401


def test_ac0102_audiences_never_interchange(client, mfa_keyring, make_tenant, make_user, ...):
    # tenant challenge → platform mfa/verify 409；platform challenge → tenant mfa/verify 409
    ...
```

（TOTP 相邻同窗同码会被 pyotp 判失败：测试里两次取码间 sleep 或复用同一 code 时确保跨窗；实现者按实际抖动处理并注释。）

- [x] **Step 2: 确认失败→补实现缺口→过测**（矩阵逐步转绿；缺口回上游任务文件修复，不留 TODO）

- [x] **Step 3: 全量门禁**；Run:
```bash
cd Service && REQUIRE_MYSQL_TESTS=1 uv run pytest -q --cov-report=json:coverage.json && uv run python scripts/check_coverage.py coverage.json && uv run ruff check app tests scripts && uv run mypy app && uv run alembic check
```
Expected: 全过；记录通过数与 line/branch 覆盖率

- [x] **Step 4: 推送并核实 CI**；Run: `git push origin main && make ci-status --wait`
Expected: GitHub Actions success（真实 MySQL 迁移/集成步全绿）；记录 run URL

- [x] **Step 5: 文档同步**：ACCEPTANCE 表加 AC01.01 P 子范围行（证据=run URL+通过数+覆盖率）、AC01.02 注记平台部分；TASKS T02 改 “P2 done（日期）”；WORK-LOG 追加交接记录（变更文件、验证命令与结果、未决 DEC13/DEC05、下一步=P3 组织/角色/成员）；本计划勾选同步。

- [x] **Step 6: 提交**

```bash
git add docs/quality/ACCEPTANCE.md docs/delivery/TASKS.md docs/WORK-LOG.md docs/superpowers/plans/2026-09-22-t02-p2-platform-identity.md Service/tests/integration/identity/test_platform_acceptance.py
git commit -m "docs: T02-P2 验收记录与状态同步"
```

---

## 自审记录

1. **Spec 覆盖**：契约 platform-auth 全组（login/mfa-verify/me/csrf/logout/enrollments×2）→ Task 3/5；P 必 MFA → `platform_login` 恒返挑战；无公开 bootstrap → Task 4 CLI；audience 隔离 → Task 3/5/6；429+Retry-After → Task 2；PlatformSessionView 白名单 → Task 5。终审 MEDIUM-1 → Task 2；LOW-1/3/5 → Task 1；LOW-2/4 → 已落 ARCHITECTURE §6（不在本计划）；LOW-6 → DEC05（不在本计划）。
2. **已知取舍**：会话时长 24h 与 tenant 一致（DEC11 冻结前候选）；节流阈值 5 次/15 分钟为产品参数，收敛于 `throttle.py` 顶部常量；CLI 不做幂等重入（重复邮箱直接拒绝）；`otpauth_uri` 只经 enrollments 端点一次展示，bootstrap CLI 不经手密文（契约一次展示原则）。
3. **类型一致性**：`throttle.check/record_failure/reset(session, scope, raw)`；`create_challenge(..., audience="tenant", tenant_id=None)`；`_pending_challenge(session, capability, *, audience, purpose)`；`start/confirm_enrollment(..., audience="tenant")`；`platform_login/verify_platform_mfa/platform_session_view/platform_logout`；`create_platform_admin(email, display_name, password, *, role_code, settings)`；`PLATFORM_SESSION_COOKIE="wa_platform_session"`。
4. **执行注**：Task 5 Step 1 必须先读 OPENAPI-31 的 platform-auth schema 再落响应字段——本文代码块按 tenant 同构 ChallengeView/一次展示 EnrollmentView 假设编写，若契约 schema 字段有出入，以 OPENAPI-31 修代码并保留该步的核对记录。

---

## 执行记录（2026-09-23）

2026-09-23 执行同步：上方 TDD 复选框按**终态**全部勾选（49 项）——勾选代表该步产物存在且经当前全量套件验证（本地 `REQUIRE_MYSQL_TESTS=1` 全量 **166 passed**、coverage gate line=95.95%/branch=86.59%，ruff/mypy 干净，`alembic check` 对单 head `9a5b6d3019aa` 零漂移；GitHub CI [run 35835149584](https://github.com/BiaogeAI002/whatapp/actions/runs/35835149584) conclusion=success：backend 166 passed + 同口径 coverage gate + migration roundtrip + smoke，frontend lint/typecheck/test/build 全绿），不代表逐步 RED→GREEN 过程逐条留痕：T1-T6 由并行实现者按计划实施，每任务经 spec/quality 两级评审并落整改批。提交链：c66e3b9（T1 终审加固批）→ 8a842af（T1 评审建议）→ a251fb3（T2 节流）→ bfc905c（T3 audience/平台认证）→ 0a2e0d7（T3 评审整改）→ d40ee52（T4 bootstrap）→ e6ccc6c（T4 评审整改）→ 562d67c（T5 路由+契约工件）→ 65795d3（T5 评审整改）→ 60892ca（T5 契约对齐）→ d12a861（T6 验收矩阵）→ 本提交（文档同步）。两级评审结论摘要：各任务评审发现均以整改批落库——Task 1 评审建议补用例与注释精确化；Task 3 补 session_view 停用校验、服务面覆盖、签发抽取与公开守卫名；**Task 4 曾出 HIGH：空口令可初始化未绑 MFA 的平台管理员，已修**（e6ccc6c：入口拒空口令+零写入测试、唯一键并发兜底、挑战失败保留主体并由 CLI 给恢复指引）；Task 5 修 MEDIUM-1 平台 login 幽灵 200 与契约三项（enrollments 匿名化、`{enrollment_id}` 命名、Err429 Retry-After 头）。

与计划代码块的适配清单（实现按契约/评审调整，均已落库并经全量套件验证，非未决偏差）：

- **公开守卫名**：计划稿 `_check_csrf/_same_origin` → 实现 `check_csrf/same_origin`（api.py 公开导出，platform_api 跨模块复用同一实现，不复制）；
- **共享守卫与 label 文案参数**：计划稿 `_pending_challenge` → 实现 `pending_challenge`，加 `label` 参数（登录验证对外文案“挑战…”，绑定“绑定挑战…”不变，拒绝语义/状态码两条路径完全一致）；
- **enrollment 主体校验**：计划稿 `_enrollment_subject_active` → 实现 `_enrollment_active_user`（返回 user 供调用方拼 otpauth_uri/写 mfa_secret_ref；身份不可用仍 409，对外行为不变）；
- **integration 测试路径**：计划稿将部分依赖真实 MySQL 的用例写在 `tests/unit/...` → 实现按实际依赖落 `tests/integration/identity/...`（如 test_throttle_timing、test_platform_auth_api、test_platform_acceptance）；
- **`{enrollment_id}` 命名**：confirm 路径参数与 `EnrollmentView.enrollment_id` 同名，语义是单次 capability 而非 DB 行 ID（tenant/platform 两处及 lock 的 parameters[].name 已对齐）；
- **enrollments 匿名语义**：`openapi_extra={"security": []}`——首次绑定者尚无 P 会话，原“身份：P + CSRF”在运行时是死锁，按匿名 + Origin challenge-bound 落地（与 tenant enrollment 同口径，60892ca 契约对齐）；
- **其他落地差异**：platform login 显式 `status_code=202` 抹掉 lock/TS 幽灵 200（65795d3）；节流 scope 取 `tenant`/`platform`（计划稿同）；AC01.01/AC01.02 验收矩阵经 HTTP 路由而非计划稿示意的服务层直调（audience 由路由给出，验收面更完整）；AC01.01 的 confirm→verify 同 secret 取码错开 30s 窗并注释（valid_window=0 边界与相邻同窗同码处理）。
