# API04 Dashboard & Catalog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Land the approved minimal API04 slice — `GET /api/v1/products` returning an honest closed catalog and `GET /api/v1/dashboard` returning an explicit `partial` aggregate — and wire both admin pages to the real endpoints.

**Architecture:** Code-first contract: FastAPI DTOs in a new `Service/app/modules/workspace/` module define the shapes, the lock artifact and generated TS types are regenerated from the runtime app, and the two Vue pages consume the endpoints through `@wa/api-client`. The dashboard returns `status=partial` with a closed `errors` list until T10 provides real metrics data sources; the catalog is a static server-side table whose entries only move to `supported` together with their owning API group's acceptance.

**Tech Stack:** FastAPI + Pydantic v2 + SQLAlchemy/Alembic (MySQL 8.4), pytest integration suite on a real MySQL `_test` schema, pnpm workspace (`@wa/api-client` with openapi-typescript generated types, Vue 3 admin with Element Plus and Vitest).

## Global Constraints

- T03+ product scope stays gated: this plan only implements the user-approved API04 contract slice; no WhatsApp/provider integration, no message sending, no real payments (DEC04 pending).
- KPI 数据源未接入前禁止零填补或固定假数字：`/dashboard` 必须显式返回 `partial` 与 `errors`（AC04.03）。
- 能力目录未经验证不得标记 `supported`，前端不得把 `unverified` 卡片渲染成可用操作（AC04.02，DEC12）。
- 两个端点均为 M 会话 + `tenant.read` 权限门（`menu.dashboard` 种子绑定同一权限码）；未认证 401、无权限 403（AC04.01）。
- 契约工件纪律：运行时代码是唯一来源，`scripts/export_openapi.py` 生成 `Service/contracts/openapi.lock.json`，禁止手改锁工件；契约改动后必须重跑导出与 `pnpm --filter @wa/api-client run generate`，并保证 `tests/integration/contracts/test_openapi_lock.py` 通过。
- 测试需要真实 MySQL：`DATABASE_URL` 指向以 `_test` 结尾的专用 schema（本地可用 `mysql+pymysql://root:root@127.0.0.1:3306/wa_local_acceptance_test`，容器 `infra-mysql-1` 已在 3306 运行）。
- 变更代码行/分支覆盖率门槛 80%（`Service/pyproject.toml` 全量门禁沿用）。
- 只提交本计划明确列出的文件；不合并 `main`，不 force-push。

---

### Task 1: Backend workspace module — DTOs, catalog table, routes, tests, contract artifacts

**Files:**
- Create: `Service/app/modules/workspace/__init__.py`
- Create: `Service/app/modules/workspace/schemas.py`
- Create: `Service/app/modules/workspace/catalog.py`
- Create: `Service/app/modules/workspace/api.py`
- Modify: `Service/app/main.py`
- Create: `Service/tests/integration/workspace/conftest.py`
- Create: `Service/tests/integration/workspace/test_workspace_api.py`
- Modify: `docs/api/API-CONTRACT.md` (§API04 段落补充 envelope 与 partial 语义)
- Modify: `docs/api/OPENAPI-31.json` (新增两条路径与 6 个 schema)
- Regenerate (not hand-edit): `Service/contracts/openapi.lock.json`, `packages/api-client/src/generated/schema.d.ts`

**Interfaces:**
- Consumes: `app.modules.identity.api.SESSION_COOKIE`、`AUTH_ERROR_RESPONSES`，`app.modules.identity.service.session_view(token)`，`app.core.request_id.get_request_id()`，`app.contracts.schemas.SingleEnvelope`。
- Produces: `workspace_router`（挂载前缀 `/api/v1`，路径 `GET /dashboard`、`GET /products`）；DTO `DashboardView`、`DashboardSourceError`、`DashboardMetrics`、`DashboardConversationRef`、`DashboardRanking`、`ProductCatalogItem`；常量 `PRODUCT_CATALOG`。Task 2 的 TS 类型与 Task 3/4 的前端调用都依赖这些名称。

- [ ] **Step 1: Write the failing integration test fixture and tests**

Create `Service/tests/integration/workspace/conftest.py`:

