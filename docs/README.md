# 产品文档中心

版本：0.3.0-draft。日期：2026-11-25。T01/T02/T03 已验收；T04-T07/T12/T14 进行中。F06.02B 入站图片/文档（M-only）已合并 main（PR #8，4b1b818），独立复审的 3 个 High 与二次复审 NEW-1 均已修复，REV-051 窄范围复审 PASS；真实 Evolution/Chrome smoke not_run，不标 connected。F11.01-A、F21 Wave-2、F19.01-A、AUD-04 已合并 main；REV-048 用于 F21.02 人工补账审核（narrow recheck PASS，PR #12 merged 9ffd8ae），F06.02B 使用 REV-051；媒体外发（T04-C，`a552fa5`）与 F06.02C 模板发送（`8a7dea3`）已在本地/mock 实现并合入 main，真实 provider `sendMedia`/`send_template`、DEC09 额度、全量门禁与远端 CI 均 `not_run`，能力保持 `unverified`；Campaign schedule/send/quota、营销发送、K 发送、群组、provider 远端删除和生产恢复仍不开放；生产规格/恢复归 OPS-001。后续契约、审核和生产门槛见[审核与批准登记](delivery/REVIEW-APPROVAL-REGISTER.md)，影响见[影响登记表](delivery/IMPACT-REGISTER.md)。

本目录将 2026-09-13 的总体方案拆成可追踪的产品、设计、契约、验收和执行文档。两组原始资料是否来自独立项目尚未证实；DEC01 已批准统一功能追踪，后续产品实现仅覆盖用户分批批准的范围，不能把来源截图的全部功能视为已批准或已实现。

接管核对基线：`origin/main = cbeba4f`；本地 `main` 已远前进（2026-11-26 核对 `ca8cd99`，此后以 `git log` 与[工作记录](WORK-LOG.md)为准）：F06.02C、债务批 A/B/C/D、G6/G7/B2-a 加固批、E5 幂等过期用例移植、D11 本人附件库与 B2-b 图片预览均已合入；收尾加固批（2026-11-26）也已合入：G9 的跨表 DDL 跳过判定改为读 `information_schema` 真实文本、重跑只补未完成的表；G6-P0 三列与 G6-P1 六列改字节精确 CHECK（值集不变，只改比较方式）；E5b 幂等回读缺陷闭合（存活幂等记录指向的资源不存在时返回 500 `INTERNAL`，不再伪装 409）；FE 同步 500 语义文案、通用失败文案与在途发送守卫；`MIGRATION-RUNBOOK`/`TASKS`/`BRANCH-ARCHIVE` 三处文档收尾；F11.01-A（含独立消息模板页、营销资格、验证后收件人预览、无媒体内容预设与 API11 并发边界）、F21 Wave-2、F19.01-A、AUD-04 与 F06.02B 均已合并 `main`（F06.02B 为 PR #8；F21.02 修复为 PR #12；F06.02B OpenAPI 契约为 PR #14）。Evolution v2.3.7 只读 probe 已确认当前 Baileys 实例不支持模板读取/发送；schedule/send/quota 继续 blocked。债务批 C 组 G1（`campaigns.status` 改 `ascii_bin`，CHECK 改 `BINARY` 字节精确比较）已合入 `main`（迁移代码 `3a83b63`）；QA 绑定 `4edc177` 定向实跑迁移/枚举 1 通过、contracts 59 通过，均 exit 0，合后 `check-fast` exit 0；campaigns 并发用例记为已知 flake FLK-1，不计入 C 通过；全量门禁与远端 CI `not_run`。REV-016–042 原 27 项债务已完成当前 GPT 技术补审，修复已合并并推送；无有效第二代理报告。见[首批报告](delivery/REV-016-024-TECHNICAL-REVIEW.md)、[后批报告](delivery/REV-025-042-TECHNICAL-REVIEW.md)与[当前进度](progress/whatapp-development-progress.md)。技术审核不等于全部产品范围或生产上线通过。

