# T02-P3 组织·成员·角色（F02/F03）+ P 面租户管理 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 交付 T02-P3：租户组织/成员/角色/菜单/资源授权（F02/F03 的 M 面全量）+ P 面租户元数据管理与域名验证意图，含最小作业读取面（`GET /jobs/{id}`）使邀请的 202 Job 语义真实闭环。这是第一个业务域工作包。

**Architecture:** 补齐 DATA-MODEL-SPEC 已定义但未落库的两张 T 表（`resource_grants` O9 多态授权、`job_runs` SM12/L5 作业），rev5 一次迁移。服务层按 `services/<use_case>.py` 拆：`organizations.py`（防环/单根）、`members.py`（SM02 成员状态机 + authz_version 失效）、`invitations.py`（L3 原子消费一次性令牌）、`roles.py`（授权天花板：不能授出自己没有的 scope）、`tenant_admin.py`（P 面租户/域名）、`jobs.py`（作业读取）。路由按受众拆：M 面进 `api.py` 同 router，P 面进新 `platform_tenants_api.py`（复用 P Cookie/actor 守卫，import 不复制）。

**Tech Stack:** 同 P2：FastAPI + SQLAlchemy 2.0 sync + Alembic（rev5）+ MySQL 8.4（`*_test` schema）。

**契约依据（implementer 必读）:** `docs/api/API-CONTRACT.md` §API02/§API03（逐行）、§1（Idempotency-Key/If-Match/428/分页/错误表）、§2 DTO 白名单、SM02（租户/成员状态机）、SM12.job、DATA-MODEL-SPEC O2/O4/O9 与 L3/L5；`docs/api/OPENAPI-31.json` 的 API02/03 路径 schema 为响应字段权威。AC 对应 `docs/quality/ACCEPTANCE.md` 的 AC02/AC03 行（以文件现状为准）。

**范围外（不做）:** S 支持访问面（P4：support_access_* 三表与 /support-* 路由）、密码重置/切换租户/会话列表（P5）、邀请的邮件/短信通知（DEC07 pending——job_runs 只记作业不外发）、批量接口（契约未定义语义不暴露）、平台全局公告（T12）。

**本计划携带的契约补口（批准计划即批准此项）:** 邀请在契约中没有详情读取路由，但 Job DTO 要求 `resource.url` 为读取 URL。按“冲突时同时修正各文档”处理：**新增 `GET /members/invitations/{id}`（M，members.invite 权限）→ 200 邀请脱敏视图**，`resource.url` 指向它；同步改 `docs/api/API-CONTRACT.md` 与 `docs/api/OPENAPI-31.json`（两文档同改）。若不批准，Task 4 降级为登记契约缺口并空置 url。

---

## 文件结构地图

| 文件 | 动作 | 职责 |
| --- | --- | --- |
| `Service/app/modules/identity/models.py` | 改 | ResourceGrant、JobRun |
| `Service/migrations/versions/<rev5>.py` | 建 | resource_grants + job_runs（autogenerate 保留） |
| `Service/app/modules/identity/services/organizations.py` | 建 | 组织树：建/改/移动防环/停用 |
| `Service/app/modules/identity/services/members.py` | 建 | 成员列表/修改（SM02、authz_version++） |
| `Service/app/modules/identity/services/invitations.py` | 建 | 邀请发放（202 Job）/查询/L3 原子 accept |
| `Service/app/modules/identity/services/roles.py` | 建 | 角色 CRUD、授权天花板、resource_grants |
| `Service/app/modules/identity/services/tenant_admin.py` | 建 | P 面租户元数据 + 域名验证意图 |
| `Service/app/modules/identity/services/jobs.py` | 建 | job_runs 读取（GET /jobs/{id}） |
| `Service/app/modules/identity/schemas.py` | 改 | 各请求/响应 DTO（OPENAPI-31 为准） |
| `Service/app/modules/identity/api.py` | 改 | M 面 API02/03 路由 + /jobs/{id} |
| `Service/app/modules/identity/platform_tenants_api.py` | 建 | P 面租户/域名路由 |
| `Service/app/main.py` | 改 | 挂载 P 面新 router |
| `Service/tests/conftest.py` | 改 | _TABLES + 组织/成员工厂 |
| `Service/tests/**` | 建/改 | 各任务测试 |

---