```python
"""workspace 集成测试夹具：复用全局 client 工厂，成员/角色落库助手与 identity 域同构。"""

import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pyotp
import pytest
from sqlalchemy import text

_IDENTITY_DIR = Path(__file__).resolve().parents[1] / "identity"
if str(_IDENTITY_DIR) not in sys.path:
    sys.path.insert(0, str(_IDENTITY_DIR))

from totp_helpers import _totp_now  # noqa: E402

from app.modules.identity import security as sec

_ORIGIN = {"Origin": "http://testserver"}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_member_row(db_engine, tenant_id: str, user_id: str, *, login_name: str, now: datetime) -> str:
    member_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO memberships (tenant_id,id,created_at,updated_at,version,user_id,"
                " login_name,display_name,status,authz_version)"
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:member,'-','')),:now,"
                ":now,1,UNHEX(REPLACE(:user,'-','')),:login_name,:display,'active',1)"
            ),
            {
                "tenant": tenant_id,
                "member": member_id,
                "user": user_id,
                "login_name": login_name,
                "display": login_name,
                "now": now,
            },
        )
    return member_id


def _seed_role(db_engine, tenant_id: str, *, name: str, codes: tuple[str, ...], bind_member_id: str) -> None:
    now = _now()
    role_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:r,'-','')),:now,:now,1,:name,1)"
            ),
            {"t": tenant_id, "r": role_id, "now": now, "name": name},
        )
        for code in codes:
            connection.execute(
                text(
                    "INSERT INTO role_permissions"
                    " (tenant_id,id,created_at,updated_at,version,role_id,permission_code)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    " UNHEX(REPLACE(:r,'-','')),:code)"
                ),
                {
                    "t": tenant_id,
                    "id": str(uuid.uuid4()),
                    "now": now,
                    "r": role_id,
                    "code": code,
                },
            )
        connection.execute(
            text(
                "INSERT INTO member_roles"
                " (tenant_id,id,created_at,updated_at,version,membership_id,role_id)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                " UNHEX(REPLACE(:m,'-','')),UNHEX(REPLACE(:r,'-','')))"
            ),
            {"t": tenant_id, "id": str(uuid.uuid4()), "now": now, "m": bind_member_id, "r": role_id},
        )


@pytest.fixture()
def seed_operator(client, db_engine, make_tenant, make_user, mfa_keyring):
    """租户 + active 成员 + 登录：codes=() 得零权限成员，含管理码自动走 MFA 直登。"""

    def _seed(*, login_name: str = "wsadmin", codes: tuple[str, ...] = ("tenant.read",)):
        needs_mfa = bool(set(codes) & sec.ADMIN_PERMISSIONS)
        tenant = make_tenant()
        user_id = str(uuid.uuid4())
        mfa_secret = pyotp.random_base32() if needs_mfa else None
        mfa_ref = (
            mfa_keyring.encrypt(mfa_secret, context=f"user-mfa:{user_id}")
            if mfa_secret
            else None
        )
        user = make_user(
            id=user_id,
            password_hash=sec.hash_password("correct-password-123"),
            mfa_secret_ref=mfa_ref,
        )
        member_id = _seed_member_row(
            db_engine, tenant["id"], user_id, login_name=login_name, now=user["created_at"]
        )
        if codes:
            _seed_role(db_engine, tenant["id"], name=f"role-{login_name}", codes=codes, bind_member_id=member_id)
        if mfa_secret:
            challenge = client.post(
                "/api/v1/auth/login",
                json={
                    "tenant_code": tenant["code"],
                    "username": login_name,
                    "password": "correct-password-123",
                },
                headers=_ORIGIN,
            )
            assert challenge.status_code == 202, challenge.text
            verified = client.post(
                "/api/v1/auth/mfa/verify",
                json={
                    "challenge_id": challenge.json()["data"]["challenge_id"],
                    "code": _totp_now(mfa_secret),
                },
                headers=_ORIGIN,
            )
            assert verified.status_code == 200, verified.text
        else:
            login = client.post(
                "/api/v1/auth/login",
                json={
                    "tenant_code": tenant["code"],
                    "username": login_name,
                    "password": "correct-password-123",
                },
                headers=_ORIGIN,
            )
            assert login.status_code == 200, login.text
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
        return tenant, csrf

    return _seed
```

Create `Service/tests/integration/workspace/test_workspace_api.py`:

```python
"""API04 路由集成：M 会话门、tenant.read 门、partial 显式降级与目录白名单。"""

_ORIGIN = {"Origin": "http://testserver"}


def test_dashboard_and_products_require_m_session(client):
    for path in ("/api/v1/dashboard", "/api/v1/products"):
        response = client.get(path, headers=_ORIGIN)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "AUTH_REQUIRED"


def test_dashboard_and_products_require_tenant_read(client, seed_operator):
    seed_operator(codes=())
    for path in ("/api/v1/dashboard", "/api/v1/products"):
        response = client.get(path, headers=_ORIGIN)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "FORBIDDEN"


def test_dashboard_returns_explicit_partial_without_data_sources(client, seed_operator):
    seed_operator(codes=("tenant.read",))
    response = client.get("/api/v1/dashboard", headers=_ORIGIN)
    assert response.status_code == 200
    body = response.json()
    assert set(body.keys()) == {"data", "trace_id"}
    data = body["data"]
    assert set(data.keys()) == {"status", "metrics", "recent_conversations", "rankings", "errors"}
    # T10 数据模型落地前固定 partial：不伪造 KPI，也不用零填补（AC04.03）
    assert data["status"] == "partial"
    assert data["metrics"] is None
    assert data["recent_conversations"] == []
    assert data["rankings"] == []
    assert data["errors"] == [
        {"source": "metrics", "code": "SOURCE_NOT_READY"},
        {"source": "recent_conversations", "code": "SOURCE_NOT_READY"},
        {"source": "rankings", "code": "SOURCE_NOT_READY"},
    ]


def test_products_return_closed_catalog_whitelist(client, seed_operator):
    seed_operator(codes=("tenant.read",))
    response = client.get("/api/v1/products", headers=_ORIGIN)
    assert response.status_code == 200
    body = response.json()
    assert set(body.keys()) == {"data", "trace_id"}
    items = body["data"]
    assert {item["code"] for item in items} == {
        "whatsapp_business_messaging",
        "contact_management",
        "analytics",
        "api_access",
    }
    for item in items:
        assert set(item.keys()) == {"code", "name", "availability", "reason_code"}
        # DEC12：能力未核实前一律 unverified，不假装支持（AC04.02）
        assert item["availability"] == "unverified"
        assert item["reason_code"] == "CAPABILITY_UNVERIFIED"
```