整体工作包为 3 个 done、6 个 in progress、6 个 planned；22 个功能域为 5 个当前批准范围完成、8 个部分完成、9 个 Demo/未真实接入。完整范围与剩余工作见[整体进度](progress/whatapp-development-progress.md)，本次先行推送与同步记录见[工作记录](WORK-LOG.md)。

接管后的门禁、待验证证据和存量分支处置见[接管债务台账](delivery/DEBT-LEDGER.md)。

## 阅读入口

| 顺序 | 文档 | 职责 |
| --- | --- | --- |
| 1 | [项目 README](product/README.md) | 项目是什么、当前有什么、没有什么、如何开始 |
| 2 | [功能全量清单](product/FEATURE-INVENTORY.md) | 图片/README 的功能观察、纳入/改造/条件/排除、细分需求编号 |
| 3 | [PRD](product/PRD.md) | 用户、场景、业务规则、页面要求、成功条件 |
| 4 | [待确认决策](product/DECISIONS.md) | 两套资料关系、范围、选型、外部条件、批准门槛 |
| 5 | [架构与边界](architecture/ARCHITECTURE.md) | 模块职责、依赖、权限上下文、部署边界 |
| 5.1 | [项目目录规范](architecture/PROJECT-STRUCTURE.md) | 顶层职责、领域结构、测试分层、前端 feature 组织与拆分阈值 |
| 6 | [业务及拟建代码流程](architecture/CODE-FLOWS.md) | 用户动作 -> 接口 -> 领域服务 -> 数据/任务 -> 反馈 |
| 7 | [状态机](architecture/STATES.md) | 枚举、事件、守卫、合法/非法迁移、超时、补偿 |
| 8 | [数据模型](architecture/DATA-MODEL.md) | 关系、字段、类型、租户约束、索引、生命周期 |
| 9 | [API 契约](api/API-CONTRACT.md) | 方法/路径、认证、输入/输出、错误、幂等、并发 |
| 10 | [实时与异步事件](api/EVENTS.md) | Webhook、WebSocket、事件格式、去重、重放与任务 |
| 11 | [验收标准](quality/ACCEPTANCE.md) | 正例、反例、集成、真实联调、发布证据 |
| 11.1 | [CI 与固定验收环境](quality/CI-AND-ACCEPTANCE.md) | 切片快速门禁、合并前全量、nightly 和持久外部依赖 |
| 11.2 | [测试反例清单](quality/TEST-ANTI-PATTERNS.md) | 写测试、交件、判「是否已合 main」前的 30 秒自检；9 类真实事故与可复现命令 |
| 11.3 | [NOT-RUN-UNBLOCK 13 项](quality/NOT-RUN-UNBLOCK.md) | 全量 pytest、覆盖率、备份恢复等未跑项的解除条件与可复制命令；`not_run` 不等于通过 |
| 11.4 | [业务控件行为与验收台账](quality/CONTROL-ACCEPTANCE.md) | 66 张原图可辨识业务控件的验收单位与候选替代；当前全部 `execution=not_run`、批准 `pending` |
| 11.5 | [前端覆盖率测量 2026-11-27](quality/FE-COVERAGE-20261127.md) | 仅 `vue/admin` 单端实测（lines 91.01% / branches 82.68%，517 passed）；`vue/daili`、`vue/vuedemo` 与后端整体覆盖率 `not_run`，未加 `coverage.thresholds`，**不是覆盖率门禁通过** |
| 11.6 | [测试并行（xdist）前置勘测](quality/TEST-PARALLEL-PREFLIGHT.md) | 并行化施工依据：改环境变量派生 per-worker 库、**xdist 本身不改夹具实现**（`clean_tables` 的清表名单另有一笔修复 `939ece3`，不在这句话里）、module 级条件重置与守卫断言；含 42/35/37 三个分母与「用例数+耗时」双 proof；`-n` 内存峰值 `not_run`，**本文件是改动清单，不是测试结果** |
| 11.7 | [测试断言质量审查 2026-11-27](quality/TEST-ASSERTION-AUDIT.md) | 2026-11-27 六笔 test-only 笔次的断言质量审查，总判「需补强」：全批缺 RED 证据、FE 链式 CAS 静默回归口、跨租户副作用覆盖有水分；只读 `git show`，未跑 pytest |
| 12 | [任务清单](delivery/TASKS.md) | 前置决策、工作包、依赖、完成定义、进度 |
| 12.1 | [审核与批准登记](delivery/REVIEW-APPROVAL-REGISTER.md) | GPT 技术复查、用户 DEC 批准、外部证据和生产上线门槛 |
| 12.2 | [影响登记表](delivery/IMPACT-REGISTER.md) | 已完成批次对其他功能、契约、前端、数据、观测和审核状态的影响 |
| 12.3 | [开发方向门禁](delivery/DEVELOPMENT-DIRECTION-GUARD.md) | 下一任务准入、文档权威顺序、全库审计和已废止的错误开发方向 |
| 12.4 | [分支归档表](delivery/BRANCH-ARCHIVE.md) | 删除分支/worktree 前的必填记录：tip SHA、内容去向、文件级证据与删除日期；无记录不删；同时是台账 **A 卷**（§74–§249） |
| 12.5 | [台账卷索引与写入契约](delivery/LEDGER-INDEX.md) | 台账类文档（`BRANCH-ARCHIVE.md` + `LEDGER-YYYY-MM-DD*.md`）的唯一入口：卷登记、§ 编号全局唯一规则、软 700 KB / 硬 900 KB 阈值与换卷三步；新写内容指此文件 |
| 13 | [AI 协作规则](AI-RULES.md) / [AGENTS.md](../AGENTS.md) | 阅读顺序、变更纪律、禁止猜测、证据与交接 |
| 14 | [追踪矩阵](traceability.json) | 可机读的需求 -> 证据 -> 流程/状态 -> 数据 -> API -> 验收 -> 任务映射 |
| 15 | [工作记录](WORK-LOG.md) | 本轮输出、检查结果、未完成的产品决策 |
| 16 | [业务字段与操作处理表](product/SOURCE-FIELD-DISPOSITIONS.md) | 对 66 张图的业务字段/操作逐项记录保留、改造、简化、条件和排除 |
| 17 | [逐条流程推演](quality/FLOW-WALKTHROUGHS.md) | 8 类修订对应关系及 66 条需求的正常/失败路径；不是产品测试结果 |

