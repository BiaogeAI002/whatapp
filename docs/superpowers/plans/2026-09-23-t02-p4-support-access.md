# T02-P4 支持访问面（S）——申请·批准·限时会话 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 交付 T02-P4：平台支持访问全链路——P 提交支持申请、M 审批生成**限时 grant**（申请者≠批准人）、P 换取**独立 S 只读会话**、S 按显式注册的路由白名单只读访问（默认拒绝），补齐 API-CONTRACT §API03 的 S 面与 SM01 的 S 会话规则。

**Architecture:** rev6 落 DATA-MODEL-SPEC 已定义的三张 T 表（`support_access_requests`/`support_access_grants`/`support_sessions`，含 O10 可空 grant_id）。服务层 `services/support_access.py`（申请/待办/批准/撤销，批准走 L6 行锁短事务）+ `services/support_sessions.py`（换会话/读视图/退出，独立 Cookie/audience）。S 只读通道走**显式注册表** `services/support_registry.py`：allowed_action → (method, path, view builder, 脱敏等级) 的闭合映射，默认拒绝。路由：P 面进 `platform_tenants_api.py` 同 router（申请/换会话），M 面进 `api.py`（待办/批准/撤销），S 面新 `support_api.py`（csrf/白名单读/退出）。

**Tech Stack:** 同 P3：FastAPI + SQLAlchemy 2.0 sync + Alembic（rev6）+ MySQL 8.4（`*_test` schema）。

**契约依据（implementer 必读）:** `docs/api/API-CONTRACT.md` §API03 支持访问段（P 申请→M 批准子集→P 换 S 会话→S 只读 GET/下载；S 非业务写例外仅 download/socket ticket、CSRF、退出自身）、§1（身份类型 S 定义、错误表、If-Match）、`docs/architecture/STATES.md` SM01（S 会话独立、不冒充 M、到期失效）、DATA-MODEL-SPEC O10/L6 与三表列定义（§3.3）、`docs/api/OPENAPI-31.json` 七条 support 路径 schema 为响应字段权威。AC 对应 `docs/quality/ACCEPTANCE.md` AC03 的 S 面行（以文件现状为准，标 not_run 的 S 面项即本计划目标）。

**范围外（不做）:** download/socket ticket 具体实现（API20/21 的 T12 域——票证本体拟建，本计划只留注册表注释位）；S 面 WebSocket（EVENTS/T12）；跨租户批量支持；grant 到期自动回收 worker（超期由读取/换会话时惰性失效，定时清理挂 DEC05）。

**本计划锁定的设计裁决:**
1. **申请者≠批准人**（L6）：批准在单条 `SELECT ... FOR UPDATE` 锁 request 行的短事务内完成——校验子集→建 grant→decision=approved 同事务；申请者本人批准 → 403 FORBIDDEN。
2. **批准范围是申请子集**：`allowed_actions ⊆ requested_actions`、`resource_scope ⊆ requested_resource_scope`，越界 → 422 VALIDATION_FAILED（details 列越界项）。
3. **S 会话三重绑定**：grant 有效（未撤销未过期）+ P 会话当前有效 + resource_scope；任一失效读侧即 401/403（惰性置 expired）。
4. **S 路由白名单默认拒绝**：`support_registry.py` 是唯一入口，未注册动作 → 403 FORBIDDEN（契约"S 可访问的每个只读路由必须显式注册，默认拒绝"）。
5. **S 不能写业务**：S 面仅 `/support-auth/csrf`、`/support-sessions/{id}`（退出自身）与注册表内 GET；其余写端点由"路由不存在 + 注册表拒绝"双层保证。

---

## 文件结构地图

