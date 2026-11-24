# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目性质与当前阶段

本目录是 WhatsApp 管理平台的规格工作区，同时是已获批的产品仓库（`github.com/BiaogeAI002/whatapp`，DEC10 仓库部分）。它不是参考产品的副本：`展示/`、根 `README.md` / `README.en.md` 与 `evolution/` 只作事实证据或历史候选，其中的部署命令、上游提供商说法和截图行为都不能当作本仓库已实现能力。

- 已验收：T01 骨架（2026-09-16）、T02 身份 P1-P5 + P5b MFA step-up（2026-09-27）、T03 F05 连接域。
- 进行中：T04（会话/消息/联系人/文件）、T05（开发者 API）、T06（客服/话术/关键词）、T07（导入导出）、T12（日志/任务/隐私/文件运维）、T14（本地备份恢复）。
- 未开始：T08-T11、T13、T15。
- 状态权威是 `docs/delivery/TASKS.md` 与 `docs/WORK-LOG.md`（含每个切片的验收证据和 CI run URL）；`docs/README.md` 给阅读顺序；`docs/traceability.json` 是可机读映射，其 `product_implementation_status` 字段可能滞后，不能单独当作进度证据。
- 已批准决策：DEC01/02/03/04/05/DEC07-A/DEC10（仓库部分）/DEC11/DEC14/DEC15/DEC16；DEC06、DEC08、DEC09、DEC12、DEC13 与 DEC07 其余渠道仍 pending（批准记录见 `docs/product/DECISIONS.md` 文末）。未批准的选型、字段、费用规则不得写成工程事实。
- 规格版本 `0.3.0-draft`，编号体系：`Fxx.yy` 需求、`WFxx` 流程、`SMxx` 状态、`APIxx` 接口、`ACxx` 验收、`Txx` 工作包、`DECxx` 决策。旧 D01-D12（代理商图片）与旧 D01-D10（历史方案）不是 DEC。

## 硬性工作边界

权威规则是 [AGENTS.md](AGENTS.md) 与 [docs/AI-RULES.md](docs/AI-RULES.md)，开始任务前先读。以下条目违反即视为任务失败：

1. **范围闸门**：不得实现未获用户批准的 T/F 范围、DEC 选型、契约或任务计划；“完善文档”不等于批准开发或选型。维护已验收范围和用户明确要求的回归修复是允许的。
2. **安全红线**：不得设计或实现盗号、仿冒安全验证、欺骗性设备关联、凭据克隆、未经授权恢复、号码枚举、平台风控规避的操作链、数据表或接口——这不是可选 feature flag。
3. **禁止猜测**：资料历史关系、账户所有权、上游平台能力、支付/费用规则、法定保留期都不得猜；`draft` 设计假设不得写成工程事实；不存在的文件引用必须标注“拟建”。上游能力以 DEC04 已核实范围和真实 smoke 证据为准，WAHA/Baileys 未实现，不得当作已具备。
4. **外部操作**：禁止访问截图里的 IP/域名、连接个人账号、向真实联系人发消息、执行旧安装命令、生产部署。
5. **Git 边界**：只 `git add` 明确文件，提交前核对暂存区；不 commit 用户未提交的改动，不 force push 覆盖历史。主检区与工作树并存时按 `superpowers:using-git-worktrees` 纪律，同步主线前先保全未提交改动（路径限定 stash + 备份，勿裸 `git stash`）。
6. **验证诚实**：未经实际执行并检查结果，不得声称任何测试、构建、联调、CI 或部署通过；执行后列出真实结果与未运行项。CI 结论必须以 `make ci-status`（或等价 Actions 页面证据）核实。
7. **保留资产**：不 revert 用户改动，保留原始资产与截图；用最小化编辑，不得为方便清理父仓库或权限保护目录。
8. **文档同步**：改业务行为必须同步 F/SM/错误码/数据/API/AC 与 `docs/traceability.json`；并核对 `docs/quality/FLOW-WALKTHROUGHS.md`（66 条正常/失败路径）和 `docs/product/SOURCE-FIELD-DISPOSITIONS.md`（66 图字段级处理）。仅编号/链接存在不代表契约正确。