## 文档权责

事实证据以原始资料和[逐图核对附录](superpowers/specs/2026-09-13-whatsapp-source-audit.md)为准。产品意图以经用户批准的 PRD 和决策记录为准；DEC01/02/03/04/05/07-A/11、DEC14/15/16、DEC10 仓库部分及已登记 T 批次范围已批准，其他待定决定和生产上线门槛仍不得推定为批准。

字段类型以 DATA-MODEL 为内部数据定义，API-CONTRACT 为对外 DTO 定义；两者可以有意不同，例如数据库散列密钥而接口绝不返回散列。状态枚举由 STATES 定义，事件包由 EVENTS 定义，验收由 ACCEPTANCE 定义。发生冲突须同时修正文档，不能自动任选一个版本。

编号：`Fxx.yy` 细分需求（可以继续拆测试场景，不声称不可分），`WFxx` 流程，`SMxx` 状态组，`APIxx` 接口组，`ACxx` 验收条目，`Txx` 工作包，`DECxx` 待确认决策。同一 SM 多维状态按限定名区分，例如 SM12.job/file。旧附录 `D01-D12` 是代理商图片，旧方案 `D01-D10` 是历史决策，新文档用 DEC 避免歧义。

## 覆盖与限制

- 资料基线：2 份原始 README、66 张图片；前次逐张审阅记录保留，本轮重新核对易混淆页面及全部文本。
- 功能基线：22 个功能组、66 条细分需求；观察事实、建议规则和条件范围分列。
- 推演基线：66 条 F 各有 API/数据/状态/失败路径/AC 记录；全部 66 图另有业务字段处理行。来源覆盖不等于实现完成，条件功能不因纸面推演而变为已冻结。
- 原文档冻结轮次只交付文档；当前已有获批功能实现与验收。自有业务契约不等于供应商 API，也不保证兼容旧截图接口。
- 新实现切片同步 API Markdown、手写 OpenAPI、运行时锁和生成类型；AUD-04 已将手写 `OPENAPI-31.json` 对齐到其合并时的 203 operations / 253 schemas；F06.02B 合并后为 204 operations / 254 schemas；D1 batch2 拆出 `RecipientFilterOutput` 与 `CampaignValidationError` 后为 204 operations / 256 schemas；D11 合入后当前手写件 `docs/api/OPENAPI-31.json`：**205 operations / 262 schemas**；运行时锁 `Service/contracts/openapi.lock.json`：**205 operations / 301 schemas**（2026-11-27 以 `make check-contract-coverage` 实测），并由 `scripts/check_openapi_coverage.py` / `make check-contract-coverage` 防止再次漂移；AUD-04 的 REV-003 本地独立复审已通过并合入 PR #3；REV-003 仍按契约变更触发，PR #14 的机读增量独立签审已 PASS（范围限于附件票据响应与 `MessageView` 必填性），见[审核登记](delivery/REVIEW-APPROVAL-REGISTER.md#rev-003-openapi-一致性)。运行时 `Service/contracts/openapi.lock.json` 与生成类型是当前实现验证依据；未实现范围继续受 DOC04 门槛约束。
- 未取得用户批准、外部能力核实和相应契约细化前，不创建产品骨架或运行旧部署命令。