| 文件 | 动作 | 职责 |
| --- | --- | --- |
| `Service/app/modules/identity/models.py` | 改 | SupportAccessRequest/Grant/Session 三模型 |
| `Service/migrations/versions/<rev6>.py` | 建 | 三表（autogenerate 保留；O10 可空 FK） |
| `Service/app/modules/identity/services/support_access.py` | 建 | 申请/待办/批准（L6 锁）/撤销 |
| `Service/app/modules/identity/services/support_sessions.py` | 建 | 换 S 会话/视图/退出（三重绑定） |
| `Service/app/modules/identity/services/support_registry.py` | 建 | allowed_action→路由+视图+脱敏 闭合注册表 |
| `Service/app/modules/identity/support_api.py` | 建 | S 面路由（csrf/白名单读/退出） |
| `Service/app/modules/identity/api.py` | 改 | M 面待办/批准/撤销 |
| `Service/app/modules/identity/platform_tenants_api.py` | 改 | P 面申请/查询/换会话 |
| `Service/app/modules/identity/schemas.py` | 改 | 申请/批准/grant/S 会话 DTO |
| `Service/app/main.py` | 改 | 挂载 support_api |
| `Service/tests/conftest.py` | 改 | _TABLES + support 工厂 |
| `Service/tests/**` | 建/改 | 各任务测试 |

---

### Task 1: rev6——support_access 三表落库

**Files:** models.py；migrations/versions/<rev6>；tests/conftest.py；test: `tests/integration/identity/test_support_tables.py`

- [x] **Step 1: 失败测试——表结构 + 真实插入冒烟**（P3 教训：仅 schema 形状断言会掩盖"行插不进"）：

```python
"""rev6 表结构：support_access 三表（O10 可空 grant_id、L6 审批锁语义的载体）。"""

from sqlalchemy import inspect


def test_support_tables_shapes(db_engine, migrated):
    req = {c["name"] for c in inspect(db_engine).get_columns("support_access_requests")}
    assert req == {"id", "tenant_id", "created_at", "updated_at", "version",
                   "support_user_id", "requested_actions", "requested_resource_scope",
                   "reason", "expires_at", "decision", "decided_by", "grant_id"}
    grant = {c["name"] for c in inspect(db_engine).get_columns("support_access_grants")}
    assert grant == {"id", "tenant_id", "created_at", "updated_at", "version",
                     "support_user_id", "approved_by", "reason", "allowed_actions",
                     "resource_scope", "expires_at", "revoked_at"}
    sess = {c["name"] for c in inspect(db_engine).get_columns("support_sessions")}
    assert {"grant_id", "platform_session_id", "token_hash", "status", "expires_at"} <= sess
    # O10：grant_id 未批准前 NULL（多 NULL 合法）、批准后指向 grants——可空 FK
    req_fks = {fk["name"]: fk for fk in inspect(db_engine).get_foreign_keys("support_access_requests")}
    assert req_fks["fk_support_access_requests_grant"]["constrained_columns"] == ["grant_id"]


def test_support_rows_actually_insert(make_tenant, make_platform_membership, clean_tables, db_engine):
    # P3 真雷教训：形状断言全绿也可能整列装不下值——必须真实 INSERT 一行长值
    ...
    # 断言 requested_actions/resource_scope JSON 长数组、reason 500 字满额均可落库回读
```

- [x] **Step 2: 确认失败**（表不存在）Run: `cd Service && DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test' REQUIRE_MYSQL_TESTS=1 uv run pytest -q --no-cov tests/integration/identity/test_support_tables.py`

- [x] **Step 3: 实现模型**（与 DATA-MODEL-SPEC §3.3 逐列一致；varchar+CHECK 不用 MySQL ENUM；**无隐式默认、服务层显式赋值**（P3 记账 1 口径）；JSON 列照 `member_invitations.role_ids` 惯例 `Mapped[list[str]]`）：