### Task 1: rev5——resource_grants + job_runs 落库

**Files:** models.py；migrations/versions/<rev5>；tests/conftest.py；test: `tests/integration/identity/test_org_tables.py`

- [ ] **Step 1: 失败测试——表结构**（inspector 断言列集与 O9 无 FK）：

```python
"""rev5 表结构：resource_grants 多态无 FK（O9）、job_runs 作业行（SM12/L5）。"""

from sqlalchemy import inspect


def test_resource_grants_and_job_runs_shapes(db_engine, migrated):
    cols = {c["name"] for c in inspect(db_engine).get_columns("resource_grants")}
    assert cols == {"id", "tenant_id", "created_at", "updated_at", "version",
                    "subject_type", "subject_id", "resource_type", "resource_id",
                    "actions", "expires_at"}
    # O9：subject 多态引用不建 FK——服务层强制同租户校验
    assert not [
        fk for fk in inspect(db_engine).get_foreign_keys("resource_grants")
        if "subject_id" in fk["constrained_columns"]
    ]
    jcols = {c["name"] for c in inspect(db_engine).get_columns("job_runs")}
    assert {"kind", "resource_type", "resource_id", "initiator_type", "initiator_id",
            "status", "processed", "succeeded", "failed", "attempt",
            "lease_until", "lease_generation", "next_retry_at", "error_code",
            "expected_resource_version", "result_resource_type",
            "result_resource_id"} <= jcols
```

- [ ] **Step 2: 确认失败**（表不存在）Run: `cd Service && DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test' REQUIRE_MYSQL_TESTS=1 uv run pytest -q --no-cov tests/integration/identity/test_org_tables.py`

- [ ] **Step 3: 实现模型**（与 DATA-MODEL-SPEC §3.2/§3.4 逐列一致；mixin 顺序 `(Base, TenantIDMixin, IDMixin)` 保持复合 PK；CHECK 用 varchar 枚举）：

```python
class ResourceGrant(Base, TenantIDMixin, IDMixin):
    """资源授权（T）：subject 多态引用无原生 FK（O9），服务层强制同租户校验。"""

    __tablename__ = "resource_grants"
    subject_type: Mapped[str] = mapped_column(String(11), nullable=False)
    subject_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    actions: Mapped[str] = mapped_column(JSON(), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        CheckConstraint("subject_type in ('member','organization')",
                        name="chk_resource_grants_subject"),
        Index("ix_resource_grants_subject", "tenant_id", "subject_type", "subject_id"),
        Index("ix_resource_grants_resource", "tenant_id", "resource_type", "resource_id"),
    )


class JobRun(Base, TenantIDMixin, IDMixin):
    """作业运行行（T，SM12.job 状态机）：L5 租约 CAS 领取，结果行不许被重试覆盖。"""

    __tablename__ = "job_runs"
    kind: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    initiator_type: Mapped[str] = mapped_column(String(12), nullable=False)
    initiator_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    expected_resource_version: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True), nullable=False
    )
    result_resource_type: Mapped[str | None] = mapped_column(String(40))
    result_resource_id: Mapped[str | None] = mapped_column(UUIDBinary())
    processed: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False, default=0)
    succeeded: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False, default=0)
    failed: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="succeeded")
    attempt: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False, default=1)
    lease_until: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    lease_generation: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True), nullable=False, default=0
    )
    next_retry_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    error_code: Mapped[str | None] = mapped_column(String(80))
    __table_args__ = (
        CheckConstraint(
            "status in ('pending','running','retrying','succeeded','failed','cancelled')",
            name="chk_job_runs_status",
        ),
        CheckConstraint("initiator_type in ('member','api_key','system')",
                        name="chk_job_runs_initiator"),
        Index("ix_job_runs_tenant_status_retry", "tenant_id", "status", "next_retry_at"),
    )
```

（JSON 列类型照 `member_invitations.role_ids` 现状导入。）

- [ ] **Step 4: autogenerate rev5 + 零漂移**：`uv run alembic revision --autogenerate -m "resource_grants_job_runs"`（down_revision=9a5b6d3019aa），核对生成内容与上一致、清掉 `# ### commands ###` 桩 → `uv run alembic upgrade head && uv run alembic check`（Expected: No new upgrade operations detected）

