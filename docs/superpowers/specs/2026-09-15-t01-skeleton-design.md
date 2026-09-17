# T01 项目骨架设计规格

日期：2026-09-15。状态：设计稿（本轮 superpowers 分析产出），**尚未批准实施**。关联文档版本 0.3.0-draft；除文末"拟登记"小节外，本文不改动任何 DEC 状态。

## 1. 目标与非目标

**目标**：在文档工作区上增建"工具链 + 全局契约层"级别的健康工程骨架，落地 T01 验收出口（新环境启动/健康/三端构建；秘密/fake 生产禁用；未装工具不称通过），为 T02+ 业务工作包提供纯增量接入的底座。

**非目标**（红线）：
- 不实现任何业务 API 组（API01+ 一律不碰；DEC11 等保持 pending，T02 时逐组冻结接入）
- 不创建业务表、不写业务页面、不接 provider、不启动外部发送
- 不编写被禁功能（盗号/仿冒验证/欺骗性设备关联/凭据克隆/号码枚举/风控规避）的任何操作链、表或接口
- 不执行旧 README 部署命令（`pip install -r requirements.txt`、`python main.py` 等仅作事实证据）
- 不改动现有 `docs/`（除新增本文件）、`tooling/`、`展示/` 与治理文件

## 2. 已锁定参数（用户 2026-09-15 逐项确认）

| 参数 | 选择 | 来源 |
| --- | --- | --- |
| 分析对象 | T01 工程与工具链骨架 | 用户确认 |
| 技术路线 | FastAPI + Vue 3/NaiveUI | README.md（S1 证据底座）；构成 DEC02 方向决定 |
| 数据库 | MySQL 8 | docs 候选（DEC02 行），README.md 的 SQLite 为历史描述 |
| 骨架范围 | 工具链 + 全局契约层（无纵向切片） | 用户确认 |
| 前端 | 三端全立（admin/daili/moban-vuedemo）+ 共享包 | 用户确认；对齐 T01"三端构建"出口 |
| 方案 | 契约先行单仓：uv + openapi 锁定工件 + TS client 生成 + GitHub Actions 干净容器验收 + 本地 compose | 方案一（推荐）获胜 |

本机环境实测（2026-09-15）：Node v22.22.1、pnpm 10.29.2、Python 3.14.4、pip 25.1.1、uv 0.9.27、Docker 29.1.3 + Compose v2.40.3、内存可用约 8Gi。mysql CLI 未安装（无碍，库在容器内）。工程未使用系统解释器：uv 环境实测 CPython 3.12.12、CI 固定 3.12（见文末修订记录）。

## 3. 仓库结构（新增区域，现有文件不动）

```
whatsapp/
├── Service/                                # 后端 FastAPI（uv 管理）
│   ├── pyproject.toml + uv.lock            # fastapi/uvicorn/sqlalchemy/alembic/pymysql/pydantic-settings 锁版本
│   ├── migrations/                         # Alembic 迁移（MySQL 8 目标，空基线起步）
│   ├── app/
│   │   ├── main.py                         # create_app() 工厂
│   │   ├── core/{config,errors,logging}.py # 配置/异常封套/结构化日志
│   │   ├── contracts/                      # 全局契约层（骨架唯一有内容的业务面）
│   │   │   ├── schemas.py                  # ErrorEnvelope / Page[T] / VersionInfo / 幂等头
│   │   │   └── routes.py                   # GET /health（不依赖 DB）+ GET /version
│   │   ├── modules/                        # 业务模块占位（T02+ 接入，仅 __init__）
│   │   ├── integrations/                   # provider adapter 占位（T03+）
│   │   └── workers/                        # 异步任务占位
│   └── tests/                              # health/契约/lock 一致性测试
├── vue/
│   ├── admin/                              # Vite 7 + Vue 3.5 + TS 5.9 + NaiveUI + UnoCSS + Pinia + Router
│   ├── daili/                              # 同构
│   └── moban/vuedemo/                      # 同构（H5）
├── packages/                               # pnpm workspace 共享包
│   ├── api-client/                         # 由 openapi.lock.json 生成类型 + fetch 封装
│   ├── features/                           # 跨端状态空壳
│   └── ui/                                 # 跨端组件空壳
├── infra/compose.yml                       # MySQL 8 + Redis（预留注释）
├── .github/workflows/ci.yml                # 干净容器验收（T01"新环境"客观载体）
├── package.json + pnpm-workspace.yaml      # 根 workspace（管辖 vue/ 与 packages/）
├── Makefile                                # up / dev / check 统一入口
└── .env.example                            # 全占位，无真实 secret
```

## 4. 后端与契约数据流