```python
class SupportAccessRequest(Base, TenantIDMixin, IDMixin):
    """支持访问申请（T）：未批准前 grant_id NULL，批准后指向 grant（O10 可空 FK）。"""

    __tablename__ = "support_access_requests"
    support_user_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    requested_actions: Mapped[list[str]] = mapped_column(JSON(), nullable=False)
    requested_resource_scope: Mapped[list[str]] = mapped_column(JSON(), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    decision: Mapped[str] = mapped_column(String(10), nullable=False)
    decided_by: Mapped[str | None] = mapped_column(UUIDBinary())
    grant_id: Mapped[str | None] = mapped_column(UUIDBinary())
    __table_args__ = (
        CheckConstraint("decision in ('pending','approved','rejected')",
                        name="chk_support_access_requests_decision"),
        # O10 可空 FK 必须复合：grants PK=(tenant_id,id)，单列 FK 在 MySQL 无唯一键支撑建不起来
        # （L125 原文即"grant_id（复合 FK）"；任一列 NULL 放行，多 NULL 语义不变）
        ForeignKeyConstraint(["tenant_id", "grant_id"], ["tenant_id", "id"],
                            name="fk_support_access_requests_grant"),
        Index("ix_support_requests_tenant_decision", "tenant_id", "decision"),
    )


class SupportAccessGrant(Base, TenantIDMixin, IDMixin):
    """支持访问授权（T）：只读范围到资源，申请者不可代批准（L6 服务层）。"""

    __tablename__ = "support_access_grants"
    support_user_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    approved_by: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    allowed_actions: Mapped[list[str]] = mapped_column(JSON(), nullable=False)
    resource_scope: Mapped[list[str]] = mapped_column(JSON(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        Index("ix_support_grants_user_expires", "tenant_id", "support_user_id", "expires_at"),
    )


class SupportSession(Base, TenantIDMixin, IDMixin):
    """S 会话（T，事件）：grant+platform_session 双外键绑定，token 只存 hash；不冒充成员。"""

    __tablename__ = "support_sessions"
    grant_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("support_access_grants.id", name="fk_support_sessions_grant"),
        nullable=False,
    )
    platform_session_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("platform_sessions.id", name="fk_support_sessions_platform"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(
        VARCHAR(64, collation="ascii_bin"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_support_sessions_token"),
        CheckConstraint("status in ('active','revoked','expired')",
                        name="chk_support_sessions_status"),
        Index("ix_support_sessions_grant_status", "grant_id", "status"),
    )
```

（`support_user_id` 语义=被支持的平台成员——DMS 列注"support_user_id FK"，实现口径取单列 FK 指向 `platform_memberships.id` 并在报告注明；若 DMS 他处另有明确指向以 DMS 为准。）

- [x] **Step 4: autogenerate rev6 + 零漂移**：down_revision=`e8c94ded1db7`；清桩；`uv run alembic upgrade head && uv run alembic check`（Expected: No new upgrade operations detected）

- [x] **Step 5: conftest**：`_TABLES` 追加三表（rev6/25 表注释）+ `make_support_request`/`make_support_grant` 工厂（未知列 TypeError 守卫模式、生成列不进 INSERT、UNHEX(REPLACE) 口径一致）。

- [x] **Step 6: 过测 + 提交** `feat: rev6——support_access 三表落库（O10/L6 载体）`

---

### Task 2: support_access——申请/待办/批准/撤销

**Files:** services/support_access.py（新）；schemas.py、api.py、platform_tenants_api.py；test: `tests/integration/identity/test_support_access.py`

- [x] **Step 1: 失败测试**：P POST `/tenants/{tenant_id}/support-access-requests`（requested_actions/resource_scope/reason/expires_at → 201，decision=pending）；P GET 同路径；M GET `/support-access-requests`（本租户 pending 待办）；M POST `/support-access-requests/{id}/approve`（子集校验、**自批 403**、If-Match 428/409）；M DELETE `/support-access-grants/{id}` → 204（revoked_at 置位）；**L6 锁语义**（monkeypatch/第二连接验证 FOR UPDATE 短事务：批准三步同事务、任一步失败全回滚 decision 不变）；越子集 422 details 列码。

- [x] **Step 2: 确认失败**

- [x] **Step 3: 实现** `support_access.py` 批准核心：

```python
def approve_request(session, tenant_id, request_id, actor_id, *, expected_version,
                    allowed_actions, resource_scope, expires_at) -> dict:
    # L6：行锁短事务——校验子集→建 grant→decision=approved 同事务，杜绝半批准状态
    row = session.execute(
        text(
            "SELECT id, support_user_id, requested_actions, requested_resource_scope,"
            " decision, version FROM support_access_requests "
            "WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) AND id=UNHEX(REPLACE(:i,'-','')) "
            "FOR UPDATE"
        ),
        {"t": tenant_id, "i": request_id},
    ).first()
    if row is None:
        raise ServiceError(RESOURCE_NOT_FOUND, "支持申请不存在", status_code=404)
    # 自批按同一自然人比对（经 users.user_id）：support_user_id 与 actor_id 分属
    # platform_memberships/memberships 两个 id 空间，直接比较是死比较（计划原文笔误）
    if _same_natural_person(row.support_user_id, actor_id):
        # 契约明文"申请者不能自批"：自批等于自我授权，与授权天花板同一类防线
        raise ServiceError(FORBIDDEN, "申请者不能批准自己的支持申请", status_code=403)
    # decision != pending → 409；version != expected → 409 VERSION_CONFLICT
    # 子集校验：set(allowed_actions) <= set(row.requested_actions)（resource_scope 同理）
    #   越界 → 422 VALIDATION_FAILED，details=[{"field":"allowed_actions","reason":code}...]
    # INSERT support_access_grants + UPDATE request(decision='approved', grant_id, decided_by) 同事务
```

