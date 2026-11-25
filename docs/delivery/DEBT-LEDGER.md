# 接管债务台账

基线：`main@d2dfc6d`（REV-003 声明合并，2026-11-25）；`origin/main@cbeba4f`（未推送）。本表不批准产品范围，不替代审查、外部验收或发布授权。

合并事实：`main` 由 `cbeba4f` 经 `--no-ff` 合入候选 `7c1ef822`（树 `43e8451c`，与候选逐位相同），合并提交 `d2dfc6d`；分支全部保留，未推送。

## 可并行的清理组

| 组 | 当前状态与证据 | 负责人 / 开工条件 / 验收 |
| --- | --- | --- |
| A · F11 / F21 台账 | `integration/f11-wave1` 与 `fix/f21.02h1c-integration` 已无远端引用。F11 的 `dab1f19`、`ae8069c`、`8f7ef00`，F21 的 `286ca25`、`7c048e8`、`dc2c0d6` 均已入主线。REV-050 独立复评、六面真实 Chrome/MySQL 及最终主线本地全量已完成；F21 H1C 和 Wave-2 历史 CI 及组合 Chrome/MySQL 已完成，REV-048 窄审 PASS，修复由 PR #12 合入。见 [F11 复审](F11-WAVE1-GPT-REVIEW-TASK.md)、[H1C 验收](F21.02H1C-COMMANDS-TEST.md)、[Wave-2 验收](F21-WAVE2-INTEGRATION-TEST.md)和[审核登记](REVIEW-APPROVAL-REGISTER.md)。 | 架构 / QA：当前台账已校正；历史报告仍保留当时分支口径。审核、合并、组合测试、远端执行分开记录；不重开 REV-050/047/049，不把切片验收写成完整 AC。 |
| B · Actions 没有执行 | 当前 [main run 45571071653](https://github.com/BiaogeAI002/whatapp/actions/runs/45571071653) 的前后端 job 都是 0 步；GitHub 注释说明付款或支出上限阻止启动。抽查 AUD-04、PR #8/#12/#14 时，`ci-fast` 的 plan 未启动，下游跳过。历史绿色跑次仍有效，但只证明对应 SHA。 | Ops / QA：当前合并门禁按轻量口径（用户已定）：固定 SHA 的 `check-fast` + 定向契约（38 项）+ `docs-check`；全量 MySQL、双覆盖率、远端 CI 一律记 `not_run`。GitHub 状态仍记 `failure`（测试 `not_run`），恢复后对同 SHA 补跑，外部验收不被替代。 |
| C · 契约与 REV-003 | AUD-04 独立复审 PASS、PR #3 已合并；PR #14（`29cfedb`）附件票据/消息 DTO 的机读增量**独立签审 PASS**。REV-003 声明修复两批已随候选 `7c1ef822` 合入 `main@d2dfc6d`：首批 `contract/rev003-decl@f71dfa7` **独立窄审 PASS**，batch2 补齐 identity 四条 PATCH 等声明；双导出与锁一致、TS 零漂移、契约 **38/38 passed**、API Client 64 passed，覆盖 204 operations / 254 schemas。真实 MySQL 全量、远端 CI 与外部验收不在本次通过范围。见 [REV-003 证据](REVIEW-APPROVAL-REGISTER.md#rev-003-openapi-一致性)。 | Chief：合并已完成（`d2dfc6d`，未推送）；C 组剩余项见本行。租户和平台 Job retry 的 `Idempotency-Key` 在运行时均强制 16–128 位 ASCII；两份 OpenAPI schema 已声明必填与长度，ASCII 仅在描述中，未声明机读 `pattern`。此项作为开放债务，不撤销窄审 PASS、不阻断本轮合并包；下批在声明层补 `pattern` 并回归，不改运行时校验或错误码。identity 四条 PATCH（`/members`、`/organizations`、`/roles`、`/tenants`）的 `If-Match` 已闭合：四源齐全、缺 0 处，实现本就强制（缺头 428），`3c85d90`/候选补的是声明与生成类型（声明层闭合，不是业务守卫变更）；全局 428 筛查（区分可达响应漏报与共享响应多报）仍留待下批。REV-003 仍按变更触发，结构绿灯不代替语义复审。 |
| D · 真实 MySQL、覆盖率与验收 | PR #14 本地全量为 1546 passed，line 92.53% / branch 80.21%，各自过 80%，分支余量仅 0.21 个百分点。这不是当前分支重新跑出的数字。结构性 `docs-check` 不证明语义一致。REV-051 窄范围 PASS、PR #8 已合并；F06.02B 真实 Evolution 和 Chrome 仍 `not_run`，不标 connected。真实 SMTP、生产恢复及媒体孤儿字节风险未关闭。见 [媒体验收](F06.02B-INBOUND-MEDIA-TEST.md)和[生产恢复边界](T14A-LOCAL-BACKUP-RESTORE-TEST.md)。 | QA / BE / FE / Ops：先按风险梳理覆盖缺口、准备 Chrome 场景；固定候选 SHA 复跑隔离真实 MySQL，留存双覆盖率。媒体真实 smoke 等授权 `open` 实例，收集两类入站、扫描、Chrome 图片内联、文档下载及越权拒绝的脱敏证据。 |
| E · 私有运行数据 | `Service/runtime/` 无 Git 跟踪文件；里面有本机测试导出，也是本地私有文件的配置落点。根 `.gitignore` 只增加 `/Service/runtime/` 的忽略规则，磁盘数据保留。历史共享目录权限曾污染导出测试。见 [运行配置](../../Service/app/core/config.py#L49)和[历史跑测记录](../WORK-LOG.md#L1575-L1579)。 | Ops / BE：先清点挂载、进程及业务引用，给以后测试划独立 `FILES_PRIVATE_DIR`。实际清理需审批，且确认废弃数据、无活跃引用或读写进程；不使用全目录清理或纳入 Git。 |
| D3 · campaign worker 运行入口 | 代码 + 编排已合入主线：`752c40e` 给 worker 补 `main()`、`--once`、`--interval`、`--status`，`1d9e57b` 合入 t03 编排（compose `campaign-worker` 单副本 + `--status` healthcheck、`make worker-status` 状态门禁、日志上限）。`ok`、`DB 不可达`、`--once` 已复核；容器内 healthcheck 实跑与真实积压的降级态（`exit 1`）待验收，降级目前只有 BE 单测覆盖。见 [D3 验收](D3-CAMPAIGN-WORKER-RUNTIME-TEST.md)。 | Ops / QA：验收前跑 `make worker-status`（`exit 0` 但无合法 JSON 判不合格；任一降级/失败非 0）。授权窗口内起 t03 栈验证容器 healthcheck，并造一条 120 秒前 pending 作业验证降级：需先造租户行，注意 `fk_job_runs_tenant` 外键与 `lease_generation`、`version` 字段。 |

本地临时门禁应留候选 SHA、工具版本、命令、退出码、脱敏日志和工件哈希；当前合并门禁口径为 `check-fast` + 定向契约（38 项）+ `docs-check`，并核对运行时锁双导出与 TS 零漂移。全量 MySQL、双覆盖率与远端 CI 记 `not_run`；真实数据库与私有存储只在明确授权的隔离环境使用。

## 剩余远端引用：先分类，不自动合并或删除

以下七个引用在接管时不是 main 祖先；不等于七项待合入功能。

| 远端引用 / HEAD | 建议 |
| --- | --- |
| `backup/local-uncommitted-20261123-224757` / `b4159ff` | 本地未提交工作备份，保留；仅由持有人决定。 |
| `docs/f11.01b-phase0-readiness-plan` / `9691eb0` | 对照批准范围重审 readiness 文档；不据此开启 F11.01-B。 |
| `docs/f19.01a-branding-settings-plan` / `d4e18c3` | HEAD 为撤回漂移方案；与已合并 F19.01-A 对照后归档。 |
| `feat/f20.02-file-storage-usage` / `44f48c9` | 与当前批准的 F20.02 切片及证据做逐补丁对照；不默认采纳新增用量范围。 |
| `feat/f21.01f-online-members-on-main` / `82e719c` | 与 main 在线成员回归及集成修复比对，识别是否只是等价旧补丁。 |
| `integration/f11.01a` / `8fc5a95` | 不是 `integration/f11-wave1`；`git cherry` 仅列出一个不等价补丁，涉及旧锁和生成类型，不能整包覆盖主线工件。 |
| `test/f20.02-file-usage-chrome` / `3d82907` | 和用量功能分支成组核对；只保留仍适用且范围获批的证据。 |

第一轮并行：架构收口分支/复审状态；Ops 查计费并准备隔离环境；BE/FE出契约差异、架构签审；QA 先做覆盖缺口和 smoke 清单，隔离环境就绪后跑全量；FE/QA 并行准备媒体浏览器取证，待授权实例再跑真实外部路径。