## 工程命令

### 环境与数据库

```bash
make up                    # MySQL 8.4（infra/compose.yml，root/root，开发库 wa_skeleton）
make down
# 集成测试必须使用以 _test 结尾的独立 schema（make check-db 会断言）
docker compose -f infra/compose.yml exec mysql mysql -uroot -proot \
  -e "CREATE DATABASE IF NOT EXISTS wa_local_test"
export DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test'
```

### 后端（`Service/`，Python 3.11+，uv）

```bash
cd Service
uv sync --locked
uv run pytest --no-cov tests/unit            # 无库快跑；依赖 MySQL 的用例会 skip
REQUIRE_MYSQL_TESTS=1 uv run pytest -q   # 全量（pytest 默认带 coverage；DATABASE_URL 已在上面 export）
uv run pytest --no-cov tests/unit/identity/test_identity_security.py   # 单文件
uv run pytest --no-cov tests/unit/identity/test_identity_security.py::<test_name>  # 单个用例
uv run pytest --no-cov tests/integration/identity   # 单领域（需 _test 库）
uv run ruff check app tests scripts
uv run mypy app
uv run alembic upgrade head                   # 需 DATABASE_URL 指向真实 MySQL
cd ..                                         # 以下 Makefile 目标在仓库根执行
make dev-backend                              # http://127.0.0.1:8100
```

- 覆盖率门禁是**行、分支各自 ≥80%**（`scripts/check_coverage.py` 独立判定，不接受合并均值）。
- 未设置 `DATABASE_URL` 时集成用例自动 skip，不能算“测试通过”；`REQUIRE_MYSQL_TESTS=1` 时缺库直接 fail。
- `make check-db`（仓库根）执行 `_test` schema 断言 → Alembic up/down/up（降级基线 `91fc1cc2c8c1`）→ 全量 pytest + coverage → Ruff + mypy；需先 export `DATABASE_URL`。
- 迁移：新增模型必须在 `Service/migrations/env.py` import 注册进 `Base.metadata`，同步 `models.py`、`DATA-MODEL-SPEC` 和 `Service/tests/conftest.py` 的 `_TABLES` 清库清单；迁移脚本只增不改。
- 后台 worker 各自有 CLI 入口，例如 `uv run python -m app.workers.connection_worker --once`（或 `--interval N`）；本地常驻编排用 `make t03-up`（`infra/t03/compose.yml`，含 backend 与多个 worker）。

### 前端（pnpm 10.29.2 workspace）

```bash
pnpm install --frozen-lockfile
pnpm --filter @wa/admin dev        # 5173（管理端，M/P 面）
pnpm --filter @wa/daili dev        # 5174（代理端）
pnpm --filter @wa/vuedemo dev      # 5175（公开 H5 模板演示）
pnpm -r run lint
pnpm -r run typecheck
pnpm -r test
pnpm -r run build
pnpm --filter @wa/admin exec vitest run tests/LoginView.test.ts   # 前端单测
```

### 契约、全量校验与 CI

```bash
make export-contract
pnpm --filter @wa/api-client run generate
git diff --exit-code packages/api-client/src/generated   # 必须无漂移

make check          # = make check-db + 前端 lint/typecheck/test/build（需已 export DATABASE_URL）
make ci-status      # 查询 GitHub Actions 最新 run；私有仓库需 gh auth login 或 GITHUB_TOKEN
python3 scripts/ci_status.py --wait
```

CI frontend job 还会额外执行 `generate` 与 `git diff --exit-code`；`make check` 不包含这两步，契约变更后要单独跑。CI backend job 使用 GitHub service container（`wa_t02_identity_test`），与本地 compose 实例隔离。CI 教训：测试步骤不注入业务 env（会被 pydantic-settings 读进测试进程破坏隔离）；pnpm 版本只由根 `packageManager` 单源驱动；smoke 轮询用 `|| sleep` 固定节奏，循环耗尽后由独立断言判失败。

## 架构大图

### 后端：模块化单体（`Service/app`）