- [x] **Step 4: 路由**：P 面申请/查询进 `platform_tenants_api.py`（**`platform.support.request` 门**——种子 104 号专用码，POST 与 GET 同挂发起域；计划原文误写 platform.tenant.update，2026-09-24 勘误）；M 面待办/批准/撤销进 `api.py`（`support.approve` 种子码门；待办读用 `support.requests.read` 种子码）；DTO 按 OPENAPI-31。

- [x] **Step 5: 过测 + 提交** `feat: 支持访问申请/审批——L6 行锁短事务与子集校验`

---

### Task 3: support_sessions——P 换 S 会话 + 退出

**Files:** services/support_sessions.py、support_api.py（新）；schemas.py、main.py；test: `tests/integration/identity/test_support_sessions.py`

- [x] **Step 1: 失败测试**：P POST `/tenants/{tenant_id}/support-sessions` {grant_id} → 201 SupportSessionView + **独立 `wa_support_session` Cookie**（签发瞬间重验三重绑定）；S DELETE `/support-sessions/{id}` → 204（仅自身；CSRF+Origin）；GET `/support-auth/csrf`（S 会话绑定）；已撤销/过期 grant 换会话 403/404；S 会话过期惰性置 expired → 后续读 401；M/P Cookie 打 S 端点 401。

- [x] **Step 2: 确认失败**

- [x] **Step 3: 实现** `support_sessions.py`：

```python
def issue_support_session(session, *, tenant_id, grant_id, platform_session_id) -> dict:
    # 换会话是特权动作：三重绑定在签发瞬间全部重验
    # （契约"每次请求重验 P 会话、grant 和资源范围"）
    grant = session.execute(...).scalar_one_or_none()
    if grant is None or grant.tenant_id != tenant_id:
        raise ServiceError(RESOURCE_NOT_FOUND, "支持授权不存在", status_code=404)
    current = now()
    if grant.revoked_at is not None or grant.expires_at <= current:
        raise ServiceError(FORBIDDEN, "支持授权已失效", status_code=403)
    token = sec.new_session_token()
    # S 会话 TTL=2h 且不得超过 grant.expires_at：短时支持会话不得续命超授权期（SM01）
    expires_at = min(current + timedelta(hours=2), grant.expires_at)
    ...
```

`support_api.py`：`_support_actor`（只读 `wa_support_session`）、`GET /support-auth/csrf`、`DELETE /support-sessions/{id}`、Task 4 注册表读路由挂载；守卫从 `api.py` import（`same_origin`/`check_csrf` 单源）。

- [x] **Step 4: 过测 + 提交** `feat: S 只读会话签发/退出——三重绑定与独立 Cookie`

---

### Task 4: support_registry——S 只读白名单（默认拒绝）

**Files:** services/support_registry.py（新）；support_api.py；test: `tests/integration/identity/test_support_registry.py`

- [x] **Step 1: 失败测试**：注册表命中（`members.read` → `GET /support/members` 脱敏白名单）→ 200 且 **resource_scope 过滤生效**（scope 外资源不出现）；**未注册动作 403**（路由层 404 + 注册表层 403 双层各用例）；S 会话 allowed_actions 不含目标动作 → 403；S POST 写端点 → 405/403（只读保证）；M Cookie 打 S 端点 401。

- [x] **Step 2: 确认失败**

- [x] **Step 3: 实现** `support_registry.py`（闭合映射，新增只读能力必须登记，未登记即拒）：