- [ ] **Step 2: Run the tests to verify they fail for the right reason**

Run:

```bash
cd /home/biaogeai002/desktop/worker-space/whatsapp/Service
export DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_local_acceptance_test'
.venv/bin/pytest tests/integration/workspace/test_workspace_api.py -v
```

Expected: collection error / FAIL — `ModuleNotFoundError: No module named 'app.modules.workspace'`（模块尚不存在）。

- [ ] **Step 3: Write the DTOs and catalog table**

Create `Service/app/modules/workspace/__init__.py` (empty file).

Create `Service/app/modules/workspace/schemas.py`:

```python
"""API04 契约 DTO：工作台聚合与产品目录白名单（OPENAPI-31 DashboardView / ProductCatalogItem）。

T10 指标数据源落地前 dashboard 固定 status=partial 并带三类 SOURCE_NOT_READY；
不伪造 KPI、不用零填补（AC04.03）。目录可用性只反映后端实际接入状态，
未验证能力不得返回 supported（AC04.02，DEC04/DEC12）。
"""

from typing import Literal

from pydantic import BaseModel, Field


class DashboardSourceError(BaseModel):
    """单一数据源未就绪/失败记录；source 与 code 均为封闭枚举，新增数据源需同步契约。"""

    source: Literal["metrics", "recent_conversations", "rankings"]
    code: Literal["SOURCE_NOT_READY", "SOURCE_FAILED"]


class DashboardMetrics(BaseModel):
    """T10 前的空载荷：指标字段结构随 KPI 定义一并冻结，当前禁止预填占位数值。"""


class DashboardConversationRef(BaseModel):
    """最近会话最小引用；T10 接入时按 API06 Conversation 视图扩展白名单字段。"""

    conversation_id: str
    last_message_at: str | None = None


class DashboardRanking(BaseModel):
    dimension: str
    label: str
    value: int


class DashboardView(BaseModel):
    status: Literal["ok", "partial"]
    metrics: DashboardMetrics | None
    recent_conversations: list[DashboardConversationRef]
    rankings: list[DashboardRanking]
    errors: list[DashboardSourceError]


class ProductCatalogItem(BaseModel):
    code: str = Field(max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    name: str = Field(max_length=80)
    availability: Literal["supported", "unsupported", "unverified"]
    reason_code: (
        Literal["CAPABILITY_UNVERIFIED", "CHANNEL_UNSUPPORTED", "NOT_CONNECTED"] | None
    ) = None
```

Create `Service/app/modules/workspace/catalog.py`:

```python
"""产品目录静态能力表：availability 只按后端实际接入状态判定。

DEC12：其他平台/能力先 unverified，不假装支持；DEC04 官方渠道核实前同样 unverified。
条目转正（supported）必须与对应 API 组的已验收实现同批提交，禁止提前标记。
"""

from app.modules.workspace.schemas import ProductCatalogItem

PRODUCT_CATALOG: tuple[ProductCatalogItem, ...] = (
    ProductCatalogItem(
        code="whatsapp_business_messaging",
        name="WhatsApp 企业消息",
        availability="unverified",
        reason_code="CAPABILITY_UNVERIFIED",
    ),
    ProductCatalogItem(
        code="contact_management",
        name="联系人管理",
        availability="unverified",
        reason_code="CAPABILITY_UNVERIFIED",
    ),
    ProductCatalogItem(
        code="analytics",
        name="数据分析",
        availability="unverified",
        reason_code="CAPABILITY_UNVERIFIED",
    ),
    ProductCatalogItem(
        code="api_access",
        name="API 开放能力",
        availability="unverified",
        reason_code="CAPABILITY_UNVERIFIED",
    ),
)
```

- [ ] **Step 4: Write the routes and mount the router**

Create `Service/app/modules/workspace/api.py`:

```python
"""工作台与产品目录（F04 API04）：M 会话 + tenant.read 权限门。

dashboard 在 T10 数据模型就绪前显式返回 partial 与 SOURCE_NOT_READY 明细，
零分母/空数据不补零（AC04.01/AC04.03）。products 为固定容量目录，不分页。
"""

from typing import Any, cast

from fastapi import APIRouter, Request

from app.contracts.schemas import SingleEnvelope
from app.core.errors import AUTH_REQUIRED, FORBIDDEN
from app.core.request_id import get_request_id
from app.modules.identity import service as identity_service
from app.modules.identity.api import AUTH_ERROR_RESPONSES, SESSION_COOKIE
from app.modules.identity.services.common import ServiceError
from app.modules.workspace.catalog import PRODUCT_CATALOG
from app.modules.workspace.schemas import DashboardSourceError, DashboardView, ProductCatalogItem

router = APIRouter(tags=["workspace"])


def _actor(request: Request) -> dict[str, object]:
    # 与 identity/api._actor 同口径：M Cookie → 会话视图；restricted 裁剪在视图侧已完成
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise ServiceError(AUTH_REQUIRED, "未认证", status_code=401)
    view = identity_service.session_view(token)
    if view is None:
        raise ServiceError(AUTH_REQUIRED, "会话无效或已过期", status_code=401)
    return view


def _require_tenant_read(view: dict[str, object]) -> None:
    # menu.dashboard 种子绑定 tenant.read；workspace 两个端点同门，权限不足固定 403
    if "tenant.read" not in set(cast(list[str], view.get("permissions", []))):
        raise ServiceError(FORBIDDEN, "权限不足", status_code=403)


@router.get(
    "/dashboard",
    response_model=SingleEnvelope[DashboardView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
)
def get_dashboard(request: Request) -> SingleEnvelope[DashboardView]:
    _require_tenant_read(_actor(request))
    # T10 前 metrics/recent_conversations/rankings 无数据源：显式 partial，不返回占位 KPI
    data = DashboardView(
        status="partial",
        metrics=None,
        recent_conversations=[],
        rankings=[],
        errors=[
            DashboardSourceError(source="metrics", code="SOURCE_NOT_READY"),
            DashboardSourceError(source="recent_conversations", code="SOURCE_NOT_READY"),
            DashboardSourceError(source="rankings", code="SOURCE_NOT_READY"),
        ],
    )
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.get(
    "/products",
    response_model=SingleEnvelope[list[ProductCatalogItem]],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
)
def list_products(request: Request) -> SingleEnvelope[list[ProductCatalogItem]]:
    _require_tenant_read(_actor(request))
    return SingleEnvelope(data=list(PRODUCT_CATALOG), trace_id=get_request_id())
```

Modify `Service/app/main.py` — add the import next to the other module imports:

```python
from app.modules.workspace.api import router as workspace_router
```

and add the include before `return app`:

```python
    # M 面工作台/目录（API04）：与 /auth 同一 M Cookie 守卫，独立路径组
    app.include_router(workspace_router, prefix="/api/v1")
```

- [ ] **Step 5: Run the workspace tests to verify they pass**

```bash
cd /home/biaogeai002/desktop/worker-space/whatsapp/Service
export DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_local_acceptance_test'
.venv/bin/pytest tests/integration/workspace/test_workspace_api.py -v
```

Expected: 4 passed.

- [ ] **Step 6: Update the hand-maintained contract docs**

`docs/api/API-CONTRACT.md` §API04 段落改为（替换原第 158 行段落）：

```markdown
GET `/dashboard` M（tenant.read），v1 不声明 from/to/timezone（随 T10 指标数据源一并冻结）-> 200 SingleEnvelope{data:DashboardView}。DashboardView={status:"ok"|"partial",metrics:DashboardMetrics|null,recent_conversations[],rankings[],errors[{source:"metrics"|"recent_conversations"|"rankings",code:"SOURCE_NOT_READY"|"SOURCE_FAILED"}]}；数据源未接入固定 status=partial 且禁止零填补。GET `/products` M（tenant.read）-> 200 SingleEnvelope{data:ProductCatalogItem[]}（固定容量目录不分页），item={code,name,availability:supported/unsupported/unverified,reason_code?}；无后台供应商连接的目录不显示"已启用"，未验证能力一律 unverified。失败数据源返回显式 partial/errors，不用零填补。
```

`docs/api/OPENAPI-31.json`：在 `paths` 增加 `/dashboard` 与 `/products`（security `M`，200 响应体 `{data:{$ref DashboardView}}` / `{data:{type:array,items:{$ref ProductCatalogItem}}}` + `trace_id`，错误响应引用既有 `Err401/Err403/Err500/Err503` 族），在 `components/schemas` 增加 `DashboardView`、`DashboardSourceError`、`DashboardMetrics`、`DashboardConversationRef`、`DashboardRanking`、`ProductCatalogItem` 六个 schema（字段与 Task 1 Step 3 的 Pydantic DTO 一一对应，枚举用 `enum`，`additionalProperties:false`）。

- [ ] **Step 7: Regenerate the lock artifact and TS types, verify idempotency**

```bash
cd /home/biaogeai002/desktop/worker-space/whatsapp/Service
.venv/bin/python scripts/export_openapi.py
.venv/bin/python scripts/export_openapi.py
cd /home/biaogeai002/desktop/worker-space/whatsapp
pnpm --filter @wa/api-client run generate
git diff --exit-code Service/contracts/openapi.lock.json packages/api-client/src/generated
cd Service && .venv/bin/pytest tests/integration/contracts/test_openapi_lock.py -v
```

Expected: `git diff --exit-code` 退出码 0（二次导出幂等）；lock 测试 2 passed。

- [ ] **Step 8: Commit**

```bash
git add Service/app/modules/workspace/__init__.py Service/app/modules/workspace/schemas.py Service/app/modules/workspace/catalog.py Service/app/modules/workspace/api.py Service/app/main.py Service/tests/integration/workspace/conftest.py Service/tests/integration/workspace/test_workspace_api.py docs/api/API-CONTRACT.md docs/api/OPENAPI-31.json Service/contracts/openapi.lock.json packages/api-client/src/generated/schema.d.ts
git commit -m "feat(api04): add workspace dashboard partial aggregate and product catalog API"
```