- **工程基座**：uv 管依赖与虚拟环境，版本锁进 uv.lock；Python 按实现落定 3.12（uv 管理 CPython 3.12.12 / CI 3.12 / uv.lock requires-python ≥3.11），任何依赖滞后以锁定版本 + CI 实测为准，不空口声称兼容。
- **应用工厂**：`create_app(settings)` 注入配置；生产 profile 下缺必填 secret 拒绝启动（测试断言此行为）。
- **全局契约封套**：`ErrorEnvelope{code, message, details?, request_id}`；code 机器码集合 `bad_request/validation_error/not_found/conflict/forbidden/unauthenticated/rate_limited/method_not_allowed/internal`，骨架期实际可出现 `not_found`（未映射路由）、`bad_request`（未映射 4xx 兜底，406 等测试锁定）、`validation_error`（422）与 `internal`（未捕获异常），其余语义留给 T02+ 但 schema 先行锁定；message 用户可读且永不回显 secret（含分页 `Page[T]`、版本 `VersionInfo`、幂等头约定）。
- **契约锁定工件流**：FastAPI 代码优先推导 OpenAPI → 导出脚本写 `Service/contracts/openapi.lock.json` → openapi-typescript 生成 `packages/api-client` 类型 + 薄 fetch 封装（baseURL 注入、封套解包、幂等头）→ 后端测试断言运行时 OpenAPI == 锁定工件，漂移即红灯。
- **日志**：结构化 JSON，request_id 贯穿；错误可诊断、不落 secret。
- **迁移**：Alembic 对 MySQL 8，空基线起步；业务表随 T02+ 按 DOC03 逐组加入，骨架不预建。

## 5. 前端与共享包

- 三端同构骨架（README.md 证据版本族），各自：应用外壳（登录页占位 + 主布局空壳）、`.env`/`.env.prod`/`.env.test`（实现键名：`VITE_APP_TITLE` 注入 index.html 标题、`VITE_SERVICE_BASE_URL` 供 api-client baseUrl；README.md 提过的 `VITE_BASE_URL` 无消费已删）、vitest + vue-test-utils 外壳最小测试、typecheck + lint + build。
- `packages/api-client` 由契约工件生成；`packages/ui`、`packages/features` 空壳占位，三端消费共享包以证明接线健康。
- 骨架期**不写业务页面**；三端只证明构建、测试、共享包接线。

## 6. 测试与验收（对齐 T01 出口，全部真跑真记录）

| T01 验收出口 | 验证方式 |
| --- | --- |
| 新环境启动/健康 | GHA 干净容器：uv sync → MySQL 8 → 迁移 → uvicorn → curl `/health`、`/version` 200 |
| 三端构建 | 容器内 `pnpm -r build` 三端独立产物 + vitest/typecheck/lint |
| 覆盖率 | 后端 pytest 行/分支各 ≥80%（写进配置，不达标即红） |
| 秘密/fake 生产禁用 | 生产 profile 缺 secret 拒绝启动；`.env.example` 只含占位 |
| 未装工具不称通过 | CI 日志即证据；本机缺项如实记录为 not_run |

本地开发：`make up`（compose 起 MySQL）→ `make dev`（后端 + 任一前端）→ `make check`（本地全绿复现 CI 判定集）。文档纪律：本设计批准前不执行任何 `make`/安装/构建动作；落地后每个小任务按 TDD（先写失败测试并确认失败原因）推进，验证诚实。

## 7. 风险与缓解

| 风险 | 缓解 |
| --- | --- |
| Python 版本较新、依赖可能滞后（设计期评估 3.14，实现落定 3.12） | uv.lock 锁版本；CI 固定 3.12 实测，未测不称兼容 |
| openapi 生成物漂移（后端改、client 未改） | 锁定工件 + diff 校验测试，任何一侧改动必红/必更新双端 |
| GHA 在公开仓库的 CI 活动可见 | 用户已选方案一并在"方案二（无 CI）→ 改选方案一"时确认，风险接受 |
| 骨架阶段误把未冻结契约当业务功能实现 | 唯一业务面收口在 contracts/；modules/ 等为纯占位；业务 API 接入需 DEC 冻结 + DOC03/DOC04 |
| 本机与容器环境差异 | CI 干净容器为唯一通过判定；本机结果仅辅助 |

## 8. 拟登记的 DEC 影响面（待用户最终过目，本项目不自行落笔 DECISIONS.md）

- DEC02 方向 = FastAPI + Vue/NaiveUI + MySQL 8（批准人：用户；时间：2026-09-15；理由：按 README.md S1 资料路线统一产品工程方向，Java/Arco 为替代不并行）。影响的 F/WF/SM/API/AC/T：全部技术实现相关条目；对应文档版本 0.3.0-draft。
- DEC10 仓库部分：独立产品仓库 github.com/BiaogeAI002/whatapp 已建并推送（2026-09-15，初始提交 cd44bed）；品牌与素材许可部分仍 pending。
- DOC06 发布范围 = T01 骨架（待骨架实施计划批准后登记 T01 ready）。
- 保持 pending 不动：DEC01/03/04/05/06/07/08/09/11/12/13。

## 9. 后续步骤

1. 用户审阅本规格 → 2. superpowers:writing-plans 转成含精确路径/测试/命令的 TDD 小任务计划 → 3. 用户批准计划 → 4. 按小任务实施（每任务：失败测试→实现→审查→提交当前任务文件）→ 5. CI 全绿 + 验收记录 → 6. 更新 traceability.json 与 TASKS.md（T01 done 附证据）。

## 修订记录（实施后同步，2026-09-16）

- **Python 版本落定为 3.12**：本机系统解释器 3.14.4 未参与工程；实现以 uv 管理的 CPython 3.12.12、CI `python-version: 3.12`、uv.lock `requires-python >=3.11` 为准。§4 工程基座与 §7 风险表已按此改写，本机实测行保留原事实并加注。
- **三端 .env 键名收窄**：§5 实现为 `VITE_APP_TITLE`（注入 index.html 标题）与 `VITE_SERVICE_BASE_URL`（api-client baseUrl）；README.md 提过的 `VITE_BASE_URL` 无任何消费，已从三端 9 个 `.env*` 删除。
