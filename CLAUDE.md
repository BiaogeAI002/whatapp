# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 当前阶段：文档与需求阶段，无产品源码

本目录是 WhatsApp 管理平台的规格与需求工作区，产品实现状态为 `not_started`，没有任何产品代码、构建或可运行部署。

- 根 `README.md` / `README.en.md` 描述参考产品（`evolution/`：FastAPI 后端 + Vue3 管理端/代理端/H5 模板），**仅作事实证据**；本目录不存在 `evolution/`、`Service/`、`vue/`，README 中的部署命令（`pip install`、`pnpm dev` 等）**不可执行**。
- `展示/` 是事实基线：两份原始资料（S1：后台/代理商截图，S2：admin/uinapp前端截图）共 66 张图片。截图行为不等于已实现功能，菜单/空图表/加载态不是功能证据。
- 产品规格维护在 `docs/`，当前版本 `0.3.0-draft`；所有 DEC（待确认决策）状态为 `pending`，任何选型在用户批准前都是候选。

## 硬性工作边界

权威规则文件是 [AGENTS.md](AGENTS.md) 和 [docs/AI-RULES.md](docs/AI-RULES.md)，开始任务前先读。最高风险条目摘录如下，违反即视为任务失败：

1. **不得实现产品代码**，直到用户批准范围、DEC、契约与任务计划；“完善文档”不等于批准开发或选型。
2. **不得设计盗号、仿冒安全验证、欺骗性设备关联、凭据克隆、未经授权恢复、号码枚举、平台风控规避**的操作链、数据表或接口——这不是可选 feature flag。
3. **禁止猜测**：资料历史关系、账户所有权、上游平台能力、支付/费用规则；`draft` 设计假设不得写成工程事实；不存在的文件引用必须标注“拟建”。
4. **禁止**访问截图里的 IP/域名、连接个人账号、向真实联系人发消息、执行旧安装命令、生产部署。
5. **Git 边界**：本目录解析到外部父仓库；独立产品仓库获批前，不 stage/commit/初始化/改写 Git 元数据。获批后也只 `git add` 明确文件，先核对暂存区。
6. **验证诚实**：未经实际执行并检查结果，不得声称任何测试、构建、联调或部署通过；执行后列出真实结果与未运行项。
7. 保留原始资产与用户改动，不 revert；用最小化编辑，不得为方便清理父仓库或权限保护目录。

## 文档体系（docs/）

`docs/traceability.json` 是机读索引：文档路径 + 需求(F)→证据→流程(WF)→状态(SM)→数据→API→验收(AC)→任务(T) 的映射。`docs/README.md` 定义阅读顺序与文档权责：

```
product/README → FEATURE-INVENTORY → PRD → DECISIONS
→ architecture/{ARCHITECTURE, CODE-FLOWS, STATES, DATA-MODEL}
→ api/{API-CONTRACT, EVENTS} → quality/ACCEPTANCE
→ delivery/TASKS → AI-RULES → traceability.json
→ WORK-LOG → product/SOURCE-FIELD-DISPOSITIONS → quality/FLOW-WALKTHROUGHS
```

- 编号体系：`Fxx.yy` 细分需求、`WFxx` 流程、`SMxx` 状态组（多维状态用限定名，如 SM12.job/file）、`APIxx` 接口组、`ACxx` 验收条目、`Txx` 工作包、`DECxx` 待确认决策。旧附录 D01–D12（代理商图片）与旧方案 D01–D10 是历史编号，不得与 DEC 混淆。
- 事实证据以原始资料 + `superpowers/specs/2026-09-13-whatsapp-source-audit.md`（逐图核对附录）为准；产品意图以用户批准的 PRD/DEC 为准。冲突时**同时修正各文档**，不得任选其一。
- 修改业务行为时须同步更新字段、状态、错误码与验收；变更每处行为时核对 `quality/FLOW-WALKTHROUGHS.md`（66 条需求正常/失败路径）与 `product/SOURCE-FIELD-DISPOSITIONS.md`（66 张图字段级处理表）。仅检查编号/链接存在不等于契约正确。
- 任务状态：`planned / ready / in_progress / blocked / done`；`blocked` 必须写明具体前置条件，`done` 必须附验收证据。交接须包含：本次 F/T、变更文件、实际验证命令与结果、未验证的外部能力、未决 DEC、下一步。

## 工具：tooling/agent-quality（Node 协作工具，非产品代码）

纯 Node `.mjs` 实现的文档结构与内置检查工具（Codex Hook 宿主端），无外部依赖、无 package.json，不联网、不装包、不修改业务文件，也不批准任何产品决策。项目配置在根 `agent-quality.json`；`deployment/projects.candidate.json` 登记根目录与配置 SHA-256，项目配置变化后须重新复审该白名单。

本地检查（退出码：0 通过 / 1 失败 / 2 无法运行）：

```bash
node tooling/agent-quality/src/cli.mjs check --registry tooling/agent-quality/deployment/projects.candidate.json --cwd .
```

测试（行/分支覆盖率门槛各 80%）：

```bash
node --test --experimental-test-isolation=none --experimental-test-coverage \
  --test-coverage-include='tooling/agent-quality/src/*.mjs' \
  --test-coverage-lines=80 --test-coverage-branches=80 \
  tooling/agent-quality/tests/*.test.mjs
```

- 测试的 CLI 回放会启动本地 Node 子进程；沙箱管道报 `EPERM` 时须申请允许测试进程，不能把失败算通过。
- `candidate` 子命令只向 stdout 输出 JSON，不写任何全局文件：
  `node tooling/agent-quality/src/cli.mjs candidate --registry <已复审绝对路径> --state-dir <项目外私密目录>`
- 详细限制（路径穿越/符号链接拒绝、1 MiB 单文件上限、快照上限、15 秒超时等）见 `tooling/agent-quality/README.md`；胜任度与剩余限制见 `FITNESS.md`、`REVIEW.md`。

## 参考产品基线（README 所述，仅供评审参照）

README 描述的候选形态：FastAPI + SQLAlchemy + Uvicorn + Playwright 后端（默认端口 8100），Vue 3 + TypeScript + Vite + NaiveUI + UnoCSS + Pinia 的管理端与代理端，H5 演示模板；上游提供商支持 WAHA / Evolution / Baileys；功能基线 22 个功能组、66 条细分需求。这些是历史候选与事实证据，未经批准不得当作已定架构或部署指令。