## 本地验收入口

- **D11 媒体选择器浏览器验收**（真实 DOM + headless Chrome；`@wa/api-client` 与 `authStore` 用 stub，不建库、不占串行锁、不需要后端）：

  ```bash
  cd vue/admin
  pnpm install --frozen-lockfile --prefer-offline   # 首次
  node media-picker-harness/run.mjs
  # 或：pnpm --filter @wa/admin test:browser:media-picker
  ```

  退出码 `0` 为全部断言通过，`1` 为有断言失败（逐条打印 `PASS/FAIL`）；需要 Node 22+ 与 Chrome/Chromium（可用 `CHROME_BIN` 指定）。详见 [harness README](../vue/admin/media-picker-harness/README.md)。该 harness 不在 CI 运行，其 `.ts` 也不在 `vue-tsc` 覆盖内，改动 stub、driver 或断言后必须真跑一次。

- **本地未跟踪目录（已忽略，勿提交）**：`.agents/`（全队 worktree 与临时证据的统一位置）与 `.ruv-swarm/`（本地工具状态库，内有 `state.sqlite`）已于 2026-11-26 进 `.gitignore`（`f86b615`），`git status` 不再列出它们；两者都不是交付物，别在提交里带上。临时证据要留在仓库内时，放已忽略的 `.agents/` 或 `Service/runtime/`（例如 `Service/runtime/docs-evidence/`）。

历史参考：[总体实施方案 V1](superpowers/plans/2026-09-13-whatsapp-platform-v1.md)。其技术栈、周期和合并建议均保留为历史候选，不升级为批准决定。

## 开发协作工具

2026-09-14 用户另外授权实施并审查第一版 Codex Hook 工具，未授权自动安装或信任。见 [Agent Quality V1](../tooling/agent-quality/README.md) 与[实施记录](superpowers/plans/2026-09-14-agent-quality-v1.md)。这是协作工具，不是产品源码或产品决策批准；产品追踪矩阵和所有 DEC/T/AC 状态保持原含义。

后续用户复审通过并授权安装：全局注册已完成，Codex 识别五个 Hook，待用户确认信任；见[安装记录](../tooling/agent-quality/INSTALLATION.md)。工具范围在第一版收口。

2026-09-15 安装并实测社区展示库 diet103/claude-code-infrastructure-showcase（本体与演示均在工作区外 `~/tools/`，默认零网络模式），起草开发期基础设施候选方案：见 [CLAUDE-INFRASTRUCTURE 候选草案](delivery/CLAUDE-INFRASTRUCTURE.md)。这是协作工具候选，不是产品源码或产品决策批准；产品追踪矩阵与所有 DEC/T/AC 状态保持原含义。获批前不向本工作区 `.claude/` 落地任何组件。