### Task 2: api-client types and methods

**Files:**
- Modify: `packages/api-client/src/client.ts`（类型别名 + `getDashboard`/`listProducts`）
- Modify: `packages/api-client/src/index.ts`（导出新类型）
- Test: `packages/api-client/tests/client.test.ts`

**Interfaces:**
- Consumes: Task 1 生成的 `components['schemas']` 类型（`DashboardView`、`ProductCatalogItem` 等）。
- Produces: `ApiClient.getDashboard(): Promise<Envelope<DashboardView>>`、`ApiClient.listProducts(): Promise<Envelope<ProductCatalogItem[]>>`；导出类型 `DashboardView`、`DashboardSourceError`、`DashboardConversationRef`、`DashboardRanking`、`ProductCatalogItem`。Task 3/4 前端直接调用这两个方法。

- [ ] **Step 1: Write the failing client tests**

在 `packages/api-client/tests/client.test.ts` 追加（与既有 mock fetch 风格一致）：

```ts
describe('API04 transport', () => {
  it('reads the dashboard partial envelope without mutation headers', async () => {
    const fetchImpl = vi.fn(async () =>
      new Response(
        JSON.stringify({
          data: {
            status: 'partial',
            metrics: null,
            recent_conversations: [],
            rankings: [],
            errors: [{ source: 'metrics', code: 'SOURCE_NOT_READY' }],
          },
          trace_id: 'trace-dash',
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )
    const client = new ApiClient({ fetchImpl })
    const result = await client.getDashboard()
    expect(result.data.status).toBe('partial')
    expect(result.data.errors).toEqual([{ source: 'metrics', code: 'SOURCE_NOT_READY' }])
    expect(fetchImpl.mock.calls[0]?.[1]?.method).toBeUndefined()
  })

  it('reads the closed product catalog list envelope', async () => {
    const fetchImpl = vi.fn(async () =>
      new Response(
        JSON.stringify({
          data: [
            {
              code: 'whatsapp_business_messaging',
              name: 'WhatsApp 企业消息',
              availability: 'unverified',
              reason_code: 'CAPABILITY_UNVERIFIED',
            },
          ],
          trace_id: 'trace-products',
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )
    const client = new ApiClient({ fetchImpl })
    const result = await client.listProducts()
    expect(result.data).toHaveLength(1)
    expect(result.data[0]?.availability).toBe('unverified')
  })
})
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd /home/biaogeai002/desktop/worker-space/whatsapp
pnpm --filter @wa/api-client test
```

Expected: FAIL — `client.getDashboard is not a function`。

- [ ] **Step 3: Add types and methods**

在 `client.ts` 类型别名区追加：

```ts
export type DashboardView = components['schemas']['DashboardView']
export type DashboardSourceError = components['schemas']['DashboardSourceError']
export type DashboardConversationRef = components['schemas']['DashboardConversationRef']
export type DashboardRanking = components['schemas']['DashboardRanking']
export type ProductCatalogItem = components['schemas']['ProductCatalogItem']
```

在 `ApiClient` 类方法区（`listRoles` 附近）追加：

```ts
  getDashboard(): Promise<Envelope<DashboardView>> {
    return this.request<Envelope<DashboardView>>('/api/v1/dashboard')
  }

  listProducts(): Promise<Envelope<ProductCatalogItem[]>> {
    return this.request<Envelope<ProductCatalogItem[]>>('/api/v1/products')
  }
```

在 `index.ts` 导出列表追加：

```ts
  type DashboardConversationRef,
  type DashboardRanking,
  type DashboardSourceError,
  type DashboardView,
  type ProductCatalogItem,
```

- [ ] **Step 4: Run tests and typecheck to verify they pass**

```bash
cd /home/biaogeai002/desktop/worker-space/whatsapp
pnpm --filter @wa/api-client test
pnpm --filter @wa/api-client run typecheck
```

Expected: 测试 24 passed（原 22 + 新 2）；typecheck 无错误。

- [ ] **Step 5: Commit**

```bash
git add packages/api-client/src/client.ts packages/api-client/src/index.ts packages/api-client/tests/client.test.ts
git commit -m "feat(api04): add dashboard and product catalog client methods"
```

### Task 3: Products page — real API consumption

**Files:**
- Modify: `vue/admin/src/features/workspace/catalog.ts`（kind 联合类型加 `'products'`，products 页 kind 改值）
- Modify: `vue/admin/src/app/router/index.ts`（workspaceViews 增加 products 映射）
- Create: `vue/admin/src/features/workspace/views/ProductsView.vue`
- Create: `vue/admin/tests/ProductsView.test.ts`
- Modify: `vue/admin/tests/Workspace.test.ts`（kind 映射断言）

**Interfaces:**
- Consumes: Task 2 的 `api.listProducts()`、`ApiError`；`authStore`。
- Produces: 路由 `/products` 渲染真实目录；状态标签 `API04 已接入`，可用性列显示"未验证"警告标签且无激活类操作按钮。

