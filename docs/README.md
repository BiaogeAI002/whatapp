# 产品文档中心

版本：0.3.0-draft。日期：2026-11-04。T01、T02、T03 已验收；T04 的 F06.01/F06.02A、F10-A/F20.01-A/B/F20.02-A/B1/B2A/F20.03-A/B、T05 的 F08.01A/F08.02A/F08.03-A/AC08.01K、T06-A1 的 F07.02、T06-A2F 的 F09.01–F09.03、F07.01-A 管理端会话、T07 的 F10.01-A/B/C/F10.03-A/F11.01-A（含独立消息模板页、营销资格、收件人预览和无媒体内容预设）及 T12 的 F21.01-A/B/C/D/E/F、F21.02-A/B/C/D/E/F-A/G/H1C-A/H1C/I、人工 unknown 补账和 F21.03-A/B1/B2 已接入并验收，T04-T07/T12 整体仍在进行。F11.01-A 与 F21 Wave-2 位于独立集成分支，尚未合并 `main`；F07.01-B 公开访客入口/邀请仍待 T09。完整 F11.01/AC11.01 的排期、发送、报告、带媒体预设、配额、附件/media、provider 远端删除、多实例日志、生产恢复及剩余平台命令仍未完成；REV-005 容量审核已通过，生产规格和恢复门槛归 OPS-001。后续契约、审核和生产上线门槛见[审核与批准登记](delivery/REVIEW-APPROVAL-REGISTER.md)，跨功能影响见[影响登记表](delivery/IMPACT-REGISTER.md)。

本目录将 2026-09-13 的总体方案拆成可追踪的产品、设计、契约、验收和执行文档。两组原始资料是否来自独立项目尚未证实；DEC01 已批准统一功能追踪，后续产品实现仅覆盖用户分批批准的范围，不能把来源截图的全部功能视为已批准或已实现。

当前已推送文档基线：`main` / `origin/main = 722a0da`；F11.01-A（含独立消息模板页、营销资格、验证后收件人预览、无媒体内容预设与 API11 并发边界）和 F21 Wave-2 位于独立集成分支，未合并 `main`。Evolution v2.3.7 只读 probe 已确认当前 Baileys 实例不支持模板读取/发送；schedule/send/quota 继续 blocked。REV-016–042 原 27 项债务已完成当前 GPT 技术补审，修复已合并并推送；无有效第二代理报告。见[首批报告](delivery/REV-016-024-TECHNICAL-REVIEW.md)、[后批报告](delivery/REV-025-042-TECHNICAL-REVIEW.md)与[当前进度](progress/whatapp-development-progress.md)。技术审核不等于全部产品范围或生产上线通过。

整体工作包为 3 个 done、6 个 in progress、6 个 planned；22 个功能域为 5 个当前批准范围完成、8 个部分完成、9 个 Demo/未真实接入。完整范围与剩余工作见[整体进度](progress/whatapp-development-progress.md)，本次先行推送与同步记录见[工作记录](WORK-LOG.md)。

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
| 12 | [任务清单](delivery/TASKS.md) | 前置决策、工作包、依赖、完成定义、进度 |
| 12.1 | [审核与批准登记](delivery/REVIEW-APPROVAL-REGISTER.md) | GPT 技术复查、用户 DEC 批准、外部证据和生产上线门槛 |
| 12.2 | [影响登记表](delivery/IMPACT-REGISTER.md) | 已完成批次对其他功能、契约、前端、数据、观测和审核状态的影响 |
| 12.3 | [开发方向门禁](delivery/DEVELOPMENT-DIRECTION-GUARD.md) | 下一任务准入、文档权威顺序、全库审计和已废止的错误开发方向 |
| 13 | [AI 协作规则](AI-RULES.md) / [AGENTS.md](../AGENTS.md) | 阅读顺序、变更纪律、禁止猜测、证据与交接 |
| 14 | [追踪矩阵](traceability.json) | 可机读的需求 -> 证据 -> 流程/状态 -> 数据 -> API -> 验收 -> 任务映射 |
| 15 | [工作记录](WORK-LOG.md) | 本轮输出、检查结果、未完成的产品决策 |
| 16 | [业务字段与操作处理表](product/SOURCE-FIELD-DISPOSITIONS.md) | 对 66 张图的业务字段/操作逐项记录保留、改造、简化、条件和排除 |
| 17 | [逐条流程推演](quality/FLOW-WALKTHROUGHS.md) | 8 类修订对应关系及 66 条需求的正常/失败路径；不是产品测试结果 |