```python
"""S 只读路由注册表：allowed_action → 读路由+视图+脱敏等级的闭合映射。
契约要求 S 可访问的每个只读路由显式注册、默认拒绝——本表是唯一入口，
新增支持面只读能力必须在此登记，未登记即 403。"""

SUPPORT_ROUTE_REGISTRY: dict[str, SupportRoute] = {
    "members.read": SupportRoute(
        method="GET", path="/support/members",
        # 脱敏等级：S 只见 Member 白名单字段（契约 §2），不含联系方式类扩展字段
        view=members.list_members, view_kwargs={"redacted": True},
    ),
    "organizations.read": SupportRoute(
        method="GET", path="/support/organizations",
        view=organizations.list_organizations, view_kwargs={"redacted": True},
    ),
    # 后续能力（消息/文件下载）经评审后追加；download/socket ticket 本体 T12 拟建
}
```

（脱敏开关为服务层显式参数——若现有 `list_members`/`list_organizations` 无该参数，本任务加最小脱敏开关并在报告申报；P3 教训：新增参数须有真用例断言脱敏字段确实缺席。）

- [x] **Step 4: 过测 + 提交** `feat: S 只读路由注册表——显式登记、默认拒绝`

---

### Task 5: AC03 S 面验收 + 文档同步 + 收尾

**Files:** test: `tests/integration/identity/test_support_acceptance.py`；docs/quality/ACCEPTANCE.md、docs/delivery/TASKS.md、docs/WORK-LOG.md、本计划

- [x] **Step 1: 验收矩阵**（断言清单以 ACCEPTANCE.md 的 AC03 S 面行为准）：申请→批准（子集+非自批）→换会话→S 只读（含 scope 过滤）→退出 全链路；grant 过期/撤销后换会话 403 且既有 S 会话读失效；自批 403；越子集 422；未注册动作 403；S 写端点拒绝；M/P/S 三 Cookie 互斥矩阵。

- [x] **Step 2: 全量门禁**：REQUIRE_MYSQL_TESTS=1 全量 + `uv run python scripts/check_coverage.py coverage.json`（记录 line/branch）+ ruff + mypy + `alembic check` + 契约工件双跑幂等。

- [x] **Step 3: 推送 + CI 核实**：推 `feat/t02-p4-support-access` + `python3 scripts/ci_status.py --branch feat/t02-p4-support-access --wait`；**CI 绿前不得声称通过**。

