# T02-P5b MFA Step-up——切换进管理员上下文的二次验证 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 落实 DEC11 子项裁决②（2026-09-26）：`switch-tenant` 切换至**管理员 membership** 时要求 MFA step-up——会话带 MFA 标记，未验证的会话须先经 step-up 端点完成 TOTP 二次验证，杜绝"非管理员登录（无 MFA）→ 切换取得管理员上下文"的绕过面。

**Architecture:** `auth_sessions` 加 `mfa_verified` 列（**rev7，autogenerate**）；`issue_session` 增 `mfa_verified` 入参（登录 MFA 路径=1、非管理员直登=0、switch 继承当前会话标记）；新增 `POST /auth/mfa/step-up`（M+CSRF，验 TOTP 后把当前会话置 verified，失败计数走既有 `throttle` scope="mfa_stepup"）；`switch_tenant` 闸：目标有效权限集 ∩ `ADMIN_PERMISSIONS` 非空 ⇒ 要求 `current.mfa_verified=1`，否则 403 固定文案指路 step-up。P 会话不加列（P2 契约"平台登录必 MFA"，天然 verified）；S 会话不在范围（非 M 面）。

**Tech Stack:** 同 P5：FastAPI + SQLAlchemy 2.0 sync + Alembic（rev7）+ MySQL 8.4（`*_test`）。

**契约依据:** `docs/api/API-CONTRACT.md` §API01（switch-tenant 行业务约束 + 新增 step-up 行——**批准计划即批准该补口，两文档同改**）、SM01（会话时长/失效族）、DEC11 裁决②（2026-09-26 WORK-LOG 记录 7af6c3f）；`docs/api/OPENAPI-31.json` 对应 schema 为字段权威。

**本计划锁定的设计裁决:**
1. **管理员语义单源**：目标 membership 是否"管理员上下文" = 其有效权限集 ∩ `security.ADMIN_PERMISSIONS` 非空（与 P1 登录必 MFA 判定、P3 权限天花板同源，不造新判定）；restricted 降级路径同样适用（进受限租户的管理员也是管理员上下文）。
2. **step-up 只升当前会话**：`POST /auth/mfa/step-up {code}` 验证 TOTP（user.mfa_secret_ref，`security.totp_verify` 同款）→ `UPDATE auth_sessions SET mfa_verified=1 WHERE id=? AND status='active'`（单行 CAS）；**失败计数走 `throttle`（scope="mfa_stepup"，5 次/15 分钟）→ 429 RATE_LIMITED+Retry-After**（P2/P5 先例）。
3. **无 MFA 绑定 → 403 FORBIDDEN 固定文案指路**（"需先绑定 MFA"）：不绕道 enrollment 流程（enrollment 是登录挑战语义，混入 step-up 会稀释两者边界）；该用户切管理员目标须先走登录 MFA/绑定路径。
4. **非管理员目标不受影响**：目标权限集 ∩ ADMIN_PERMISSIONS 为空 → 现行逻辑原样（不看 mfa_verified）；管理员直登会话（P1 必 MFA）签发时即 mfa_verified=1，无需 step-up。
5. **防枚举/统一文案**：拒绝只有一种 403 固定文案 + 指路（不细分"目标是管理员但未验证"与其他拒绝面细节）。

---

## 文件结构地图

| 文件 | 动作 | 职责 |
| --- | --- | --- |
| `Service/app/modules/identity/models.py` | 改 | AuthSession.mfa_verified |
| `Service/migrations/versions/<rev7>.py` | 建 | 列（autogenerate 保留） |
| `Service/app/modules/identity/services/sessions.py` | 改 | issue_session 增参、switch 闸、step_up_mfa |
| `Service/app/modules/identity/services/authentication.py` | 改 | 登录两路径赋 mfa_verified |
| `Service/app/modules/identity/api.py` | 改 | POST /auth/mfa/step-up |
| `Service/app/modules/identity/schemas.py` | 改 | MfaStepUpRequest |
| `Service/tests/**` | 建/改 | tests/integration/identity/test_mfa_step_up.py 等 |

---

### Task 1: rev7 + 标记赋值 + step-up 端点 + switch 闸

**Files:** models.py；migrations/versions/<rev7>；sessions.py、authentication.py、api.py、schemas.py；test: `tests/integration/identity/test_mfa_step_up.py`