- [ ] **Step 5: conftest**：`_TABLES` 追加 `resource_grants`、`job_runs`；补 `make_organization`/`make_membership` 工厂（照既有工厂的未知列 TypeError 守卫模式）。

- [ ] **Step 6: 过测 + 提交**：全量绿 → `git add` 对应文件 → `feat: rev5——resource_grants(O9) 与 job_runs(SM12/L5) 落库`

---

### Task 2: organizations——建/改/移动防环/停用

**Files:** services/organizations.py（新）；schemas.py/api.py；test: `tests/integration/identity/test_organizations.py`

- [ ] **Step 1: 失败测试**：建组织（首个 root parent_id 空；同父同名 409；**每租户第二个 root 409**——O2 `uq_organizations_single_root` 撞唯一键 IntegrityError 转 STATE_CONFLICT 固定文案，照 P2 教训不打 str(exc)）；PATCH（If-Match version CAS；缺 If-Match 428 PRECONDITION_REQUIRED）；**移动防环**（祖先挂到自身/后代下 → 409 STATE_CONFLICT）；disable（子组织或成员挂靠 → 409 RESOURCE_IN_USE，契约“删除已引用资源用 disable/removed/archived”）。

- [ ] **Step 2: 确认失败**

- [ ] **Step 3: 实现** `organizations.py` 防环核心：

```python
def _assert_no_cycle(session, tenant_id: str, org_id: str, new_parent_id: str | None) -> None:
    # 移动目标的父链不得包含自身：沿 parent_id 逐层上溯（树高有限、可测），
    # 撞到自身即成环；顺带发现数据侧父链自环时一并拒绝
    seen: set[str] = set()
    cursor = new_parent_id
    while cursor is not None:
        if cursor == org_id:
            raise ServiceError(STATE_CONFLICT, "组织树成环：父节点是自身或其后代", status_code=409)
        if cursor in seen:
            raise ServiceError(STATE_CONFLICT, "组织树数据异常（父链成环）", status_code=409)
        seen.add(cursor)
        parent = session.execute(
            select(Organization.parent_id).where(
                Organization.tenant_id == tenant_id, Organization.id == cursor
            )
        ).scalar_one_or_none()
        if parent is None and cursor != new_parent_id:
            raise ServiceError(RESOURCE_NOT_FOUND, "父组织不存在", status_code=404)
        cursor = parent
```

（实现细节：`new_parent_id` 本身不存在时按 404；root 创建由 O2 生成列 + 唯一键兜底，服务层预检给友好文案、IntegrityError 兜底转 409。）

- [ ] **Step 4: 路由**（api.py）：`GET/POST /organizations`、`PATCH /organizations/{id}`（If-Match）、`POST /organizations/{id}/disable`；DTO 按 OPENAPI-31 Organization schema（id/name/parent_id/kind/enabled/version）。写请求经 `check_csrf`（M+CSRF，与既有 /auth 写端点同源守卫）。

- [ ] **Step 5: 过测 + 提交** `feat: 组织树——建/改/防环移动/被引用停用拒绝`

---

### Task 3: members——列表/修改/SM02 状态机

**Files:** services/members.py（新）；schemas.py/api.py；test: `tests/integration/identity/test_members.py`

- [ ] **Step 1: 失败测试**：GET /members 游标分页（Member DTO 白名单）；PATCH /members/{id}（display_name/organization_id/status/role_ids + If-Match）；**SM02 迁移表**：invited→active 仅经 accept；active⇄disabled 显式操作；任何→removed 幂等（对 removed 再 patch → 409 STATE_CONFLICT）；**改权即掉线**：status/role_ids 变更 → `authz_version+1`，该成员旧会话下一次 `/auth/me` 401（P2 读侧已有版本比对，此任务钉住写侧）。

- [ ] **Step 2: 确认失败**

- [ ] **Step 3: 实现** `members.py` 状态机核心：

```python
_SM02_ALLOWED = {
    "invited": {"removed"},  # 正文笔误修正（2026-09-23 裁决）：invited→active 的唯一合法边是
    # Task 4 的 POST /invitations/accept（SM02 明文"接受有效邀请转 active"），PATCH 不得激活
    "active": {"disabled", "removed"},
    "disabled": {"active", "removed"},
    "removed": set(),  # 终态：不复活，历史 actor 记录保留（SM02）
}
```