- 入口 `app.main:create_app` 是工厂；业务路由统一挂 `/api/v1`，`/health`、`/version` 在 `app/contracts/` 且不依赖数据库。`app/core/` 只放横切设施：配置 fail-closed、统一异常封套与错误码、`UUIDBinary`、JSON 日志、request_id。
- 成功封套 `{data, trace_id}`；列表加 `page{limit, next_cursor}`；错误封套 `{error:{code,message,details}, trace_id}`。`trace_id` 与 `X-Request-ID` 同源。`API_VERSION` 只在 `app/contracts/schemas.py` 定义一处。
- 领域模块按需使用 `modules/<domain>/{api,schemas,models,service}.py`，跨用例数据访问可加 `repository.py`，用例实现放 `services/<use_case>.py`；`api.py` 只做 HTTP/Cookie/Origin/CSRF/封套，`service.py` 只是稳定 facade（≤120 行）。单文件超 300 行或含 3 个以上独立用例必须拆分；不得跨领域直接查私有表。
- 身份是三个物理隔离的面：M（`wa_session`）、P（`wa_platform_session`）、S（`wa_support_session`，从 P 的租户 grant 派生只读会话）。三面 Cookie、CSRF、audience 互不识别；`authz_version` 失配即会话失效。管理员（命中 `ADMIN_PERMISSIONS`）登录必返 202 MFA 挑战；P 面始终需要 MFA。租户 `suspended/expired` 时管理员只能拿 `restricted` 会话。
- 数据：SQLAlchemy 2 + Alembic + MySQL 8.4；UUID 用 `BINARY(16)`（`UUIDBinary`），租户表把 `tenant_id` 放进复合主键。测试不 `create_all`，而是对真实 MySQL 跑迁移。
- 异步：租户任务在 `job_runs`，平台任务在全局 `platform_job_runs`；worker 用租约 + generation 围栏领取，处理前重查最新状态与权限。外部结果未知（超时/5xx/408/429/无效响应）进入 unknown/reconciliation，不盲目重发；入站事件先持久化 Inbox 再应答，下游至少一次 + 幂等键去重。
- 外部集成集中在 `app/integrations/`：`providers/` 是 provider adapter（Evolution 首发，WAHA 备选但未实现），`dns/` 是域名验证解析；adapter 只做规范化，不选择租户、不改权限/计费，不记录 secret 或原始 payload。
- 契约链单源：Pydantic DTO → 运行时 OpenAPI → `scripts/export_openapi.py` → `Service/contracts/openapi.lock.json` → `openapi-typescript` → `packages/api-client/src/generated/`。任何 DTO/路由变更必须一次提交内重导出并重新生成，漂移即违约。
- 日志是白名单 JSON：只记录受控字段、路由模板和 request_id；不记录请求/响应正文、认证头、Cookie、数据库参数、异常消息或源码行。

### 前端：三端 + 三个共享包（`vue/`、`packages/`）

- `vue/admin` 是唯一完整实现的应用（M/P 管理面）；`vue/daili` 与 `vue/moban/vuedemo` 目前是外壳。三端同栈 Vue 3 + TS + Vite + NaiveUI + UnoCSS + Pinia。
- admin 的页面由 `features/workspace/catalog.ts` 的 `pages` 定义，`app/router/index.ts` 把 `kind` 映射到 `features/workspace/views/*`；新增页面必须同时登记 catalog、视图映射和 `apiIntegrationRegistry.ts` 的接入状态。页面只能用 `connected` 的后端能力；`demo-only` 页面不得伪造 API 成功。
- 所有后端访问经 `@wa/api-client`，应用内禁止裸 `fetch`。客户端统一 `credentials: 'include'`、`X-Request-ID`、按作用域取 CSRF（tenant/platform/support）、`If-Match: "<version>"`、`Idempotency-Key`；错误只经 `ApiError`（含 `code/status/details/traceId/retryAfterSeconds`）。`generated/` 只能生成，不能手改。
- 认证状态按面拆成 `authStore`、`platformAuthStore`、`supportAuthStore`；路由守卫只判断当前面的会话。Vite dev 的 `x-wa-origin-host` 只为 loopback 保留浏览器 Origin，生产忽略，不能当授权凭据。
- 共享边界：`packages/ui` 放无权限语义的组件，`packages/features` 放两端以上一致的领域逻辑，`packages/api-client` 只做传输与生成类型。