## 文档权责

事实证据以原始资料和[逐图核对附录](superpowers/specs/2026-09-13-whatsapp-source-audit.md)为准。产品意图以经用户批准的 PRD 和决策记录为准；DEC01/02/03/04/05/11、DEC10 仓库部分及已登记 T 批次范围已批准，其他待定决定和生产上线门槛仍不得推定为批准。

字段类型以 DATA-MODEL 为内部数据定义，API-CONTRACT 为对外 DTO 定义；两者可以有意不同，例如数据库散列密钥而接口绝不返回散列。状态枚举由 STATES 定义，事件包由 EVENTS 定义，验收由 ACCEPTANCE 定义。发生冲突须同时修正文档，不能自动任选一个版本。

编号：`Fxx.yy` 细分需求（可以继续拆测试场景，不声称不可分），`WFxx` 流程，`SMxx` 状态组，`APIxx` 接口组，`ACxx` 验收条目，`Txx` 工作包，`DECxx` 待确认决策。同一 SM 多维状态按限定名区分，例如 SM12.job/file。旧附录 `D01-D12` 是代理商图片，旧方案 `D01-D10` 是历史决策，新文档用 DEC 避免歧义。

## 覆盖与限制

- 资料基线：2 份原始 README、66 张图片；前次逐张审阅记录保留，本轮重新核对易混淆页面及全部文本。
- 功能基线：22 个功能组、66 条细分需求；观察事实、建议规则和条件范围分列。
- 推演基线：66 条 F 各有 API/数据/状态/失败路径/AC 记录；全部 66 图另有业务字段处理行。来源覆盖不等于实现完成，条件功能不因纸面推演而变为已冻结。
- 原文档冻结轮次只交付文档；当前已有获批功能实现与验收。自有业务契约不等于供应商 API，也不保证兼容旧截图接口。
- 新实现切片同步 API Markdown、手写 OpenAPI、运行时锁和生成类型；AUD-04 已将手写 `OPENAPI-31.json` 对齐当前运行时（203 operations / 253 schemas），并由 `scripts/check_openapi_coverage.py` / `make check-contract-coverage` 防止再次漂移；REV-003 独立审核仍 pending。运行时 `Service/contracts/openapi.lock.json` 与生成类型是当前实现验证依据；未实现范围继续受 DOC04 门槛约束。
- 未取得用户批准、外部能力核实和相应契约细化前，不创建产品骨架或运行旧部署命令。

历史参考：[总体实施方案 V1](superpowers/plans/2026-09-13-whatsapp-platform-v1.md)。其技术栈、周期和合并建议均保留为历史候选，不升级为批准决定。

## 开发协作工具

2026-09-14 用户另外授权实施并审查第一版 Codex Hook 工具，未授权自动安装或信任。见 [Agent Quality V1](../tooling/agent-quality/README.md) 与[实施记录](superpowers/plans/2026-09-14-agent-quality-v1.md)。这是协作工具，不是产品源码或产品决策批准；产品追踪矩阵和所有 DEC/T/AC 状态保持原含义。

后续用户复审通过并授权安装：全局注册已完成，Codex 识别五个 Hook，待用户确认信任；见[安装记录](../tooling/agent-quality/INSTALLATION.md)。工具范围在第一版收口。

2026-09-15 安装并实测社区展示库 diet103/claude-code-infrastructure-showcase（本体与演示均在工作区外 `~/tools/`，默认零网络模式），起草开发期基础设施候选方案：见 [CLAUDE-INFRASTRUCTURE 候选草案](delivery/CLAUDE-INFRASTRUCTURE.md)。这是协作工具候选，不是产品源码或产品决策批准；产品追踪矩阵与所有 DEC/T/AC 状态保持原含义。获批前不向本工作区 `.claude/` 落地任何组件。