- [x] **Step 1: 失败测试**（RED 全套）：
  - 列存在（inspector：`auth_sessions.mfa_verified` 非空）+ **INSERT 冒烟**（显式赋值 0/1 回读——P3 教训）；
  - 登录赋值：管理员 MFA 登录 → 会话 mfa_verified=1；非管理员直登 → 0（落库断言）；
  - switch 闸：mfa_verified=0 会话切**管理员**目标 → 403 固定文案 + **指路 step-up**（文案断言含指引）+ 零写入；同会话先 step-up 成功 → 200 换上下文（新会话 mfa_verified=1 继承）；切**非管理员**目标 → 200 不看标记；
  - step-up：正确 TOTP → 204 + 落库 mfa_verified=1；错误码 → 401 `MFA_CODE_INVALID` + throttle 计数；5 次后 429 + Retry-After；无 MFA 绑定 → 403 指路绑定；CSRF/Origin 403 零写入；
  - 并发 CAS：会话已撤销后 step-up → 401 分型（与 P2 logout 同口径）。

- [x] **Step 2: 确认失败**Run: `export DATABASE_URL=...wa_t02_p5_test`（或新建 `wa_t02_p5b_test`）后跑目标文件，Expected: 表/属性不存在的红。

- [x] **Step 3: 实现**：
  - models：`mfa_verified: Mapped[bool]`（**无隐式默认、服务层显式赋值**——P3 口径；rev7 autogenerate + `alembic check` 零漂移 + downgrade/upgrade 往返）；
  - `issue_session(..., mfa_verified: bool)` 显式落列；`authentication` 登录两路径传值（MFA 分支 True、直登 False）；`switch_tenant` 继承 `current.mfa_verified`；
  - `step_up_mfa(session_id, code)`：TOTP 验证 → 单行 CAS 置 1；节流前置（scope="mfa_stepup"，键=session_id 或 user_id，**报告申报取用**）；
  - switch 闸（裁决 1/5）：目标 perms ∩ ADMIN_PERMISSIONS 非空 且 current.mfa_verified=0 → 403 固定文案（含 step-up 指路）。

- [x] **Step 4: 路由 + DTO**：`POST /auth/mfa/step-up`（M + `check_csrf`，204；401/403/429 进 responses）；`MfaStepUpRequest{code: 6..8}`；**两文档同改**：API-CONTRACT §API01 switch 行补"管理员目标需 MFA step-up"约束 + 新增 step-up 行；OPENAPI-31 加 path/schema；工件重导幂等。

- [x] **Step 5: 过测 + 提交** `feat: MFA step-up——切换进管理员上下文二次验证（DEC11 ②）`

---

### Task 2: 验收 + 文档同步 + 收官

**Files:** test: `tests/integration/identity/test_mfa_step_up_acceptance.py`（或并入 Task 1 文件）；docs/quality/ACCEPTANCE.md、docs/delivery/TASKS.md、docs/WORK-LOG.md、本计划

- [x] **Step 1: 验收矩阵**：DEC11 ② 全链路（非管理员登录→step-up→切管理员成功；未 step-up 切管理员拒绝+指路；非管理员目标不受影响；管理员直登免 step-up；节流 429；无绑定 403）——以 ACCEPTANCE AC01.01 行 + 本计划裁决为准。

- [x] **Step 2: 全量门禁**：REQUIRE_MYSQL_TESTS=1 全量 + `check_coverage.py`（记录 line/branch）+ ruff + mypy + `alembic check`（rev7 零漂移）+ 契约工件双跑幂等。

- [x] **Step 3: 推送 + CI 核实**：建 `feat/t02-p5b-mfa-step-up` 分支推送 + `python3 scripts/ci_status.py --branch feat/t02-p5b-mfa-step-up --wait`；**CI 绿前不得声称通过**。