- [ ] **Step 1: Write the failing view test**

Create `vue/admin/tests/ProductsView.test.ts`:

```ts
import { describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createRouter, createWebHistory } from 'vue-router'
import ElementPlus from 'element-plus'
import { ApiError } from '@wa/api-client'
import ProductsView from '../src/features/workspace/views/ProductsView.vue'

vi.mock('@wa/api-client', async importOriginal => {
  const actual = await importOriginal<typeof import('@wa/api-client')>()
  return { ...actual, api: { listProducts: vi.fn() } }
})

const { api } = await import('@wa/api-client')

function mountView() {
  const router = createRouter({ history: createWebHistory(), routes: [{ path: '/products', component: ProductsView }] })
  return { router, wrapper: mount(ProductsView, { global: { plugins: [router, ElementPlus] } }) }
}

describe('ProductsView', () => {
  it('renders the server catalog with unverified badges and no activation actions', async () => {
    vi.mocked(api.listProducts).mockResolvedValue({
      data: [
        { code: 'whatsapp_business_messaging', name: 'WhatsApp 企业消息', availability: 'unverified', reason_code: 'CAPABILITY_UNVERIFIED' },
      ],
      trace_id: 't1',
    })
    const { wrapper } = mountView()
    await flushPromises()
    expect(wrapper.text()).toContain('API04 已接入')
    expect(wrapper.text()).toContain('WhatsApp 企业消息')
    expect(wrapper.text()).toContain('未验证')
    expect(wrapper.find('[data-test="activate"]').exists()).toBe(false)
  })

  it('surfaces permission errors without falling back to demo rows', async () => {
    vi.mocked(api.listProducts).mockRejectedValue(new ApiError('FORBIDDEN', '权限不足', 403, null, 'trace-403'))
    const { wrapper } = mountView()
    await flushPromises()
    expect(wrapper.text()).toContain('HTTP 403')
    expect(wrapper.text()).toContain('权限不足')
    expect(wrapper.text()).not.toContain('本地示例')
  })
})
```

- [ ] **Step 2: Run to verify failure**

```bash
cd /home/biaogeai002/desktop/worker-space/whatsapp
pnpm --filter @wa/admin test -- ProductsView
```

Expected: FAIL — 模块 `ProductsView.vue` 不存在。

- [ ] **Step 3: Implement the view and route mapping**

`catalog.ts`：`PageDefinition['kind']` 联合类型中加入 `'products'`；products 页定义改为 `page('products', '功能目录', '工作空间', 'F04', '查看各业务能力的后端接入与可用状态。', ['能力', '可用性', '原因'], ['详情'], 'products')`。

`router/index.ts` 的 `workspaceViews` 增加：

```ts
  products: () => import('../../features/workspace/views/ProductsView.vue'),
```

Create `vue/admin/src/features/workspace/views/ProductsView.vue`:

```vue
<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ApiError, api, type ProductCatalogItem } from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const items = ref<ProductCatalogItem[]>([])
const loading = ref(false)
const readError = ref('')
const ready = ref(false)

function describeError(caught: unknown): string {
  if (caught instanceof ApiError) {
    return `HTTP ${caught.status} · ${caught.code} · ${caught.message}${caught.traceId ? ` · trace_id=${caught.traceId}` : ''}`
  }
  return caught instanceof Error ? caught.message : '功能目录 API 读取失败，请重试。'
}

async function loadProducts() {
  loading.value = true
  readError.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    const result = await api.listProducts()
    items.value = result.data
  } catch (caught) {
    readError.value = describeError(caught)
  } finally {
    ready.value = true
    loading.value = false
  }
}

onMounted(() => { void loadProducts() })
</script>

<template>
  <section class="workspace-page">
    <div class="page-heading"><div><h1>功能目录</h1><p>查看各业务能力的后端接入与可用状态；可用性以服务端为准。</p></div><el-tag effect="plain">F04 · API04 已接入</el-tag></div>
    <el-alert v-if="readError" type="error" :title="readError" :closable="false" show-icon />
    <el-skeleton v-if="loading" :rows="5" animated />
    <el-card v-else-if="ready && !readError" shadow="never">
      <el-table :data="items" stripe style="width:100%">
        <el-table-column prop="code" label="能力编号" min-width="200" />
        <el-table-column prop="name" label="能力" min-width="160" />
        <el-table-column label="可用性" min-width="120">
          <template #default="{ row }">
            <el-tag v-if="row.availability === 'supported'" type="success">已支持</el-tag>
            <el-tag v-else-if="row.availability === 'unsupported'" type="info">不支持</el-tag>
            <el-tag v-else type="warning">未验证</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="reason_code" label="原因" min-width="180" />
      </el-table>
    </el-card>
  </section>
</template>
```

`Workspace.test.ts` 第一条用例内追加断言：

```ts
    expect(pages.find(page => page.id === 'products')?.kind).toBe('products')
    expect(workspaceViews['products']).toBeTypeOf('function')
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd /home/biaogeai002/desktop/worker-space/whatsapp
pnpm --filter @wa/admin test
```

Expected: 全量通过（含新增 ProductsView 2 条；Workspace.test.ts kind 断言更新后通过）。