单条 CAS：`UPDATE memberships SET ..., authz_version=authz_version+1, version=version+1 WHERE tenant_id=? AND id=? AND version=:expected`（rowcount!=1 → VERSION_CONFLICT 409；仅 display_name 变更不递增 authz_version）。

- [ ] **Step 4: 路由**：`GET /members`（limit/cursor，契约 §1 分页）、`PATCH /members/{id}`。

- [ ] **Step 5: 过测 + 提交** `feat: 成员列表/修改——SM02 状态机与改权即掉线`

---

### Task 4: invitations——202 Job 发放 + L3 原子 accept

**Files:** services/invitations.py、services/jobs.py（新）；schemas.py/api.py；docs/api/API-CONTRACT.md + OPENAPI-31.json（契约补口）；test: `tests/integration/identity/test_invitations.py`

- [ ] **Step 1: 失败测试**：POST /members/invitations（M+CSRF+Idempotency-Key）→ 202 Job（`resource={type:"invitation",id,url:"/api/v1/members/invitations/{id}"}`、`status_url:"/api/v1/jobs/{id}"`；job_runs 同事务 status=succeeded）；GET /members/invitations/{id} 脱敏视图；POST /invitations/accept（O）：**新身份可设密码**（建 user+membership+绑角色 → 201 Member）；**已存在 user 出现 password 字段 → 422 VALIDATION_FAILED**（防管理员邀请覆盖全局密码——契约明文）；重放 accept → 409（L3 rowcount=0）；过期 → 410 TOKEN_EXPIRED；role_ids 跨租户 → 422；invitation token 明文只在 202 响应一次，库内存 sha256（O4）。

- [ ] **Step 2: 确认失败**

- [ ] **Step 3: 实现** `invitations.py` 核心：

```python
def create_invitation(session, tenant_id, actor_id, payload) -> dict:
    # 角色同租户校验必须在插入前：跨租户 role_id 一旦落库，accept 时的授予就是越权
    role_ids = sorted(set(payload["role_ids"]))
    found = session.execute(
        select(func.count()).select_from(Role).where(
            Role.tenant_id == tenant_id, Role.id.in_(role_ids)
        )
    ).scalar_one()
    if found != len(role_ids):
        raise ServiceError(VALIDATION_FAILED, "role_ids 含非本租户角色", status_code=422)
    token = sec.new_session_token()
    inv_id = str(uuid4())
    # INSERT member_invitations（token_hash=sec.token_hash(token)，O4 全局唯一）……
    job = complete_job(  # 同事务：同步完成的工作直接落 succeeded 作业行（不做假 worker）
        session, tenant_id, actor_id, kind="member_invitation",
        resource_type="invitation", resource_id=inv_id,
    )
    return {"job": job, "invitation_token": token}


def accept_invitation(session, token: str, login_name: str, password: str | None) -> dict:
    # L3 一次性消费：原子 UPDATE 判定，重放无显式锁也安全
    consumed = session.execute(
        text(
            "UPDATE member_invitations SET consumed_at=:now, updated_at=:now "
            "WHERE token_hash=:h AND consumed_at IS NULL AND expires_at>:now"
        ),
        {"h": sec.token_hash(token), "now": now()},
    )
    if rowcount(consumed) != 1:
        # 已消费 409 与过期 410 分开报（契约 §1 TOKEN_EXPIRED）：先查行定性再抛
        ...
```

`jobs.py`：`complete_job(...)` 落 job_runs 行（processed=succeeded=1、status='succeeded'、result_resource 可空）；`get_job(session, tenant_id, job_id)` 按契约 Job DTO 拼装（id 始终 job_id）。

- [ ] **Step 4: 契约补口两文档同改**：API-CONTRACT API02 段补 `GET /members/invitations/{id}` 行；OPENAPI-31 加该 path + InvitationView schema（email_masked 等脱敏字段）；重导 lock + `pnpm --filter @wa/api-client run generate` 零漂移。

- [ ] **Step 5: 过测 + 提交** `feat: 成员邀请——202 Job 发放、L3 原子 accept、契约补口`

---

### Task 5: roles/permissions/menus + resource-grants

**Files:** services/roles.py（新）；schemas.py/api.py；test: `tests/integration/identity/test_roles.py`