- [x] **Step 4: 文档同步**：ACCEPTANCE 补运行记录；WORK-LOG 交接（**DEC11 子项闭环**：裁决②已落地，其余子项不变）；本计划勾选 + 文末执行记录。T02 状态 token 不动（已 `t02_identity_p1_p5_done`）。**并含以下项**：
  - [x] 1. **DATA-MODEL 字段清单同步（必做）**：`docs/architecture/DATA-MODEL.md` 与 `DATA-MODEL-SPEC.md` 的 auth_sessions 字段行补 `mfa_verified`（Task 1 申报缺口——字段清单是文档权威）；**落点：DATA-MODEL.md auth_sessions 行（`mfa_verified:Bool!` + 备注列 DEC11 ② 说明）、DATA-MODEL-SPEC.md auth_sessions 段（`mfa_verified BOOL !`，无默认值服务层显式赋值）**；
  - [x] 2. 记账：`SessionView` 未暴露 `mfa_verified`（前端靠 403 文案指路；扩字段=契约 §2 白名单变更）——待议项登记；**落点：WORK-LOG P5b 遗留清单第 1 项（待议登记，本相位未实施）**；
  - [x] 3. 备忘：`sessions.py` 318 行临界结构契约 320 上限（issue/switch/step-up 三职责）+ `api.py` 1000 行超 800 软上限（存量债，基线 982）——均记拆分候选；**落点：WORK-LOG P5b 遗留清单第 2 项**；
  - [x] 4. **FLOW-WALKTHROUGHS 核对（必办）**：行为变更（switch 管理员闸 + step-up）须核对该文档对应条目口径（CLAUDE.md 文档同步规则）；**落点：F01.01 四列（链补 switch-tenant+step-up、数据列补 mfa_verified 继承、失败列补闸/节流/无绑定口径、验收列补 run 36310989590）+ F01.02 失败列补 step-up 无绑定指路回 enrollment 路径的边界**；
  - [x] 5. 顺手修：`tests/conftest.py` 注释 "rev6" → "rev7"（head 已推进，注释同步规则；实际行号 `_TABLES` 注释在第 20 行）；新测试 TOTP 取码换用既有安全区助手 `_totp_now`（`test_platform_acceptance.py:65` 先例，valid_window=0 跨窗理论 flake）；**落点：conftest 注释与验收矩阵 `_totp_now` 取码均随 753ea5f**；
  - [x] 6. `API-CONTRACT` step-up 行补 503 `SERVICE_UNAVAILABLE`（MFA 凭据不可用）分支——OpenAPI 已声明、契约行完整性补口。**落点：API-CONTRACT §API01 step-up 行补 "MFA 凭据不可用（密钥环解不开 envelope）→ 503 SERVICE_UNAVAILABLE"，与 OPENAPI-31 该路径已声明的 503 对齐**。

- [x] **Step 5: 提交** `docs: MFA step-up 验收记录与 DEC11 ② 闭环`

---

## 自审记录

1. **Spec 覆盖**：DEC11 ② 要求 → 裁决 1-5 + 两任务；节流 429/Retry-After、防枚举统一文案、无绑定指路 → 对应用例。
2. **评审经验继承**：INSERT 冒烟必写（P3）、happy path 落库精确断言、管理员语义单源（不造新判定）、无隐式默认值、契约两文档同改、防枚举 canonical 同形（多分支拒绝时）、**step-up 状态只作用于当前会话行、不跨会话传播**（P5 sticky HIGH-1 教训——跨上下文复用语义即泄漏）。
3. **类型一致性**：`issue_session(..., mfa_verified: bool)`、`step_up_mfa(session_id, code)`、`MfaStepUpRequest`、throttle scope 常量 `"mfa_stepup"`。
4. **已知取舍**：step-up 节流键（session_id vs user_id）实现者申报；无 MFA 绑定走 403 指路而非 enrollment（裁决 3）；P/S 会话不在范围（裁决 4 注释声明）。

---

## 执行记录（2026-09-27）

2026-09-27 执行同步：上方 TDD 复选框按**终态**全部勾选（2 任务 × 5 步 = 10 个任务步骤 + Task 2 Step 4 六项清单逐条打钩带落点）——勾选代表该步产物存在且经当前全量套件验证（本地 `REQUIRE_MYSQL_TESTS=1` 全量 **442 passed**、coverage gate line=97.44%/branch=91.87%，ruff/mypy 干净（46 source files），`alembic check` 对单 head `1d2c12068b6a` 零漂移，契约工件双跑幂等，`node tooling/agent-quality/src/cli.mjs check` passed；GitHub CI [run 36310989590](https://github.com/BiaogeAI002/whatapp/actions/runs/36310989590) conclusion=success：backend 442 passed + 同口径 coverage gate + migration roundtrip（至 rev7 `1d2c12068b6a` up→down→up）+ health/version smoke，frontend lint/typecheck/test/build 全绿），不代表逐步 RED→GREEN 过程逐条留痕：Task 1 由实现者实施（13d2913，失败测试→实现→过测，含 17 用例）；Task 2 由收官实现者完成验收矩阵（6 用例，753ea5f + 常量收敛 a43ec84）、Step 4 六项清单落盘与全量门禁（本提交）。提交链（计划落盘 b1be224 之后）：13d2913（Task 1 实现）→ 753ea5f（Task 2 验收矩阵 + conftest 注释）→ a43ec84（验收矩阵常量收敛至 Task 1 单源）→ 本提交（文档同步 + 六项清单）。

计划裁决的申报项落定：**节流键取 user_id**（自审 4）——`sessions.py` 注释与实现按 user_id 计数，同账号换会话不重置猜测预算，验收矩阵 L5 补强用例行为级钉住（5 次用尽后第二会话首试即 429）；P/S 会话不加列（裁决 4）在 `issue_session`/模型注释声明；无绑定 403 指路而非 enrollment（裁决 3）在 F01.02 失败列核对时同步写明边界。