- [ ] **Step 5: Commit**

```bash
git add vue/admin/src/features/workspace/catalog.ts vue/admin/src/app/router/index.ts vue/admin/src/features/workspace/views/ProductsView.vue vue/admin/tests/ProductsView.test.ts vue/admin/tests/Workspace.test.ts
git commit -m "feat(api04): wire products page to real catalog API"
```

### Task 4: Dashboard page — partial aggregate banner

**Files:**
- Modify: `vue/admin/src/app/layout/DashboardView.vue`
- Create: `vue/admin/tests/DashboardView.test.ts`

**Interfaces:**
- Consumes: Task 2 的 `api.getDashboard()`、`ApiError`；`authStore`。
- Produces: 工作台顶部真实状态条——`status=partial` 时显示"数据源未接入"警告并列出 `errors[].source`；不渲染任何占位 KPI 数值；401/403 时显示对应错误而非本地演示。

- [ ] **Step 1: Write the failing test**

Create `vue/admin/tests/DashboardView.test.ts`:

```ts
import { describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError } from '@wa/api-client'
import DashboardView from '../src/app/layout/DashboardView.vue'

vi.mock('@wa/api-client', async importOriginal => {
  const actual = await importOriginal<typeof import('@wa/api-client')>()
  return { ...actual, api: { getDashboard: vi.fn() } }
})

const { api } = await import('@wa/api-client')

describe('DashboardView', () => {
  it('shows explicit partial sources instead of placeholder KPI numbers', async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({
      data: {
        status: 'partial',
        metrics: null,
        recent_conversations: [],
        rankings: [],
        errors: [
          { source: 'metrics', code: 'SOURCE_NOT_READY' },
          { source: 'recent_conversations', code: 'SOURCE_NOT_READY' },
          { source: 'rankings', code: 'SOURCE_NOT_READY' },
        ],
      },
      trace_id: 't1',
    })
    const wrapper = mount(DashboardView, { global: { plugins: [ElementPlus] } })
    await flushPromises()
    expect(wrapper.text()).toContain('数据源未接入')
    expect(wrapper.text()).toContain('metrics')
    expect(wrapper.text()).not.toContain('会话数：0')
  })

  it('surfaces auth failures without local demo fallback', async () => {
    vi.mocked(api.getDashboard).mockRejectedValue(new ApiError('FORBIDDEN', '权限不足', 403, null, 'trace-403'))
    const wrapper = mount(DashboardView, { global: { plugins: [ElementPlus] } })
    await flushPromises()
    expect(wrapper.text()).toContain('HTTP 403')
    expect(wrapper.text()).toContain('权限不足')
  })
})
```

- [ ] **Step 2: Run to verify failure**

```bash
pnpm --filter @wa/admin test -- DashboardView
```

Expected: FAIL — 页面尚无 `数据源未接入` 文案。

- [ ] **Step 3: Implement the banner**

`DashboardView.vue` `<script setup>` 增加（保留既有 registry 统计逻辑）：

```ts
import { onMounted, ref } from 'vue'
import { ApiError, api, type DashboardSourceError } from '@wa/api-client'
import { authStore } from '../../features/auth/authStore'

const dashboardStatus = ref<'idle' | 'ok' | 'partial' | 'error'>('idle')
const dashboardErrors = ref<DashboardSourceError[]>([])
const dashboardError = ref('')

async function loadDashboard() {
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    const result = await api.getDashboard()
    dashboardStatus.value = result.data.status
    dashboardErrors.value = result.data.errors
  } catch (caught) {
    dashboardStatus.value = 'error'
    dashboardError.value = caught instanceof ApiError
      ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${caught.traceId ? ` · trace_id=${caught.traceId}` : ''}`
      : caught instanceof Error ? caught.message : '工作台 API 读取失败。'
  }
}

onMounted(() => { void loadDashboard() })
```

模板在 `page-heading` 后追加：

```html
    <el-alert v-if="dashboardStatus === 'partial'" type="warning" :closable="false" show-icon
      :title="`数据源未接入：${dashboardErrors.map(item => item.source).join('、')}`"
      description="指标与明细按 T10 计划接入；本页不展示占位数值。" />
    <el-alert v-else-if="dashboardStatus === 'error'" type="error" :closable="false" show-icon :title="dashboardError" />