- [ ] **Step 1: 失败测试**：GET/POST /roles、GET/PATCH /roles/{id}（If-Match）；**授权天花板**（把调用者没有的 permission_code 赋进角色 → 403 FORBIDDEN，details 列出越权码）；GET /permissions、/menus（restricted 会话按 `RESTRICTED_ALLOWED_PERMISSIONS` 裁剪——复用 P2 `repository.session_view` 的裁剪口径不复制）；POST /resource-grants（subject/resource 均须落本租户——O9 补偿校验，越租户/不存在统一 404 防枚举）；DELETE /resource-grants/{id} → 204。

- [ ] **Step 2: 确认失败**

- [ ] **Step 3: 实现** `roles.py` 天花板核心：

```python
def assert_grantable(actor_permissions: set[str], requested: set[str]) -> None:
    # 授权天花板：角色只能装下操作者自己持有的权限——否则低权管理员可自提权
    overflow = requested - actor_permissions
    if overflow:
        raise ServiceError(
            FORBIDDEN, "不能授予自己没有的权限", status_code=403,
            details=[{"field": "permission_codes", "reason": code} for code in sorted(overflow)],
        )
```

- [ ] **Step 4: 路由**（字段以 OPENAPI-31 为准）+ **过测 + 提交** `feat: 角色/权限/菜单与资源授权——授权天花板与 O9 同租户校验`

---

### Task 6: P 面租户管理 + 域名

**Files:** services/tenant_admin.py、platform_tenants_api.py（新）；schemas.py/main.py；test: `tests/integration/identity/test_platform_tenants.py`

- [ ] **Step 1: 失败测试**：P 面 GET/POST `/tenants`（CreateTenant → 201 Tenant；M Cookie 打 P 端点 401；无 `platform.tenant.create` 权限 403）；GET/PATCH `/tenants/{tenant_id}`（If-Match；PATCH 仅 name/timezone/expires_at/status/plan_id——多余字段 422）；POST `/tenants/{tenant_id}/domains` {host} → 201 验证意图（**不立即生效、不探测用户 URL**——响应给 DNS TXT 目标值；verify 端点本轮只落 job_runs 意图行，真实 DNS 核验属 DEC04/DEC07 边界外，代码注释标"拟建"）；M GET `/domains` 本租户域名脱敏列表。

- [ ] **Step 2: 确认失败**

- [ ] **Step 3: 实现**：P 面路由从 `platform_api` import `_actor`/Cookie 守卫（单源）；`tenant_admin.py` 按字段白名单 CAS 更新 + version 递增。

- [ ] **Step 4: 过测 + 提交** `feat: P 面租户元数据与域名验证意图`

---

### Task 7: AC02/AC03 验收矩阵 + 契约工件 + 文档同步

**Files:** test: `tests/integration/identity/test_org_acceptance.py`；docs/quality/ACCEPTANCE.md、docs/delivery/TASKS.md、docs/WORK-LOG.md、本计划

- [ ] **Step 1: 验收矩阵**（断言清单以 ACCEPTANCE.md 的 AC02/AC03 行为准）：组织建树+防环+单根兜底、SM02 全迁移与改权即掉线（旧会话 `/auth/me` 401）、邀请全流程（发放→accept 新用户→重放 409→过期 410→跨租户角色拒绝→已存在 user 拒改密）、授权天花板、resource-grants 越租户 404、P 面租户 CRUD + M/P 凭据互斥、`GET /jobs/{id}` 返回真实 Job。

- [ ] **Step 2: 全量门禁**：REQUIRE_MYSQL_TESTS=1 全量 + `uv run python scripts/check_coverage.py coverage.json`（记录 line/branch）+ ruff + mypy + `alembic check` 零漂移 + 契约工件双跑幂等（`uv run python scripts/export_openapi.py` + `pnpm --filter @wa/api-client run generate` 后 `git diff --exit-code`）。

- [ ] **Step 3: 推送 + CI 核实**：推 `feat/t02-p3-org-members-roles` + `python3 scripts/ci_status.py --branch feat/t02-p3-org-members-roles` 记录 run URL；**CI 绿前不得声称通过**。