## 测试分层与验收

- 后端 `tests/unit/` 不连库，覆盖纯规则、fail-closed 与结构合同；`tests/integration/` 必须用真实 MySQL `_test` schema，覆盖迁移、事务、FK、隔离与 HTTP 闭环。新领域两边都要建同名目录。
- 前端用 vitest（每个应用/包各自配置）。浏览器验收脚本在根 `scripts/`（`*_browser_acceptance.py`、`*_acceptance_seed.py`），产出 `docs/delivery/artifacts/<slice>/acceptance-result.json` 与截图哈希；这些是验收证据，不是普通单测，也不能连接真实联系人。
- 声称完成前必须跑对应门禁并把真实命令、结果、覆盖率、未运行项写进 `docs/WORK-LOG.md`；`done` 必须有 AC 证据。

## 文档体系（`docs/`）

阅读顺序与权责见 `docs/README.md`：

```text
product/README → FEATURE-INVENTORY → PRD → DECISIONS
→ architecture/{ARCHITECTURE, PROJECT-STRUCTURE, CODE-FLOWS, STATES, DATA-MODEL, DATA-MODEL-SPEC}
→ api/{API-CONTRACT, OPENAPI-31, EVENTS} → quality/ACCEPTANCE
→ delivery/{TASKS, REVIEW-APPROVAL-REGISTER, IMPACT-REGISTER}
→ docs/AI-RULES → docs/traceability.json
→ docs/WORK-LOG → product/SOURCE-FIELD-DISPOSITIONS → quality/FLOW-WALKTHROUGHS
```

事实证据以原始资料 + `superpowers/specs/2026-09-13-whatsapp-source-audit.md`（逐图核对附录）为准；产品意图以用户批准的 PRD/DEC 为准。冲突时同时修正各文档，不得任选其一。任务状态 `planned / ready / in_progress / blocked / done`；`blocked` 写具体前置条件，`done` 附验收证据。交接包含：本次 F/T、变更文件、实际验证命令与结果、未验证外部能力、未决 DEC、下一步。

## 工具：tooling/agent-quality（协作工具，非产品代码）

纯 Node `.mjs` 实现的文档结构与内置检查工具，无外部依赖、无 package.json，不联网、不装包、不修改业务文件，也不批准任何产品决策。项目配置在根 `agent-quality.json`；`deployment/projects.candidate.json` 登记根目录与配置 SHA-256，配置变化后须重新复审白名单。

```bash
node tooling/agent-quality/src/cli.mjs check --registry tooling/agent-quality/deployment/projects.candidate.json --cwd .
node --test --experimental-test-isolation=none --experimental-test-coverage \
  --test-coverage-include='tooling/agent-quality/src/*.mjs' \
  --test-coverage-lines=80 --test-coverage-branches=80 \
  tooling/agent-quality/tests/*.test.mjs
node tooling/agent-quality/src/cli.mjs candidate --registry <已复审绝对路径> --state-dir <项目外私密目录>
```

测试的 CLI 回放会启动本地 Node 子进程；沙箱管道报 `EPERM` 时须申请允许测试进程，不能把失败算通过。`candidate` 只向 stdout 输出 JSON，不写全局文件。路径穿越/符号链接拒绝、1 MiB 单文件上限、快照上限、15 秒超时等限制见 `tooling/agent-quality/README.md`、`FITNESS.md`、`REVIEW.md`。

## 参考产品基线（仅供评审）

根 README 描述的候选形态（FastAPI + SQLAlchemy + Uvicorn，Vue 3 + TS + Vite + NaiveUI + UnoCSS + Pinia，WAHA/Evolution/Baileys，22 功能组 66 条细分需求）是历史参考证据。DEC02 已批准 FastAPI + Vue/NaiveUI + MySQL 8 路线并已落地；DEC04 已批准 Evolution 内核首发；README 其余描述和旧部署命令不是实施依据。
