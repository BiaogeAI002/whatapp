# T02-P5 密码重置·切换租户·会话管理 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 交付 T02-P5（T02 收官相位）：密码重置全流程（O 面防枚举 + L3 一次性消费 + 改密吊销全会话）、切换租户（必须已属于目标租户）、会话列表与撤销（本人/授权管理员），补齐 API-CONTRACT §API01 剩余五行并使 T02 全相位闭环。

**Architecture:** 复用 P1 已落库的 `password_reset_tokens`（G 表，token 只存 hash、L3 原子消费）与 `auth_sessions`/`platform_sessions` 现状结构，**本计划零新表零迁移**。服务层按用例拆：`services/password_reset.py`（发起/确认）、会话管理续写 `services/sessions.py` 或旁立 `session_admin.py`（≥300 行拆分阈值，实现者定、报告申报）。路由全进 `api.py` 的 auth router（与既有 /auth/* 同组）。改密吊销口径（裁决 2）横跨两种会话表；S 会话不直写——其读侧逐请求重验 P 会话已惰性失效（P4 机制复用）。

**Tech Stack:** 同 P4：FastAPI + SQLAlchemy 2.0 sync + MySQL 8.4（`*_test`）+ 现有 alembic 链（head `9aa6e72e7174` 不动）。

**契约依据（implementer 必读）:** `docs/api/API-CONTRACT.md` §API01 五行原文（password-resets 202 固定 received=true 不回显用户/通知结果；confirm 单次消费、吊销旧会话；switch-tenant 必须已属于目标租户；sessions 列表只本人或专用管理权、不回 token；DELETE 本人/授权管理员撤销）、§1（错误表——TOKEN_EXPIRED 已有、L3 语义）、`docs/architecture/STATES.md` SM01（revoked/expired 不复活、改密→revoked）与 SM02（成员状态与切换资格）、DATA-MODEL-SPEC L3（一次性令牌原子消费）与 §3.1 password_reset_tokens 列定义、`docs/api/OPENAPI-31.json` 对应 path schema 为响应字段权威（**Step 1 先读**）。AC 对应 `docs/quality/ACCEPTANCE.md` AC01.01 行（登录/退出/旧凭据失效族）+ 各相位 not_run 中点名的 "password reset、sessions 管理" 两项。

**范围外（不做）:** 短信/OAuth 通道（DEC07/DEC13 pending——重置通知外发沿 P3/P4 先例只落 job_runs 不外发）；MFA 改绑/lost-MFA 恢复（审计后运维流程，另立）；CAPTCHA（DEC13）；P 面密码重置（契约未定义，勿自造）；`/platform-auth/sessions`（契约无此路径）。

**本计划锁定的设计裁决:**
1. **防枚举固定响应**：`POST /auth/password-resets` 无论 tenant_code/email 是否命中都返回 202 `{"received": true}`（契约明文"不返回实际用户/通知结果"）；命中才落 `password_reset_tokens` 行 + job_runs 通知作业行；令牌 TTL **候选 30 分钟**（注释声明非契约事实，DEC11/DEC05 冻结前不改）。
2. **改密吊销口径**（契约"单次消费、吊销旧会话"的落地解释，验收钉住）：confirm 成功 = L3 消费令牌 + argon2 重设密码 + **同一事务吊销该 user 名下全部 active `auth_sessions` 与 `platform_sessions`**（跨租户 M 会话一并吊销——密码是全局凭据）；S 会话不直写，读侧逐请求重验 P 会话已吊销 → 惰性失效（P4 机制）。已消费 → 409、过期 → 410 `TOKEN_EXPIRED`（P3 已有码）、未知 → 404。
3. **switch-tenant 是换上下文不是并行**：目标租户 membership **status='active'** 才可切换（invited/disabled/removed → 403 FORBIDDEN）；目标租户 archived → 403 `TENANT_DISABLED`；suspended/expired → 复用 `sessions.effective_session_mode` 产 **restricted** 会话；**创建目标租户新会话 + 同一事务撤销当前会话**（单一活动上下文，审计清晰——DEC11 冻结前注释声明该口径）；新 Cookie 覆写。防枚举口径：未加入/租户不存在**统一 403 FORBIDDEN**（不区分，报告申报）。
4. **会话列表/撤销的权限口径**：列表恒本人（不收 query 选人、**不回 token**）；撤销**本人恒可、撤销他人需 `members.update` 种子码**（契约"本人或专用管理权"——管理员语义已在 `ADMIN_PERMISSIONS`，不造新码）；撤销他人时行级校验目标会话属本租户成员（防跨租户指杀，越租户 404）；重复撤销与 P2 `logout` 同口径（rowcount≠1 → 401 `SESSION_REVOKED`）。
5. **令牌卫生**：reset token 与邀请同款——明文**不回显**（通知外发是 DEC07 通道；本轮 token 只落 hash 与 job_runs 意图行，测试取用方式由实现者申报）；L3 消费=`UPDATE ... SET consumed_at=now WHERE token_hash=? AND consumed_at IS NULL AND expires_at>now` rowcount 判定。

---

## 文件结构地图

| 文件 | 动作 | 职责 |
| --- | --- | --- |
| `Service/app/modules/identity/services/password_reset.py` | 建 | 发起（防枚举）/确认（L3+改密+吊销全会话） |
| `Service/app/modules/identity/services/sessions.py` | 改 | 换租户、列表、撤销（或旁立 session_admin.py） |
| `Service/app/modules/identity/api.py` | 改 | 5 条路由（password-resets×2、switch-tenant、sessions×2） |
| `Service/app/modules/identity/schemas.py` | 改 | ResetRequest/ConfirmRequest/SwitchTenantRequest/SessionListItemView |
| `Service/app/modules/identity/services/jobs.py` | 改 | 通知作业行（复用 complete_job，DEC07 外发缺口注释） |
| `Service/tests/**` | 建/改 | tests/integration/identity/ 下各任务测试 |

---

### Task 1: 密码重置——发起（防枚举）+ 确认（L3 + 吊销全会话）

**Files:** services/password_reset.py（新）；services/jobs.py、schemas.py、api.py；test: `tests/integration/identity/test_password_reset.py`

- [ ] **Step 1: 失败测试**（防枚举 + L3 + 吊销口径全覆盖）：
  - 发起：命中用户 → 202 `{"received": true}` + 库内 1 行 `token_hash=sha256(token)` 且**响应体不含 token**；未命中（用户不存在/租户不存在/邮箱错）→ **同码同文同形 202**（响应字节级相等断言），库内 0 行（防枚举钉死）；
  - 确认：正确 token → 204 + 密码哈希变更（argon2 verify 新密码真）+ **该 user 名下全部 active auth_sessions/platform_sessions 置 revoked**（跨租户 M 会话一并——裁决 2，落库精确断言）+ 旧 Cookie 请求 `/auth/me` 401；
  - 重放 → 409（L3 分型）；过期 → 410 `TOKEN_EXPIRED`；未知 token → 404；
  - 令牌 TTL 30 分钟生效（构造过期行 + 行为断言）；**INSERT 冒烟**（P3 教训：token_hash 64 位混合大小写回读）。

- [ ] **Step 2: 确认失败**（模块不存在）Run: 先建库 `wa_t02_p5_test`（`uv run python -c` pymysql 惯例），再 `cd Service && DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t02_p5_test' REQUIRE_MYSQL_TESTS=1 uv run pytest -q --no-cov tests/integration/identity/test_password_reset.py`

- [ ] **Step 3: 实现** `password_reset.py` 核心：

```python
RESET_TOKEN_TTL = timedelta(minutes=30)  # 候选值：DEC11/DEC05 冻结前的工程默认，非契约事实


def request_reset(tenant_code: str, email: str) -> None:
    # 防枚举：命中与否对调用方完全同形（恒 202 {"received": true}——契约明文
    # "不返回实际用户/通知结果"）；命中才落令牌行与通知作业意图行
    with db.session() as session:
        row = session.execute(
            text(
                "SELECT u.id FROM users u "
                "JOIN memberships m ON m.user_id = u.id "
                "JOIN tenants t ON t.id = m.tenant_id "
                "WHERE t.code = :code AND u.email_normalized = :email "
                "AND m.status = 'active' AND u.disabled = 0"
            ),
            {"code": tenant_code, "email": email.strip().lower()},
        ).first()
        if row is None:
            return  # 固定响应：不建行不发作业，不给存在性 oracle
        token = sec.new_session_token()
        session.execute(text("INSERT INTO password_reset_tokens ..."), {...})  # 只存 hash
        complete_job(session, ..., kind="password_reset_notice", ...)  # DEC07 外发缺口注释
        session.commit()


def confirm_reset(token: str, new_password: str) -> None:
    with db.session() as session:
        # L3 一次性消费：原子 UPDATE 判定，重放无显式锁也安全
        consumed = session.execute(
            text(
                "UPDATE password_reset_tokens SET consumed_at = :now, updated_at = :now "
                "WHERE token_hash = :h AND consumed_at IS NULL AND expires_at > :now"
            ),
            {"h": sec.token_hash(token), "now": now()},
        )
        if rowcount(consumed) != 1:
            # 分型定性：已消费 409 / 过期 410 TOKEN_EXPIRED / 未知 404（P3 邀请同款先例）
            ...
        session.execute(text("UPDATE users SET password_hash = :p ..."), ...)  # argon2
        # 裁决 2：改密=全局凭据变更——同一事务吊销该 user 全部活跃会话（跨租户 M 与 P）
        session.execute(text("UPDATE auth_sessions SET status='revoked' ... WHERE user_id = ... AND status = 'active'"), ...)
        session.execute(text("UPDATE platform_sessions SET status='revoked' ... WHERE platform_membership_id IN (...) AND status = 'active'"), ...)
        session.commit()
```

（JOIN 与列名以 DMS §3.1/模型现状为准；通知外发缺口注释指向 DEC07 与 `docs/delivery/LOGGING-GAP-REPORT.md` #8。）

- [ ] **Step 4: 路由 + DTO**：`POST /auth/password-resets`（O + `same_origin`，202 固定体）、`POST /auth/password-resets/confirm`（O + `same_origin`，204）；两请求 DTO `extra=forbid`、new_password ≤V(128)；字段以 OPENAPI-31 为准（Step 1 先核对；若 §API01 五路径在 OPENAPI-31 缺失则按"两文档同改"补口并申报）。

- [ ] **Step 5: 过测 + 提交** `feat: 密码重置——防枚举 202、L3 一次性消费、改密吊销全会话`

---

### Task 2: 切换租户——资格校验 + 换上下文（撤旧发新）

**Files:** services/sessions.py（或 session_admin.py）；api.py、schemas.py；test: `tests/integration/identity/test_switch_tenant.py`

- [ ] **Step 1: 失败测试**：已加入且 active 的目标租户 → 200 新 SessionView（tenant_code=目标）+ **新 Cookie** + **原会话 revoked**（裁决 3，落库断言）+ 旧 Cookie 401；未加入/租户不存在 → **统一 403 FORBIDDEN**（防枚举口径，裁决 3）；membership invited/disabled/removed → 403；目标租户 archived → 403 `TENANT_DISABLED`；suspended/expired → 200 且 **access_mode='restricted'**（复用 `effective_session_mode`，菜单/权限裁剪同 P1 口径）。

- [ ] **Step 2: 确认失败**

- [ ] **Step 3: 实现** `switch_tenant(...)` 校验链 = membership 状态 active（否则统一 403）→ `effective_session_mode`（archived 拒、suspended/expired 降级 restricted）→ `issue_session`（目标租户）→ 撤销当前会话（`UPDATE auth_sessions SET status='revoked' WHERE id=... AND status='active'`）**同一事务**。

- [ ] **Step 4: 路由**：`POST /auth/switch-tenant`（M + `check_csrf`）→ 200 SessionView + Set-Cookie。

- [ ] **Step 5: 过测 + 提交** `feat: 切换租户——资格校验与换上下文（撤旧发新）`

---

### Task 3: 会话列表与撤销（本人/授权管理员）

**Files:** services/sessions.py；api.py、schemas.py；test: `tests/integration/identity/test_session_admin.py`

- [ ] **Step 1: 失败测试**：`GET /auth/sessions` → 200 列表（**仅 id/status/expires_at/last_seen_at**——契约白名单，**不回 token**，键集精确断言 + token 字符串缺席断言）；`DELETE /auth/sessions/{session_id}` 本人 → 204 + 落库 revoked + 该 Cookie 401；撤销他人：持 `members.update` → 204，无该码 → 403；目标会话属其他租户成员 → 404 防枚举；重复撤销 → 401 `SESSION_REVOKED`（与 P2 logout 同口径，裁决 4）；CSRF/Origin 403 零写入。

- [ ] **Step 2: 确认失败**

- [ ] **Step 3: 实现**：`list_sessions`（本人全量含终态、稳定排序 `created_at,id`）+ `revoke_session`（单行 CAS；撤销他人行级校验目标属本租户成员，越租户 404）；他人撤销的权限判定复用 `api._require_permission`（`members.update`）。

- [ ] **Step 4: 路由 + DTO**：`GET /auth/sessions`、`DELETE /auth/sessions/{session_id}`（M + `check_csrf`）；`SessionListItemView` 四字段白名单。

- [ ] **Step 5: 过测 + 提交** `feat: 会话列表与撤销——本人/授权管理员口径`

---

### Task 4: AC01 验收 + 文档同步 + T02 收官

**Files:** test: `tests/integration/identity/test_p5_acceptance.py`；docs/quality/ACCEPTANCE.md、docs/delivery/TASKS.md、docs/WORK-LOG.md、docs/traceability.json、CLAUDE.md、本计划

- [ ] **Step 1: 验收矩阵**（断言清单以 ACCEPTANCE AC01.01 行 + API-CONTRACT §API01 五行为准）：reset 全流程（防枚举字节级相等、L3 重放 409、过期 410、改密吊销全会话含跨租户与 P 会话、S 会话连带失效）；switch 全分支（active 200 换上下文/未加入 403/archived 403/restricted 降级）；sessions 列表白名单 + 撤销五态（本人/管理员/无权 403/越租户 404/重复 401）。

- [ ] **Step 2: 全量门禁**：`REQUIRE_MYSQL_TESTS=1` 全量 + `check_coverage.py`（记录 line/branch）+ ruff + mypy + `alembic check`（head 不动零漂移）+ 契约工件双跑幂等。

- [ ] **Step 3: 推送 + CI 核实**：建 `feat/t02-p5-account-operations` 分支推送 + `python3 scripts/ci_status.py --branch feat/t02-p5-account-operations --wait`；**CI 绿前不得声称通过**。

- [ ] **Step 4: 文档同步**（**并含以下评审记账，逐条落盘**）：
  1. 兄弟令牌不失活（新请求/confirm 不吊销同 user 既有未消费令牌，可并存多个 30 分钟令牌）——随 DEC11/DEC05 冻结一并裁决；
  2. reset 端点无 429 节流（未认证写放大入口，每次命中 2 行落库）——**按 P2 登录节流（MEDIUM-1）先例在本步裁决**：补最小节流或显式登记 DEC13/复议；
  3. TTL 断言 1 秒下界窗口的理论 flake 记档（CI 实际抖动再收窄）；
  4. 时序侧信道（命中/未命中毫秒级差异）——计划架构固有，DEC11/DEC05 冻结时裁决缓解；
  5. 通知作业 initiator=system 口径已修（审计归属如实），随本步文档一并注明。
  其余同原文：ACCEPTANCE 补 T02-P5 运行记录（password reset/sessions 两项 not_run→pass，证据=run URL+数字）；**TASKS T02 行改整体 done（P1-P5 全相位）**；WORK-LOG 交接（遗留：DEC07 通知外发、reset TTL=30min 与 switch 撤旧会话口径的 DEC11 冻结、MFA 改绑/lost-MFA 另立、LOGGING-GAP-REPORT 关联项）；**traceability.json 与 CLAUDE.md 状态 token 同步至 T02 全相位收官**（两处必须同值——P3 教训：状态 token 不得三态漂移）；本计划勾选 + 文末执行记录。

- [ ] **Step 5: 提交** `docs: T02-P5 验收记录与 T02 全相位收官同步`

---

## 自审记录

1. **Spec 覆盖**：§API01 五行 → Task 1/2/3；防枚举/单次消费/吊销旧会话/必须已属于/不回 token/本人或专用管理权 → 裁决 1-5 + 各任务；SM01 revoked 不复活、SM02 切换资格、L3 → 对应任务。零新表零迁移（password_reset_tokens 已在 rev2）。
2. **评审经验继承（P2-P4 六个真雷防复发检查项）**：①FK/表结构核对（吊销 UPDATE 的 user_id/platform_membership_id 谓词与表一致）；②INSERT 冒烟必写（令牌行 + token_hash 64 位混合大小写回读）；③happy path 真用例（吊销落库精确断言、switch 撤旧发新、列表键集）；④权限码用真实种子码（`members.update` 为 rev2 种子、已在 ADMIN_PERMISSIONS）；⑤契约两文档同改（若 OPENAPI-31 缺 §API01 五路径则 Step 4 补口申报）；⑥无隐式默认值（consumed_at/status 显式赋值）；⑦防枚举统一文案（未加入 vs 租户不存在统一 403，裁决 3 已声明）。
3. **类型一致性**：`request_reset/confirm_reset/switch_tenant/list_sessions/revoke_session`；`RESET_TOKEN_TTL`；`SessionListItemView`（id/status/expires_at/last_seen_at 四键）；路由 5 条与 OPENAPI-31 同名字段。
4. **已知取舍**：reset token 明文不回显（测试取用方式实现者申报）；通知外发挂 DEC07（job_runs 意图行）；TTL 30min / switch 撤旧会话为 DEC11 冻结前候选口径（注释声明）；P 面密码重置与平台会话管理契约未定义不做。