- [x] **Step 4: 文档同步**：ACCEPTANCE AC03 S 面运行记录（证据=run URL+数字）；TASKS T02 行改"P4 done"；WORK-LOG 交接（遗留：download/socket ticket 拟建、grant 清理挂 DEC05、S WebSocket 属 T12）；本计划勾选 + 文末执行记录（终态口径/提交链/评审摘要/适配清单）。**并含以下评审记账**（逐条落盘）：
  - [x] 1. OPENAPI-31 支持族两条列表路径补 `limit`/`cursor` 参数声明（与 P3 记账同族缺口，实现/lock 已有）； **落点：OPENAPI-31 `/tenants/{tenant_id}/support-access-requests` GET 与 `/support-access-requests` GET 补 limit/cursor parameters（已改，5c8a791）**
  - [x] 2. **L6 audit 腿挂起**：DMS L6 要求"创建 grant+改 decision+记 audit 同事务"，但 audit_logs/platform_audit_logs 表尚未建模（T12 域）——WORK-LOG 登记挂起项，audit 表落地时补同事务审计腿； **落点：WORK-LOG P4 交接"遗留清单"第 1 条登记挂起+关联 LOGGING-GAP-REPORT 缺口 #5（audit 表落地时在 approve_request 同事务补写）**
  - [x] 3. approve 201 只回 Location 无 ETag 与 §1 总则的字面张力——在 §1 或 OPENAPI 注一句例外（GrantView 无 version），防后人当 bug 修； **落点：API-CONTRACT §1 创建面例外记账句（If-Match 校验对象=申请行、GrantView 无 version、勿当 bug 修；已改，5c8a791）**
  - [x] 4. `_scope_violations` 无递归深度上限（特权身份可投极深嵌套触发 500）——记档，或随本步顺手加深度上限； **落点：WORK-LOG P4 遗留备忘记账 4（量级小未加限，后续可加深度上限/pydantic 校验收口）**
  - [x] 5. FOR UPDATE 阻塞语义为间接断言（串行改写验"读到最新态"）——记档； **落点：WORK-LOG P4 遗留备忘记账 5（串行等价验证非真并发压测）**
  - [x] 6. P 本人列表缺 (tenant_id, support_user_id) 索引（量级小无实感）——记档备忘； **落点：WORK-LOG P4 遗留备忘记账 6（慢查询浮现时补）**
  - [x] 7. S 会话签发侧 grant 检查到 commit 间无 FOR UPDATE（并发撤销可致失效 grant 短暂落库；读侧逐请求重验即杀 + 主体字段不可变已缓解）——记档，或后续 issue 内 grant 行 FOR UPDATE 收紧； **落点：WORK-LOG P4 遗留备忘记账 7（收紧挂后续 issue）**
  - [x] 8. "并发行 CAS" 为串行模拟断言（rowcount≠1 腿经直调达成，注释已披露）——并入备忘 5 旁注； **落点：WORK-LOG P4 遗留备忘记账 8（并入 5 旁注）**
  - [x] 9. lock 创建面 201 `headers=[]` 与 OPENAPI-31 Set-Cookie 声明差异（运行时 set 非 response model 声明，应用级既有形态）——记档注明； **落点：WORK-LOG P4 遗留备忘记账 9（非契约漂移）**
  - [x] 10. 跨页顺序断言依赖工厂微秒时间戳严格递增（同微秒并列回落 uuid 排序，理论可 flake 概率极低）——记档备忘； **落点：WORK-LOG P4 遗留备忘记账 10**
  - [x] 11. 注册表闭合测试钉 (path,method) 集合与全 GET，不钉 handler↔action 绑定——新增路由沿用"逐路径响应形状断言"惯例（现有两路径已钉）； **落点：WORK-LOG P4 遗留备忘记账 11（惯例注明）**
  - [x] 12. member_ids 值非 list 时回落 organization_ids 过滤（结果仍 ⊆ 显式批准范围无越权，仅字面语义边缘）——记档； **落点：WORK-LOG P4 遗留备忘记账 12（key 语义冻结待 DEC）**
  - [x] 13. **顺手项（Task 5 做）**：`/support/organizations` 补独立 401 audience 用例（同构路径对称）；`_p_login`/`_m_login` 与 test_support_sessions 重复夹具收敛。 **落点：13a=test_support_registry `test_m_and_p_cookies_rejected_on_s_organizations_endpoint`；13b=新建 support_fixtures.py 收敛三文件 `_p_login`/`_m_login`/`_seed_platform_role`（已改，5c8a791）**

- [x] **Step 5: 提交** `docs: T02-P4 验收记录与状态同步`

---

## 自审记录

1. **Spec 覆盖**：OPENAPI-31 七条 support 路径 → Task 2/3/4；API03 契约句（申请者不能自批/批准子集/每次重验/只读显式注册/非业务写例外）→ 裁决 1-5 + 各任务；O10/L6 → Task 1/2；SM01 S 规则 → Task 3。
2. **已锁定裁决**：见头部五条；补充——S 会话 TTL=2h 且不超 grant.expires_at（DEC11 冻结前候选值，注释声明非契约事实）；`support_user_id` FK 指向 `platform_memberships.id`（DMS"support_user_id FK"的实现口径，报告注明）；脱敏开关为服务层显式参数（注册表视图构建器携带）。
3. **类型一致性**：`approve_request/issue_support_session/SupportRoute/SUPPORT_ROUTE_REGISTRY`；`make_support_request/make_support_grant` 工厂；DTO 字段以 OPENAPI-31 schema 同名为准。
4. **已知取舍**：download/socket ticket 票证本体 T12 拟建（注册表留位注释）；grant 到期清理挂 DEC05（读侧惰性失效先行）；S WebSocket 不在本期。
5. **评审经验继承（P3 五个真雷的防复发点）**：INSERT 级回归用例必写（Task 1 显式含真实插入冒烟）；happy path 真用例（批准三步、换会话三重绑定各有落库精确断言）；计划内部矛盾以 STATES/API-CONTRACT 原文为准（子集校验与自批禁止逐字引契约）；契约字段无处落库时显式红字声明（本期设计已规避：三表列与契约字段一一对应）。

---

## 执行记录（2026-09-23）