```

并把首屏文案 `浏览前端工作空间；真实数据和调度待后端接入。` 改为 `工作台聚合与功能目录已接入 API04；指标数据源按 T10 计划接入。`，`<el-tag>前端演示</el-tag>` 改为 `<el-tag>API04 已接入</el-tag>`。

- [ ] **Step 4: Run tests to verify they pass**

```bash
pnpm --filter @wa/admin test
```

Expected: 全量通过。

- [ ] **Step 5: Commit**

```bash
git add vue/admin/src/app/layout/DashboardView.vue vue/admin/tests/DashboardView.test.ts
git commit -m "feat(api04): surface dashboard partial aggregate on admin home"
```

### Task 5: Registry, acceptance docs, progress log

**Files:**
- Modify: `vue/admin/src/features/workspace/apiIntegrationRegistry.ts`
- Modify: `vue/admin/tests/App.test.ts`
- Modify: `docs/delivery/FRONTEND-API-INTEGRATION-MATRIX.md`
- Modify: `docs/delivery/FRONTEND-INTEGRATION-MAP.md`
- Modify: `docs/progress/whatapp-development-progress.md`
- Modify: `docs/WORK-LOG.md`

**Interfaces:**
- Consumes: Task 3/4 完成后的页面真实接入状态。
- Produces: F04 注册表记录 `connected`（`apiMethods: ['getDashboard', 'listProducts']`），文档矩阵与进度日志同步，不夸大 T10 指标完成度。

- [ ] **Step 1: Update the registry and its shell test**

`apiIntegrationRegistry.ts` 的 F04 行替换为：

```ts
  {
    feature: 'F04',
    apiGroup: 'API04',
    state: 'connected',
    pageIds: ['products'],
    apiMethods: ['getDashboard', 'listProducts'],
    reason: '工作台 partial 聚合与产品目录已接入；KPI 数据源按 T10 接入前服务端显式返回 partial。',
  },
```

`App.test.ts` 第二条用例在 `/contacts` 断言前插入：

```ts
    await router.push('/products')
    expect(wrapper.find('.workspace-banner').text()).toContain('当前页面已接入后端 API')
```

- [ ] **Step 2: Run admin tests to verify**

```bash
pnpm --filter @wa/admin test
```

Expected: 全量通过。

- [ ] **Step 3: Update the three docs**

`FRONTEND-API-INTEGRATION-MATRIX.md` F04 行替换为：

```markdown
| F04 工作台/功能目录 | API04 | 工作台概览、功能目录 | `DashboardView` / `ProductsView.vue` | `getDashboard`、`listProducts` | `connected` | 页面消费真实 API04；KPI 数据源按 T10 接入前返回显式 partial，目录未验证能力不显示已启用 |
```

`FRONTEND-INTEGRATION-MAP.md` F04/F05 行中 F04 部分改为 `功能目录、工作台概览 | API04（partial 聚合 + 目录已接入；连接 API05 未完成）`。

`whatapp-development-progress.md` 追加小节：记录 API04 最小切片落地（两条端点、partial 语义、目录白名单）、测试证据数字、T10 依赖未解除的边界。

`docs/WORK-LOG.md` 追加同日条目：契约变更 → 双跑幂等导出 → 前端接入 → 测试证据，逐条列实际通过的命令与计数。

- [ ] **Step 4: Commit**

```bash
git add vue/admin/src/features/workspace/apiIntegrationRegistry.ts vue/admin/tests/App.test.ts docs/delivery/FRONTEND-API-INTEGRATION-MATRIX.md docs/delivery/FRONTEND-INTEGRATION-MAP.md docs/progress/whatapp-development-progress.md docs/WORK-LOG.md
git commit -m "docs(api04): mark F04 workspace slice connected with partial-aggregate boundary"
```

### Task 6: Full verification sweep

**Files:** 无新增（仅修复失败时改动的文件）。

- [ ] **Step 1: Service full suite with real MySQL**

```bash
cd /home/biaogeai002/desktop/worker-space/whatsapp/Service
export DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_local_acceptance_test'
.venv/bin/pytest -q
```

Expected: 全部通过，覆盖率 line/branch ≥ 80% 门禁通过（workspace 新模块应达 ~100%）。

- [ ] **Step 2: Frontend full gates**

```bash
cd /home/biaogeai002/desktop/worker-space/whatsapp
pnpm --filter @wa/api-client test
pnpm --filter @wa/api-client run typecheck
pnpm --filter @wa/api-client run lint
pnpm --filter @wa/admin test
pnpm --filter @wa/admin run typecheck
pnpm --filter @wa/admin run lint
pnpm --filter @wa/admin run build
```

Expected: 全部退出码 0；构建保留既有 >500 kB 主包警告不算失败。

- [ ] **Step 3: Contract idempotency and diff hygiene**

```bash
cd /home/biaogeai002/desktop/worker-space/whatsapp/Service
.venv/bin/python scripts/export_openapi.py
.venv/bin/python scripts/export_openapi.py
cd /home/biaogeai002/desktop/worker-space/whatsapp
pnpm --filter @wa/api-client run generate
git diff --exit-code Service/contracts/openapi.lock.json packages/api-client/src/generated
git diff --check main
git status --short
```

Expected: diff 幂等退出码 0；`git diff --check main` 无空白错误；工作区无计划外文件。

## Self-Review Notes

- Spec coverage：AC04.01（M 门 + tenant.read + SingleEnvelope 键集断言）→ Task 1；AC04.02（unverified 白名单 + 前端无激活操作）→ Task 1/3；AC04.03（partial/errors 显式 + 前端禁止占位数值）→ Task 1/4。F04.01 的真实 KPI 数据源按依赖裁决留给 T10，不在本计划虚报。
- 冻结边界：不新增迁移、不动 F01–F03 已验收行为（仅 main.py 增一行挂载）；权限复用 `tenant.read`，无新权限码。
- 后续待用户/DEC 裁决项：目录条目集（4 条）为初版提案，冻结前可按产品意见增删；`reason_code` 枚举同样待契约批准后固化。
