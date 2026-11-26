# 接管债务台账

基线：`main@d2dfc6d`（REV-003 声明合并）；债务收口 `main@933ea5c`（D1a/D2–D8 落地）；D1 全闭合在 `main@44da6a1`；D3 硬化与验收证据到 `main@b787bfc`；T04-C T1–T5 到 `8e2b68f`（包 A 第 2 阶段 pass）；前端时间线到 `main@c454a8d`（第 3 阶段 pass，2026-11-25）；D9 闭合在 `main@a552fa5`（2026-11-25）；`origin/main@cbeba4f`（未推送）。本表不批准产品范围，不替代审查、外部验收或发布授权。

合并事实：`main` 由 `cbeba4f` 经 `--no-ff` 合入候选 `7c1ef822`（树 `43e8451c`，与候选逐位相同），合并提交 `d2dfc6d`；分支全部保留，未推送。

## 可并行的清理组

| 组 | 当前状态与证据 | 负责人 / 开工条件 / 验收 |
| --- | --- | --- |
| A · F11 / F21 台账 | `integration/f11-wave1` 与 `fix/f21.02h1c-integration` 已无远端引用。F11 的 `dab1f19`、`ae8069c`、`8f7ef00`，F21 的 `286ca25`、`7c048e8`、`dc2c0d6` 均已入主线。REV-050 独立复评、六面真实 Chrome/MySQL 及最终主线本地全量已完成；F21 H1C 和 Wave-2 历史 CI 及组合 Chrome/MySQL 已完成，REV-048 窄审 PASS，修复由 PR #12 合入。见 [F11 复审](F11-WAVE1-GPT-REVIEW-TASK.md)、[H1C 验收](F21.02H1C-COMMANDS-TEST.md)、[Wave-2 验收](F21-WAVE2-INTEGRATION-TEST.md)和[审核登记](REVIEW-APPROVAL-REGISTER.md)。 | 架构 / QA：当前台账已校正；历史报告仍保留当时分支口径。审核、合并、组合测试、远端执行分开记录；不重开 REV-050/047/049，不把切片验收写成完整 AC。 |
| B · Actions 没有执行 | 当前 [main run 45571071653](https://github.com/BiaogeAI002/whatapp/actions/runs/45571071653) 的前后端 job 都是 0 步；GitHub 注释说明付款或支出上限阻止启动。抽查 AUD-04、PR #8/#12/#14 时，`ci-fast` 的 plan 未启动，下游跳过。历史绿色跑次仍有效，但只证明对应 SHA。 | Ops / QA：当前合并门禁按轻量口径（用户已定）：固定 SHA 的 `check-fast` + 定向契约（T3 后 53 项；D1 全闭合时点 50 项；batch2 时点 45 项；合并候选时点 38 项；**动 schema/生成物/路由声明的提交另须跑 `tests/integration/contracts` 并给计数**）+ `docs-check`；全量 MySQL、双覆盖率、远端 CI 一律记 `not_run`。GitHub 状态仍记 `failure`（测试 `not_run`），恢复后对同 SHA 补跑，外部验收不被替代。 |
| C · 契约与 REV-003 | AUD-04 独立复审 PASS、PR #3 已合并；PR #14（`29cfedb`）附件票据/消息 DTO 的机读增量**独立签审 PASS**。REV-003 声明修复两批已随候选 `7c1ef822` 合入 `main@d2dfc6d`：首批 `contract/rev003-decl@f71dfa7` **独立窄审 PASS**，batch2 补齐 identity 四条 PATCH 等声明；双导出与锁一致、TS 零漂移、候选时点契约 **38/38 passed**、API Client 64 passed，覆盖 204 operations / 254 schemas（D1 batch2 拆出 `RecipientFilterOutput` 与 `CampaignValidationError` 后为 204/256；T04-C T3 增加 `SendMediaMessageRequest` 后当前为 204/257）。真实 MySQL 全量、远端 CI 与外部验收不在本次通过范围。见 [REV-003 证据](REVIEW-APPROVAL-REGISTER.md#rev-003-openapi-一致性)。 | Chief：合并已完成（`d2dfc6d`，未推送）；C 组剩余项见本行。租户和平台 Job retry 的 `Idempotency-Key` 在运行时均强制 16–128 位 ASCII；两份 OpenAPI schema 已声明必填与长度，ASCII 仅在描述中，未声明机读 `pattern`。此项作为开放债务，不撤销窄审 PASS、不阻断本轮合并包；下批在声明层补 `pattern` 并回归，不改运行时校验或错误码。identity 四条 PATCH（`/members`、`/organizations`、`/roles`、`/tenants`）的 `If-Match` 已闭合：四源齐全、缺 0 处，实现本就强制（缺头 428），`3c85d90`/候选补的是声明与生成类型（声明层闭合，不是业务守卫变更）；全局 428 筛查（区分可达响应漏报与共享响应多报）仍留待下批。REV-003 仍按变更触发，结构绿灯不代替语义复审。 |
| D · 真实 MySQL、覆盖率与验收 | PR #14 本地全量为 1546 passed，line 92.53% / branch 80.21%，各自过 80%，分支余量仅 0.21 个百分点。这不是当前分支重新跑出的数字。结构性 `docs-check` 不证明语义一致。REV-051 窄范围 PASS、PR #8 已合并；F06.02B 真实 Evolution 和 Chrome 仍 `not_run`，不标 connected。真实 SMTP、生产恢复及媒体孤儿字节风险未关闭。见 [媒体验收](F06.02B-INBOUND-MEDIA-TEST.md)和[生产恢复边界](T14A-LOCAL-BACKUP-RESTORE-TEST.md)。 | QA / BE / FE / Ops：先按风险梳理覆盖缺口、准备 Chrome 场景；固定候选 SHA 复跑隔离真实 MySQL，留存双覆盖率。媒体真实 smoke 等授权 `open` 实例，收集两类入站、扫描、Chrome 图片内联、文档下载及越权拒绝的脱敏证据。 |
| E · 私有运行数据 | `Service/runtime/` 无 Git 跟踪文件；里面有本机测试导出，也是本地私有文件的配置落点。根 `.gitignore` 只增加 `/Service/runtime/` 的忽略规则，磁盘数据保留。历史共享目录权限曾污染导出测试。见 [运行配置](../../Service/app/core/config.py#L49)和[历史跑测记录](../WORK-LOG.md#L1575-L1579)。 | Ops / BE：先清点挂载、进程及业务引用，给以后测试划独立 `FILES_PRIVATE_DIR`。实际清理需审批，且确认废弃数据、无活跃引用或读写进程；不使用全目录清理或纳入 Git。 |

本地临时门禁应留候选 SHA、工具版本、命令、退出码、脱敏日志和工件哈希；当前合并门禁口径为 `check-fast` + 定向契约（T04-C T3 后 53 项；D1 全闭合时点 50 项；batch2 时点 45 项；合并候选时点 38 项）+ `docs-check`，并核对运行时锁双导出与 TS 零漂移。全量 MySQL、双覆盖率与远端 CI 记 `not_run`；真实数据库与私有存储只在明确授权的隔离环境使用。

**合并前必跑契约目录（流程修正）**：动 schema / lock / 生成物 / 路由声明（含 operationId）的提交，合并前必须**单独**跑 `cd Service && uv run pytest tests/integration/contracts -q --no-cov` 并在合并说明里给计数。原因：`check-fast` 不包含该目录（只跑 unit + scripts + 前端），曾出现「check-fast 全绿、但 `test_openapi_matches_lock` 在 main 上是红的」——T1 改了运行时 DTO 却没重导出 lock，漂移一路溜进 main；`13c8b45` 上实测 `test_openapi_lock.py::test_openapi_matches_lock` **1 failed / 49 passed**（重导出修复后 `c69c96b` **53 passed / exit 0**；两处均由本表 2026-11-25 复跑确认）。

## 债务项 D1–D8 收口清单

> 编号 D1–D8 来自 F11/F21 OCR triage 的根因归并，与上表 A–E 清理组字母无关。下列测试数字均为对应提交上实际执行的结果；全量 MySQL、双覆盖率与远端 CI 仍 `not_run`。21 项历史 OCR 意见继续挂账，不随本清单销账。

| 项 | 做了什么 | 合入提交 | 证据（命令 / 数字） | 剩余边界 |
| --- | --- | --- | --- | --- |
| D1a · 契约声明（prose + 声明层） | F11 campaign 运行时约束写进契约：§5 binding 形状改为 point-path source + 可选 fallback；`VariableBinding.source` 锚定 pattern；recipient filter 补 `not` 子句与 tag 1–40 字符边界；PATCH `minProperties:1` 与六个基础字段 not-null。无运行时行为变化，生成 TS 逐字不变。 | `9c68528`（分支持有 `592d5c8`、`77afe34`） | `schema.d.ts` sha256 `9c001a29…` 与用 openapi-typescript 7.13.0 从该 lock 重生成逐位一致（两次独立复核）；新增 `tests/integration/contracts/test_d1_declarations.py`。 | 声明层闭合，不是业务守卫变更；`VariableBinding.source` 永不枚举（含动态 `recipient.variables.<safe_key>`）。 |
| D1 batch2 · 非破坏半（errors 结构化 + filter 具名化） | `CampaignValidationView.errors` 由 `list[dict]` 收为闭合 `CampaignValidationError`（`code: str`、`contact_id: UUID`、`variables: list[str]`、`additionalProperties: false`）；`RecipientFilter-Output` 改为命名三键组件 `RecipientFilterOutput`；锁重导出、手写 OpenAPI 对齐、TS 重生成，运行时 payload 未变。 | `79a03b1`（合并 `5215ba5`） | 运行时导出 == lock 逐字节（sha256 `53e39f74…`）；lock→TS 零漂移（`8b93751a…`）；契约 45 passed；campaigns + content_presets 43 passed；该时点 `check_openapi_coverage` 204 operations / 256 schemas；`docs-check` 266 路径 0 错误。 | 组件改名与 strict `additionalProperties` 的风险见「已知缺口与破坏性变更」G2、G1。 |
| D1 · 手写 client 类型对齐 | `@wa/api-client` 手写 campaign 类型与锁对齐：`errors` 改 `CampaignValidationError[]`、新增 `RecipientFilterOutput` 供响应侧使用、`VariableBinding.fallback` 改 `string` 或 `null`；保留两处刻意收窄（`source` 字面量联合、`PatchCampaignRequest` 拒绝显式 null）；生成文件未动。 | `adcc2aa`（合并 `89dcc8d`） | api-client `tsc --noEmit` 与 vue/admin `vue-tsc --noEmit` 均 exit 0（workspace 从该 worktree 解析包，traceResolution 已核）；无调用点破损。 | 破坏收窄的客户端侧在 `44da6a1`（下一行）。 |
| D1b · 类型收窄（破坏半）已闭合 | `CampaignView.status` 由 `string` 收为 SM06 冻结的 8 值 enum（draft/validating/scheduled/running/paused/completed/cancelled/failed；`pending` 属 JobRun，不入集合）；`CampaignValidationError.code` 只发布校验实际产出的两个码（CONSENT_MISSING、VARIABLE_MISSING）；锁与手写 OpenAPI 逐字节相同，`schema.d.ts` 重生成。 | `44da6a1`（合并 `2a4b988`、`a5d491b`；内容提交 `7eafde3`、`a5d491b`） | 契约 50 passed；campaigns 集成 44 passed（隔离库 `wa_d1b_breaking_test`，跑完已删）；该时点 `check_openapi_coverage` 204 operations / 256 schemas；ruff/mypy 干净；api-client `tsc --noEmit`、vue/admin `vue-tsc --noEmit` exit 0，`client.test.ts` 65 passed、`CampaignView.test.ts` 14 passed。 | 生成类型 string→union，仓外客户端 breaking；`campaigns.status` 列 collation 缺口见 G1。 |
| D2 · 契约状态码缺口 | `POST /campaigns/{id}/validate` 与 `POST /message-templates/sync`（**无 `{id}`**）的「新建 202 / 重放 200」运行时已返回但 lock 未声明；现 lock 已声明两个 operation 的 200/202。 | 声明已合（随 REV-003 批次入 `d2dfc6d`，lock 含 200/202） | **已销账（测试QA 实测，exit 0）**：`campaigns/{id}/validate` 首次 202 → 同键重放 200、同一个非空 Job；`message-templates/sync` 首次 202 → 同键重放 200、同一个非空 Job。证据 `evidence/d2-930654c.20261125T134306Z/`（`summary.json`、`junit.xml`、`pytest.log`、`exit-code=0`；另有 `d2-main-e55fdbc.20261125T134334Z/` 对照组）；专用库已删（`schema_dropped_utc` 记录）、无残留 pytest。回执 SHA `930654c`；`main` 上对应实现为 `44da6a1`（D1 破坏批 `2a4b988`）。 | 无；真实 MySQL 全量、双覆盖率、远端 CI 仍 `not_run`。 |
| D3 · campaign worker 运行入口 | **已闭合**：出厂入口缺陷由 `5aafa14` 修复——新增 `app/models_registry.py` 作为 `Base.metadata` 完整注册的唯一清单，`app/workers/__init__.py` 导入它（`python -m` 入口自动注册），`migrations/env.py` 改用同一清单；worker 注册表 **47→83**，与 `app.main` 对齐。QA 用出厂入口 `python -m app.workers.campaign_worker --once` 对真实 pending 作业重签：子进程 **exit 0**、作业 **succeeded**、`tests/integration/campaigns/test_worker_entry_process.py` **2 passed**；守卫 `tests/unit/workers/test_model_registry.py` 子进程对比表集合，少一张即红（RED 先失败 1 条）。 | 代码：入口 `752c40e`、编排 `1d9e57b`、硬化 `6a86a77`/`6b8f7a7`/`c107a4d`/`b56fc1e`/`daf7b09`/`b9e4591`、修复 `5aafa14`（合 `4beacea`）、T4/T5 链 `8e2b68f`。 | 出厂入口重签：`--once` exit 0、作业 succeeded、`test_worker_entry_process.py` 2 passed；守卫与回归：`tests/unit/workers` 28 passed、`tests/integration/campaigns` 50 passed（含真子进程用例）。诊断证据一并归档：SIGKILL 后 `--status` exit 1、`expired_leases=1`；10k 联系人 **85.4s** 墙钟作业，运行中三次 `--status` exit 0、`expired_leases=0`（早前来自诊断包装器，现已由出厂入口重签补上）。 | `docker compose` 托管 healthcheck 仍 `not_run`（环境限制 E1）；`tmp/d3h` 无独有内容。 |
| D4 · 幂等过期不检查 | campaign.create 命中过期记录按未命中处理（删过期行后执行），唯一键冲突回读重试一次；删除限定完整复合主键 `(tenant_id, id)`，不会误删同 id 的其他租户记录。 | `99591a0`（分支持有 `6ca331f`） | 新增 4 用例（过期重放不复用、+5s 边界仍重放、并发过期收敛、同 id 跨租户存活）；RED 先失败（`assert other_count == 1` 得 0）后 GREEN；`tests/integration/campaigns/test_f11_01a_api.py` 30 passed，exit 0。 | 本提交只覆盖 campaign.create；其余模块的过期语义由下一条统一收口。 |
| 第 4 步 · 统一幂等过期（`24d5b0d`） | campaign、keyword、template 三模块的四处调用点（campaign.create/validate、keyword_rule.create、message_template.sync）各自实现的幂等查询合并到共享 `developer/idempotency.py`：三处都按 `expires_at` 判过期，不再「修一处漏两处」；过期行按完整主键删除、hash 不匹配 409；并发 rotate 保留 `current=True` 加锁读。 | `65ab5b6`（分支持有 `24d5b0d`） | 临时库（建/迁移/删）在合并树上 campaigns + keywords + keyword 边界 + developer api keys = 64 passed，exit 0。 | 明确不动：outbound `client_message_id` + `intent_hash` 24h 去重、访客消息、provider-event inbox、job-retry 单子任务规则；其余模块见 D4b。 |
| D4b · 幂等覆盖面（挂账） | 未动：privacy、quick_replies、announcements、dictionaries、exports 等仍各自保留幂等查询实现。D4 收口时按范围排除，非缺陷。 | 无 | 未实施，无执行证据。 | 等决定是否下一轮统一到共享语义；若做，不改外部行为并补定向回归。 |
| D5 · 夹具安全与隔离证据 | 验收夹具不再把登录材料写到可预测路径：随机目录 0700、文件 0600、独立进程可读、30 分钟后拒绝并清理、JSON 证据只留允许的计数与错误码；补对象级隔离用例与在线成员契约用例（envelope、权限、`private,no-store`）。 | `80389e4`（分支持有 `75dbf40`） | 临时库（建/迁移/删）上：隔离用例 1 passed；`tests/integration/campaigns/test_f11_01a_api.py` 31 passed；`scripts/tests/test_f11_01a_fixture_safety.py` 7 passed。 | 真实 Chrome/MySQL 组合与真实外部实例仍 `not_run`。 |
| D6 · 签名配置必填 | `signing_secret` 不再回退固定开发值：缺密钥即报错，campaign 校验路径映射为 503 而非用可预测密钥签名；测试与 CI 统一注入密钥；文档写明 API、worker、迁移须共享同一稳定显式密钥，轮换会使旧密文不可解密且无自动迁移。 | `e88e355`，补丁 `aee6ac5` | `env -u SECRET_KEY` 模拟干净 CI：22 unit + 383 unit + 61 integration，全 exit 0（该提交上）。`aee6ac5` 先复现 `1 failed`（cwd 带 `.env` 时），改后在 `Service/`（有 `.env`）、仓库根、shell 泄漏 `SECRET_KEY` 三种条件下均绿。 | 不提供密钥轮换的自动迁移；旧密文需先迁移。 |
| D7 · 死代码与冗余常量 | 删三处零调用符号：campaigns cursor 编解码（含 `_VERSION`、`_fingerprint`，预览 cursor 保留）、`validation._TOKEN_TTL`（service.py 实际使用的 15 分钟 TTL 未动）、`scripts/f11_01a_browser_acceptance.py::_now_iso`。 | `e69bea9`（分支持有 `b002f12`） | `pytest tests/unit` 382 passed exit 0；`tests/unit/campaigns` 6 passed；ruff 与 mypy 在改动文件上干净。 | 无（覆盖 F11-01/07/11）。 |
| D8 · 在线成员前端集成 | F21-05 先复现后修复：demo 模式不再渲染上一身份的真实缓存，切换会话/demo 模式重置适配器缓存，在线卡片只在已授权 API 模式渲染；F21-04 子读取失败归一化并有独立提示；F21-02 最近活动按本地时间显示（原串留 `title`）；F21-01/03 复用 `queryString` 与 `_envelope` helper。 | `f2e2dd8`（基线 `1b8921f`） | F21-05 两个用例修复前红、修复后绿；MembersView 9 passed、OrganizationApiAdapter 8 passed、client 65 passed，全 exit 0。 | 切身份后清缓存，但需重新进在线卡才重拉，不自动刷新；改不改是单独决定。 |
| D9 · 文本路径重放顺序（已闭合） | 原缺陷：文本 `enqueue_text_message` 先查连接/联系人、后查幂等，**联系人 block 后重放文本返回 409「联系人已停止接收消息」**、**连接 degraded 后重放返回 409「连接当前不可发送」**，均不返原消息（媒体路径已重放优先）。修复：顺序改为 会话 404 → 依据 404 → **幂等重放（含同 key 不同内容冲突检查）** → 外部收件人 → 连接 → 联系人 → 额度 → 入队；`recipient` 改用 `conversation.external_chat_id or ""` 后再算 intent hash，存量消息 hash 不变。 | `88759c7`（分支 `fix/d9-text-replay-order`，2 文件：`outbound.py` +25/−19、新增 `tests/integration/conversations/test_text_replay_order.py` 162 行），合 `a552fa5`。 | 三条用例：block 后重放返原消息 **202**、degraded 后重放返原消息 **202**、同 key 不同内容仍 **409 `STATE_CONFLICT`「不同发送内容」**；三条都断言 outbound 行 1、`bucket.reserved` 1、`QuotaReservation` 1 条（不重复预留）。Chief 复核（`main@a552fa5`）：`check-fast` exit 0、后端 unit **439 passed**、契约 **53 passed**、`check_openapi_coverage` **204/257**（D9 不动 lock/生成物）、前端 6 包全过（admin 372）。 | 无；文本/媒体两条路径重放语义一致。 |
| D10 · `MessageView` 无 `error_code`（新） | 失败气泡只能读 `status`，拿不到原因码；四个 `MEDIA_*` 文案目前只覆盖发送接口的同步 409/422。补字段属契约变更（schema→lock→手写→TS 四源），本切片按「`MessageView` 零字段变更」冻结，故未做。 | FE 实测（`feat/t04c-conv-timeline-fe@f7018aa`，合 `c454a8d`）；`MessageView` 定义无 `error_code`，只有 `status`。 | **待开工（需契约变更批准）**：补可空 `error_code`（长度上限，闭集或放开由 Arch 定）→ 四源重导出 + 前端气泡按码取文案；或维持「仅同步错误显示原因码」。 | 补字段必须跑 `tests/integration/contracts` 并给计数（合并前必跑规则）；与 D11 一起排或单开一轮。 |
| D11 · 无 `message_attachment` 文件列表端点（新） | `GET /files` 明确排除该用途、`purpose=message_attachment` 直接 400；选择器只能列本次编辑器上传且扫描完成的文件，刷新即清空，无法浏览历史媒体。要持久选择器需开会话/媒体专用列表端点。 | FE 实测；`Service/app/modules/files/service.py` 的列表查询用 `FileRecord.purpose != 'message_attachment'` 过滤（2 处），故无任何通用列表可取。 | **待开工（需范围批准）**：设计 M 端媒体专用列表（租户隔离、权限、分页、只返 ready）+ 越权/分页用例；**不改通用 `/files` 语义**。 | 新端点属产品范围，需 Chief/Arch 批准；不阻塞当前时间线实现。 |

## 已知缺口与破坏性变更（不阻塞本次合入）

| 项 | 现象 | 影响 | 处置 | 证据 / 位置 |
| --- | --- | --- | --- | --- |
| G1 · `campaigns.status` 未显式 collation | 列定义为 `sa.String(length=12)`，CHECK `status in ('draft','validating',...)` 与库默认排序规则 `utf8mb4_0900_ai_ci` 比较；该规则大小写不敏感，`'DRAFT'` 能通过 CHECK，而读接口枚举只接受小写。 | 绕过 ORM 写入大写状态会成功落库，随后读接口响应校验 500（Pydantic enum 不匹配）。正常 ORM/接口路径只写小写，故不阻塞本次合入。另：`CampaignValidationError.code` 收窄为两个码后，若库中存在未知 code，响应序列化会失败（500）；当前无用例覆盖这类存量脏数据。 | follow-up：列改 `ascii_bin`（或等价大小写敏感 collation）并做存量值归一化；改之前不要手写 SQL 改状态。 | `Service/migrations/versions/f1101a2c4d6e_f1101a_template_campaign_validation.py`（CHECK 在 165 行附近）；`CampaignView.status` 枚举见 lock。 |
| G2 · lock 组件改名 breaking | `RecipientFilter-Input` → `RecipientFilter`、`RecipientFilter-Output` → `RecipientFilterOutput`（形状不变）；两者拆分是手写 OpenAPI 从 254 增至 256 schemas 的原因（T3 后为 257）。 | 仓内前端用手写类型，无编译影响；仓外硬编码组件名的 SDK/生成器会断。 | 作为已知破坏性变更随本次记录；若将来有仓外 SDK，按版本化发布与迁移说明处理（与 D1b 的 SDK 通道一并决定）。 | `79a03b1`、`44da6a1` 锁重导出；`docs/api/OPENAPI-31.json`；`scripts/check_openapi_coverage.py` 输出 204/256。 |
| G3 · 发送 operationId 改名 breaking | T04-C T3 把 `send_conversation_text_*` 改为 `send_conversation_message_*`（行为未变，仅声明名）。 | 仓内调用用手写 client，不受影响；**仓外按 `operations[...]` 键引用的生成客户端需要改名**，否则 KeyError/类型缺失。 | 作为已知破坏性变更随本次记录；若发布仓外 SDK，按版本说明给出改名映射。 | `Service/contracts/openapi.lock.json`（`send_conversation_message_api_v1_conversations__id__messages_post`）；`c69c96b`。 |
| G4 · `files` 迁移 downgrade 不可逆 | `23da8a5dc250`（T04-C T1）允许 `message_attachment` 行的 `created_by` 非空；`downgrade` 加回旧 CHECK 时，若库里已有这类行会失败。 | 回滚前必须先处理已有出站媒体行（改回 NULL 或删除），否则 `alembic downgrade` 报约束错误；**设计取舍，不是缺陷**，已写进迁移 docstring 与合并说明。 | 回滚流程加前置检查：`SELECT count(*) FROM files WHERE purpose='message_attachment' AND created_by IS NOT NULL` 为 0 才 downgrade。 | `Service/migrations/versions/23da8a5dc250_t04c_files_message_attachment_creator.py`（docstring 第 12–13 行）。 |

## 外部能力状态（截至 2026-11-25）

| 能力 | 状态 | 依据 | 口径 |
| --- | --- | --- | --- |
| Evolution v2.3.7 `sendMedia` | **`unverified`**（不是 `not_run`，也不是 `supported`） | 端点确认存在：`POST /message/sendMedia/{instance}`，参数校验能走到 Baileys 之前；`mediatype` 闭集 `image|document|video|audio`（本切片只用 image/document）。但实例当前 `close`，无法真发。 | 不得写成「已通过」或 `not_run`；能力探测成功前媒体发送按契约 409 fail-closed 是预期行为。实例恢复后按 TDD 计划的探测脚本重探，只有明确支持才置 `supported`，并据观测写 MIME/大小上限。 |

## 环境限制（记录，不阻塞）

| 编号 | 限制 | 现象 | 影响 | 处置 |
| --- | --- | --- | --- | --- |
| E1 | `infra-backend` 镜像被清 + 仓内无 Dockerfile | 清磁盘时 `infra-backend:latest` 被删除（`docker image inspect` → `No such image`）；`git ls-files` 无任何 Dockerfile；`docker compose create` 卡在拉同名镜像，t03 栈起不来。 | D3 的 **`docker compose` 托管 healthcheck 状态机**（`healthy`/`unhealthy` 转换）无法验收，记 `not_run`；**是环境限制，不是代码缺陷**。 | healthcheck 命令本身已用一次性容器等价跑通（`exit 0`，`db_ok:true`）；重建镜像需先补构建配方，属另一轮范围；环境恢复后补跑托管状态机并归档。 |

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