2026-09-23 执行同步：上方 TDD 复选框按**终态**全部勾选（24 个任务步骤 + Step 4 评审记账 13 条逐条打钩留痕）——勾选代表该步产物存在且经当前全量套件验证（本地 `REQUIRE_MYSQL_TESTS=1` 全量 **383 passed**、coverage gate line=97.24%/branch=91.12%，ruff/mypy 干净，`alembic check` 对单 head `9aa6e72e7174` 零漂移，契约工件双跑幂等；GitHub CI [run 35967428891](https://github.com/BiaogeAI002/whatapp/actions/runs/35967428891) conclusion=success：backend 383 passed + 同口径 coverage gate + migration roundtrip（至 rev6）+ health/version smoke，frontend lint/typecheck/test/build 全绿），不代表逐步 RED→GREEN 过程逐条留痕：T1-T4 由并行实现者按计划实施，每任务经 spec/quality 两级评审并落整改批；Task 5 由收尾实现者完成验收矩阵（6 用例）与 13 条记账（Step 4 逐条打钩，每条标注落点）。提交链（计划落盘 4d16dca 之后）：4c26fec（T1 rev6）→ 5d1e26f（T1 评审整改：三表租户 FK+复合外键）→ f62b980（计划 grant_id 代码块勘误）→ 5774b02（FK 负例回归）→ ac152b5（T2 申请/审批 L6）→ 02d55ba（P 门改挂 platform.support.request）→ a83b1ed（计划两处勘误）→ ae0f049（scope 两列 object 注解）→ 199a98c（T3 换会话/退出）→ 578550e（换会话 201 补 Location）→ 6b6b13b（签发主体同一性）→ 4d212ec（T4 注册表白名单）→ 354b0a5（API03 补 S 只读两路径，契约两文档同改）→ 5c8a791（Task 5 验收矩阵+13 条记账）→ 本提交（文档同步）。两级评审结论摘要：T1-T6 评审发现以整改批落库（复合 FK 口径、P 权限门、自批自然人比对、scope object 注解、换会话 Location、签发主体同一性等均在上链 fix 提交）；Task 5 的 13 条记账按 Step 4 逐条落盘——文档类入 OPENAPI-31/API-CONTRACT（5c8a791），代码类入 support_fixtures 收敛与 organizations 401 用例（5c8a791），挂起与备忘类入 WORK-LOG P4 交接（L6 audit 腿挂起 + 记账 4-12 共 9 条备忘）。

与计划代码块的适配清单（实现按契约/评审调整，均已落库并经全量套件验证，非未决偏差）：

- **grant 复合外键口径**：计划 Task 1 代码块 grant_id 单列 FK 在 tenant 复合 PK 下建不起来——5d1e26f 按评审裁决改复合外键（tenant_id+grant_id），f62b980 同步勘误计划文本；`support_user_id` FK 指向 `platform_memberships.id`（自审记录 2 预告的 DMS 实现口径，已在验收落库断言钉住）；
- **P 权限门**：计划 Task 2 Step 4 原文 `platform.tenant.update` 误写——02d55ba 改挂 `platform.support.request` 种子码（104 号，发起+自查+换会话同域），a83b1ed 勘误计划文本；
- **自批判定**：计划 approve 伪代码按 `support_user_id == actor_id` 直比在两 membership 表 id 空间永不相等——a83b1ed 勘误为回 users 层按**自然人**比对，验收 `test_ac0303_self_approval_403_and_out_of_subset_422` 钉住；
- **scope 两列注解**：计划模型代码块 `Mapped[list[str]]` 与契约为 object 不符——ae0f049 改如实标对象类型，数组形状兼容归校验层（契约已声明宽容）；
- **换会话 201 形状**：计划未写 Location——578550e 补发（§1 创建面口径与批准面先例一致）；6b6b13b 补**签发主体同一性**（换会话的 P 必须是 grant 被批准人本人，与撤销同文案 403）——计划裁决 3 只列三重绑定，此为评审收紧；
- **S TTL=2h**：DEC11 冻结前候选值（代码注释已声明非契约事实），不超 grant.expires_at 由验收精确断言；
- **验收范围**：AC03.03 下载面（download/socket ticket）不在本计划（T12 拟建），ACCEPTANCE 记录标 not_run；AC02.03/AC03.02 完整/P5 不在 P4。