- [ ] **Step 4: 文档同步**：ACCEPTANCE 加 AC02/AC03 运行记录（证据=run URL+数字）；TASKS T02 行改 "P3 done（日期）"；WORK-LOG 交接（含遗留：P4/P5、DEC07 通知外发缺口、域名真实核验拟建项）；本计划勾选 + 文末执行记录（风格照 P2 计划文末段）。**并含以下评审记账的规格修正**（逐条落盘）：
  1. `docs/architecture/DATA-MODEL-SPEC.md:147` 与 `docs/architecture/DATA-MODEL.md:174` 的 `attempt` 默认值记号 0→1（首轮作业即 attempt 1，与实现及 SM12 语义一致）；
  2. DATA-MODEL-SPEC resource_grants 的索引措辞"ix 生效范围"与 DATA-MODEL"grant 失效索引"对齐为实际落库的 subject/resource 两索引（授权校验按主体/资源查行后应用侧验 expires）；
  3. `identity/README.md` 表数 20→22、`tests/README.md` 工厂清单补 make_organization/make_membership；
  4. OPENAPI-31 列表类 GET（organizations/members 等）补声明 `limit`/`cursor` 分页 query 参数（§1 契约本就要求，机读契约漏声明——Task 2 已按 §1 实现游标分页）；
  5. §1"游标签名"与实现取舍的澄清：当前以"锚点行须仍属本租户否则 400"实现租户绑定（安全等价已评审），无 HMAC 签名——记录该取舍或后续补签名；
  6. OPENAPI-31 `POST /organizations` 补声明 404（父组织不存在实测返回 404，文档漏项）；
  7. `disable` 无 If-Match 与 §1"可变对象更新需 If-Match"总则的张力澄清（docs 路径级未声明；实现以 rowcount CAS 兜竞态）；
  8. 遗留备忘：并发双节点互指移动可在两次 CAS 之间持久化真环（逐层上溯算法固有 TOCTOU）——后续可加租户级锁，不属本计划缺陷；
  9. `PatchMemberRequest.contact_phone` 未入白名单（契约要求加密存储但无批准加密方案，DEC 未决）——待 DEC 收口后补；`contact_phone_masked` 响应侧同理缺席；
  10. 复核备忘（Task 5 落 resource_grants 时）：成员 organization_id 变更不递增 authz_version 的取舍——组织继承授权面落地时复核是否需要纳入失效触发；
  11. `members.py` display_name>80 服务层防御分支与 `fk_member_roles_role` 并发删角色兜底分支的对称补测（LOW，随后续顺手）；
  12. `repository.created_at_cursor_page` 无 Protocol 约束、服务层不限 clamp limit（路由已 clamp 1..100）——KISS 可接受，备忘；
  13. 文档命名差异：OPENAPI-31 用 `/members/{id}`、实现/lock 用 `{member_id}`（organizations 同模式）——URL 实际相同，仅变量名，随备忘 4 一并澄清。

- [ ] **Step 5: 提交** `docs: T02-P3 验收记录与状态同步`

---

## 自审记录

1. **Spec 覆盖**：API02/03 全部 16 契约路径 + 契约补口 1 条（邀请详情 GET）→ Task 2-6；SM02 → Task 3；O2/O4/O9、L3/L5 → Task 1/4/5；Job DTO 语义 → Task 1/4；If-Match/428、分页、Idempotency-Key（发放）→ 各路由任务。
2. **已锁定裁决**：邀请发放落 job_runs 同事务 succeeded 行（同步工作保持契约形状，不做假 worker）；已存在 user 不许凭邀请改密码；授权天花板=操作者权限集；防环逐层上溯（树高有限、可测）；IntegrityError 一律转固定文案 409 不打 str(exc)（P2 教训）。
3. **类型一致性**：`_assert_no_cycle/assert_grantable`；`create_invitation/accept_invitation/complete_job/get_job`；`patch_member`（CAS expected_version）；`_SM02_ALLOWED` 迁移表；DTO 字段以 OPENAPI-31 schema 同名为准。
4. **契约补口待批**：`GET /members/invitations/{id}` 是唯一新增契约面（批准计划即视为批准，两文档同改）。
5. **已知取舍**：CreateTenant 的 `plan_id` 只透传存储不校验存在性（套餐域 T11 未建，登记 DEC09 关联）；域名 verify 只建意图与 Job 行，真实 DNS 核验不猜测上游能力（DEC04/DEC07 边界外，注释标"拟建"）；邀请通知外发缺口挂 DEC07。
