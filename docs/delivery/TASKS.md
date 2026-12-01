# 文档冻结与实施任务清单

版本：0.3.0-draft，2026-09-14。文档任务与产品实现分别跟踪；只有获批范围和对应 AC 证据齐全才可标记完成。

接管时主线基线（`main@cbeba4f`）：

- F19.01-A 文本品牌设置已连同配置迁移、验证 Job、CAS 激活、defaults、
  revision 和 rollback 保留；媒体、secret、其他 namespace 仍归后续决策。
- F21.01-E/F 采用当前加固版运行日志与在线成员实现；不关闭 F21 整体。
- F11 Wave-1 已入主线；REV-050 独立复评、组合 Chrome/MySQL 与最终主线全量本地门禁均有证据。远端 CI 未执行；T07 完整范围不变。

> 执行阶段先用 `superpowers:writing-plans` 将已批准工作包转成包含实际测试代码、精确实现路径、预期失败/通过命令的小任务，再按 `superpowers:subagent-driven-development` 或 `superpowers:executing-plans` 实施。本文是任务登记，不是已批准逐行代码计划。

## 当前实施与补审状态

以下历史切片小节保留各自验收时点；其中“后续开放”等结论可由更晚小节覆盖，
F11 Wave-1 与 F21 H1C/Wave-2 早期验收文档中的「未合并 / 待复审」已被实际状态取代；当前状态以本节、[进度文档](../progress/whatapp-development-progress.md)及[审核登记](REVIEW-APPROVAL-REGISTER.md)为准。

- 下一开发任务必须先通过[开发方向门禁](DEVELOPMENT-DIRECTION-GUARD.md)。
  F11.01-A 只关闭 AC11.01-A；T07 和完整 AC11.01 仍在进行。provider 模板能力
  与 DEC09 额度口径未解决前不得实现 schedule/send/quota。F19 和 F21 审计
  导出不属于下一开发批次。
- F11.01-A 模板读取、独立消息模板页与 Campaign 草稿预检已在
  `integration/f11-wave1` 完成实现和真实 Chrome/MySQL 验收：approved/
  rejected 模板、诚实 provider 同步失败、最新 marketing consent 资格、
  draft CRUD、AND 受众、逐人变量、异步 validation，以及 detail/非法
  approval/并发幂等边界。该集成分支又完成验证后收件人预览与无媒体本地
  内容预设：预览只读当前 validation 物化结果；预设支持版本编辑、归档和
  Campaign 固定快照，不调用 provider。完整 F11.01/AC11.01 的
  schedule/send、report/recipients、媒体和带媒体预设仍未实现，
  REV-050 已完成并发幂等、canonical hash、validation lease/generation、
  受众上限和前端最小权限修复；合并后唯一 MySQL 全量 1471 passed、line
  92.80% / branch 80.37%，API Client 63、Admin 355 与 workspace build
  通过。基于 `dab1f19` 的独立复评允许合入；六面真实 Chrome/MySQL 与随后 `main@ae8069c` 全量 1474 passed 均已完成；远端 CI 未执行。见[复审任务](F11-WAVE1-GPT-REVIEW-TASK.md)。
- F11.01 本批两份已冻结计划已实施：
  [收件人预览](../superpowers/plans/2026-11-03-f11.01-recipient-previews.md)
  与[无媒体本地内容预设](../superpowers/plans/2026-11-03-f11.01-content-presets.md)。
  前者覆盖 BC034 的只读 validation 快照；后者覆盖 BC035-BC037，明确
  `provider_approved=false`、版本递增、Campaign 固定快照。媒体、发送、
  额度、report 和 provider write 继续排除，最终门禁与审核状态见本轮记录。
- F21 Wave-2 集成分支 `integration/f21-wave2` 已合并 H1C、F21.01-E/F 和
  人工 unknown 补账，修复独立审查 3 Important / 2 Minor 后，组合
  Chrome/MySQL、全量后端 1408 passed 与全 workspace 门禁通过
  （代码 HEAD [CI 41642739119](https://github.com/BiaogeAI002/whatapp/actions/runs/41642739119)，
  docs HEAD [CI 41648824369](https://github.com/BiaogeAI002/whatapp/actions/runs/41648824369)）；
  `REV-049` 独立复核通过，修复 `dc2c0d6` 和历史 CI 的两个提交均为当前 `main` 祖先。
- `docs/f21-wave2-drift-closeout` 已收口 registry、traceability、OpenAPI
  范围、IMPACT 编号、接入矩阵、流程和当前状态入口；不改变运行时边界。
- F21 H1C 最初基于 `origin/main = 722a0da`，仅在独立功能分支实施；后经 REV-047 技术复核并随 Wave-2 合入主线。
- REV-016–042 共 27 项已完成当前 GPT 技术补审；无有效第二代理报告。见[首批 9 项](REV-016-024-TECHNICAL-REVIEW.md)和[后批 18 项](REV-025-042-TECHNICAL-REVIEW.md)。
- [x] REV-018 F20.01-A 私有文件核心技术补审 passed；修复已合并并推送 `27ce5fd`，见[首批报告](REV-016-024-TECHNICAL-REVIEW.md)。
- F21.02-H1C 已在独立实现分支完成 rev40、P-only cancel/retry、worker 取消
  检查点、前端、真实 Chrome/MySQL 和全量门禁；功能分支 `b5aebf6` 已推送且
  `ci-fast` 通过（历史功能分支门禁）；后续随 Wave-2 入主线。
- 后端 hardening 分支修复同域活动 Job 竞态、disabled User、DNS/激活前撤权
  复验、取消计数与审计租户，提交 `85bd61c`；retry-child 可见性修复在独立
  UI 分支 `83d6592`。两者已合并为 `fix/f21.02h1c-integration` 的
  `286ca25`，[ci-full 41572481952](https://github.com/BiaogeAI002/whatapp/actions/runs/41572481952)
  通过后端 `1357 passed` / line 92.83% / branch 80.81% 与前端全量门禁；
  该集成提交已是当前 `main` 祖先。
- REV-003 已补齐 `docs/api/OPENAPI-31.json` 的 API21 覆盖，并加契约回归
  测试核对路径/方法/P security/PlatformJobView 关键字段与 If-Match/幂等键。
- `test/f21-h1c-cancel-chrome` 已用真实 Chrome/MySQL 复验取消计数保持
  `(3,1,2)`、`JOB_CANCELLED` 展示、current-version replay 与 retry-child
  可见性；证据新增 `acceptance-result-cancel-semantics.json` 与两张截图。
- 两项结果已进入独立批次集成分支，最终代码提交 `7c048e8` 的
  [ci-full 41586388509](https://github.com/BiaogeAI002/whatapp/actions/runs/41586388509)
  通过后端 1358 passed 与前端全量门禁；`7c048e8` 已是当前 `main` 祖先。
- F21.01-F 在线成员只读已合入主线（D8 集成修复 `f2e2dd8`）：
  M `GET /online-members` 复用 `members.read` 与最近 5 分钟 active 会话，
  DTO 只含 id/display_name/last_seen_at/session_count。F21-05 的缓存/身份切换
  问题先复现后修复，切身份时清缓存；历史分支 `feat/f21.01f-online-members`
  仅作追溯，不再是待合状态。
- F21.01-E 新增 P-only 运行日志只读 API、权限和页面；只读单进程本地 JSON
  摘要，不包含多实例聚合、长期保留或告警。
- E/F 合并分支 `feat/f21.01-observability-batch` 的代码提交 `7401f62` 通过
  ci-full 41596097317；真实 Chrome 已补跑两页并归档截图/JSON。
- 各切片测试数字保留原验收时点，完成项与剩余产品范围分别登记；T12/T14、真实 SMTP 和生产 OPS-001 仍未整体完成。
- 2026-11-25 主干加固批已合入本地 `main`（`2fe2cf2`）：G7 七份 PATCH 请求声明补 `minProperties` 与 null 拒绝（`999c751`，announcements/connections/content_presets/conversations/dictionaries/keywords/quick_replies，只改声明层，运行时校验与错误码不变）；G6 第一批八列五表枚举改字节精确 `CAST(... AS BINARY)` CHECK（`51b6134`，5 迁移 + 5 回归，QA 87/87 且 up/down 往返通过），第二批再收六列（`0c13ae3` → `main@9481f05`，8 文件 +612/−7，2 迁移 `d5b2c8e4f7a1`/`e8c3a7d2f5b1`，累计 **14 列**）：`files.status` 与四个封闭枚举列（`contact_import_rows.disposition`、`visitor_conversations.status`、`visitor_messages.sender_type`、`message_templates.approval`）按字节精确；`files.detected_mime` 因值域开放（嗅探/导入/导出/拒收都会留值）**不做封闭枚举**，改为规范形约束——`NULL` 允许，非 NULL 时非空且字节等于自身 `LOWER(TRIM())`，只挡大小写/空白变体。QA 专库 up/down/up + `alembic check` exit 0、定向 30 passed ×2 轮、`db_remaining=0`，候选与合后 contracts 均 62 passed / 16 skipped / exit 0；`alembic heads` 单头 `e8c3a7d2f5b1`。跨表 revision 中途失败注入未跑，登记为 **G9**（P3 follow-up，不阻塞本笔）；B2-a 会话附件 PDF 内联预览（`2fe2cf2`，复用现有 60 秒私有票据，卸载或转为不可下载后丢弃在途 Blob）。合后 `check-fast` exit 0、contracts 62 passed exit 0、`docs-check` 266/0；真实浏览器 PDF 渲染、后端 HTTP 联调、E2E、full gate 与远端 CI 均为 `not_run`。
- 2026-11-26 D11 本人消息附件库已合入 `main@249fe6d`（随后两笔 docs 到 `489d635`）：M-only `GET /api/v1/message-attachments` 只读列本人 `status=ready` 的外发附件（固定 `tenant_id`/`created_by`/`purpose=message_attachment`），要求 `messages.send`、不要求 `files.read`；`limit` 1–100（默认 20，非法 422），游标为 `(created_at DESC, id DESC)` 键集签名、严格无填充 Base64URL（畸形/篡改/越域 400 `INVALID_REQUEST`）；非规范 MIME 在 `LIMIT` 与分页前按字节排除，不做归一。只读：不签票据、不提供下载/预览/删除，不复用 `/files`；成功响应 `Cache-Control: private, no-store`。合后 contracts 62 passed、`check-contract-coverage` 205/262、`docs-check` 266/0，均 exit 0；前端消费端 `3a3aaac` 已合入 `main@e7c22cb`（见下条）；真实 provider 与 DEC09 与本项无关。
- 2026-11-26 D11 媒体选择器消费端已合入 `main@e7c22cb`（`3a3aaac`，12 文件 +1195/−1）：会话媒体对话框新增「我最近上传的附件」，数据来自 D11 只读端点——本人 `purpose=message_attachment` 且 `status=ready` 的历史，**不是按会话**；打开即拉（`limit=20`）、「加载更多」原样回传游标；点「使用」把原 `file_id` 放入发送队列，重新上传 0 次；空列表有兜底、列表失败只显示错误不影响上传。验收：QA 定向 `ConversationsView` 40 passed、admin 56 文件 395 passed、eslint/vue-tsc exit 0，Arch PASS，合后文件与候选逐字节一致；真实浏览器 harness 14/14 断言（`@wa/api-client`/`authStore` 为 stub，无后端）。真实后端 HTTP 与需起库的 E2E 已有历史通过：`HARNESS_REAL=1` 的真实后端 + 专库链路在 `eab76ee`（dirty=0）与 `5adfdbc`（dirty=2）各 **14/14 断言**（HeadlessChrome 155，专库已 DROP、`db_remaining=0`）；**本轮 main 未重跑，不得当本轮已验**。
- 2026-11-26 E5b 幂等回读缺陷已闭合，合入 `main@e8d298b`（候选 `d5ed768`，父 `2250f31`；相对合前 `a5eeb44` **7 文件 +333/−129**，4 产品 + 3 测试，不碰迁移/契约/生成物）。缺陷：`IntegrityError` 后回读命中**已过期**幂等记录时，共享 helper 先 `DELETE` 该行再返回 `None`，模板同步与关键词创建两个调用方都把 `None` 当冲突直接 409——既没重走创建也没重试，而契约预期正常重放应重走创建。修法（`2250f31`）：冲突分支改用当前事务可见的加锁回读（`current=True`），过期记录提交删除后**只重试一次**；`d5ed768` 收尾——末次仍无可回放赢家时 `raise`（`message_template.sync` 与 `keyword_rule.create` 均落 `RuntimeError`），「回读命中的存活记录指向的资源已不存在」按数据不一致处置而非业务冲突，lookup 与 1062 回读两路由伪装 409 改为 **500 `INTERNAL`**（「幂等记录指向的资源不存在」）；只有 `uq_idempotency_records_scope` 的 1062 走回读裁决，外键/业务唯一键等其它完整性错误原样抛。验收：定点 **74 passed / exit 0**（含 E5b 相关 21 例），四条事件序列按真实发往 MySQL 的语句逐条命中——`live+lookup → []`、`expired+lookup → [delete,insert]`、`live+readback → [insert,1062]`、`expired+readback → [insert,1062,delete,insert]`；预算耗尽 2 例断言 `insert×2`/`1062×2`/`delete×0`、抛内部错误而非 409、首请求记录未被误删；1029 分支 409→500 2 例（lookup 与 readback 两路）。QA 绑同一 SHA 独立复验 **74 passed / 0 failed / exit 0（100.02s）**，专库 `wa_e5bqa_1795680756_test` 建库→跑→DROP、`db_remaining=0`、锁已释放。合后 main 自跑：contracts **62 passed / 16 skipped**、`docs-check` **267 路径 / 0 错误**、`ruff check app tests scripts` 全过，均 exit 0。FLK-1 的 MySQL 1213 死锁首轮 1 红、隔离串行 5/5 过，判既有并发 flake，不计本笔失败。`not_run`：full gate、远端 CI、真实 HTTP 联调。
- 2026-11-26 G6-P0 三列 `status` 字节精确已合入 `main@08356b6`（`f038ea5`，5 文件 +343/−6：3 个 `models.py` 的 CHECK 同步 + 迁移 `b7c1e9a4d2f6`（接 `e8c3a7d2f5b1`）+ 回归 214 行）。三列：`contact_imports.status`（6 值）、`message_attachments.status`（7 值）、`notification_deliveries.status`（6 值）；**只把大小写不敏感的 `IN (...)` 换成 `CAST(... AS BINARY)`，值集一个没增删**——未收紧前 `utf8mb4_0900_ai_ci` 下 raw `READY`／`ready␠` 能写进去，随后读接口 `Literal` 反序列化 500 或让投递状态机误判。做法沿用 G6 前两批：首条 DDL 前按 `CAST(col AS BINARY)` 预检存量、发现非规范即列 HEX 并 `RuntimeError` 中止（不 `LOWER`/`TRIM` 归一化）；每表单条 `ALTER` 内 `DROP+ADD`，不碰同表其它 CHECK、索引与列；down 恢复原 `IN (...)`。验收：QA 专库往返五步（upgrade→check→downgrade→upgrade→check）exit 0、定向 **20 passed / exit 0**（三列各 raw 大写/混合大小写/尾空格 INSERT 命中目标约束、合法值落库字节精确、raw UPDATE 拒绝且原字节不变、兄弟约束存在性，另含 `failed_error` 与 `lease` 两条复合约束仍生效）、contracts **62 passed / 16 skipped / exit 0**、专库已 DROP、`db_remaining=0`；合后在 main 复跑 contracts 62 passed / 16 skipped、`unit/migrations` 13 passed、`alembic heads` 单头 `b7c1e9a4d2f6`。`message_attachments.media_type`（`c9e5f1a3b7d2`）与 `business_connections.status`（`f4b8d2e6a1c3`）早已收紧，本批不再动；P1 六列（keyword 三列、`notification_deliveries.kind/channel`、`notification_attempts.outcome`）是下一批。`not_run`：full gate、远端 CI、真实 HTTP 联调。
- 2026-11-26 FE 文本在途发送守卫已合入 `main@dad2397`（`442b376`，2 文件 +52/−1）：`ConversationsView.vue` 的 `canSubmitReply` 补 `!sendingReply.value`——此前媒体路径 `canSubmitMedia` 已有 `!sendingMedia`，文本路径的提交守卫没挡，上一请求返回前二次提交会再 mint 一个 `client_message_id`；现在发送按钮与 `sendReply` 守卫都在在途期间拦住。**不做内容级去重**：相同文本在上一请求落定后仍是合法新发送，去重会误伤正常业务。回归 `ConversationsView.test.ts` 新增两例：文本在途第二次点击不发第二个请求（断言按钮 `disabled` + `sendConversationText` `calledTimes(1)`）、媒体在途同样被挡。合后 `pnpm test tests/ConversationsView.test.ts` → **45 passed / exit 0**，admin 全量 **413 passed**；Arch PASS + QA PASS。`not_run`：真实 HTTP/后端联调、E2E。
- 2026-11-26 G6-P1 六列字节精确已合入 `main@ca8cd99`（`6eba5d1`，4 文件 +457/−6：3 个 `models.py` 同步 + 迁移 `c4d8f2a6e1b9`（接 `b7c1e9a4d2f6`）+ 回归）。范围 5 表 6 列：`keyword_rules.mode`、`keyword_rule_versions.mode`、`keyword_scan_runs.mode`、`notification_deliveries.kind`+`channel`（同表合成一条 `ALTER`）、`notification_attempts.outcome`；**只同步 ORM CHECK，DTO/服务/契约零改动，值集一个没增删**，`messages.kind`（`b7d4e9c1a2f3`）未碰。验收：QA 专库往返五步 exit 0、定向 **45 passed / exit 0**、contracts **62 passed / 16 skipped**（未开强制开关）；合后 Plan 在 `REQUIRE_MYSQL_TESTS=1` 下重跑 contracts → **78 passed / exit 0**（此前被跳过的 16 条 DB 门控用例真跑）、`alembic heads` 单头 `c4d8f2a6e1b9`、`make docs-check` 267/0；专库已 DROP、`db_remaining=0`。BE 首轮 1 红是 `keyword_rule_versions.mode` 为 `VARCHAR(8)` 时拿 `contains` 做尾空格基准被截断、没走到 CHECK，改用 `exact` 后 81/81——测试基线取值问题，不是约束漏洞。`not_run`：全量 pytest、`make check-db`、远端 CI、真实 HTTP。
- 2026-11-26 G6 第三批 3a 八列字节精确已合入 `main@691dee6`（`c519e7c`，5 文件 +488/−9：3 个 `models.py` 同步 + 迁移 `d8a4e2f6c1b3`（接 `c4d8f2a6e1b9`）+ 回归 316 行）。八列：`job_runs.status`/`.initiator_type`、`platform_job_runs.status`/`.initiator_type`、`api_keys.status`、`auth_sessions.status`、`platform_sessions.status`、`support_sessions.status`；两张作业表各自 `status` 与 `initiator_type` 合成**一条 `ALTER`**，不留同表 CHECK 半收紧窗口；**值集只换比较方式、一个没增删**，down 恢复原 `IN (...)`。验收：QA 专库往返五步 exit 0、定向 **58 passed / exit 0（53.38s）**、contracts 在 `REQUIRE_MYSQL_TESTS=1` 下 **78 passed / exit 0（24.23s）**、`alembic heads` 单头 `d8a4e2f6c1b3`、`db_remaining=0`、锁已释放；Arch PASS 四项判点（值集未变、两作业表双 CHECK 同进同退、down 恢复 legacy `IN`、兄弟约束存活）。`not_run`：full gate、远端 CI、真实 HTTP。
- 2026-11-26 G6 第三批 3b 七列字节精确已合入 `main@fc89674`（`c02afbe`，7 文件 +541/−7：5 个 `models.py` 同步 + 迁移 `e3b7a9c14d28`（接 `d8a4e2f6c1b3`）+ 回归 372 行）。5 表 7 列：`message_reconciliation_records.target_status`+`.evidence_kind`（同表合成一条 `ALTER`）、`business_connections.provider`、`provider_configs.provider`、`files.purpose`、`contact_imports.source_kind`、`export_jobs.dataset`；**只换比较方式、值集不变**，不碰同表复合 CHECK（`chk_files_creator_shape`、`chk_files_upload_terminal_shape`、`chk_contact_imports_source_shape`、`chk_business_connections_status`）；首条 DDL 前按 `CAST(col AS BINARY)` 预检存量，发现非规范即列 HEX 中止；down 逐字恢复原 `IN (...)`。验收：QA **58 passed** + contracts 在 `REQUIRE_MYSQL_TESTS=1` 下 **78 passed / exit 0**、Arch PASS；down 在真库验过七条子句回 legacy `IN` 且 raw `'EVOLUTION'` 可写回；专库已 DROP、`db_remaining=0`、锁释放。`not_run`：全量 pytest、`make check-db`、远端 CI、真实 HTTP。
- 2026-11-26 G6 第三批 3c 九列字节精确已合入 `main@fe5dc23`（`c15276f`，4 文件 +543/−9：2 个 `models.py` 同步（identity 八条 + developer 一条）+ 迁移 `b6f2d8a1c507`（接 `e3b7a9c14d28`）+ 回归 357 行）。7 表 9 列：`audit_logs.actor_type`/`.result`、`platform_audit_logs.actor_type`/`.result`（两审计表各两列合成一条 `ALTER`）、`auth_challenges.audience`、`organizations.kind`、`platform_memberships.status`、`resource_grants.subject_type`、`idempotency_records.actor_type`；**只换比较方式、值集不变**，`auth_challenges.purpose`/`status` 属 3e、一行没碰。验收：QA 绑 `c15276f` 独立 PASS——五步 exit 0、定向 **74 passed（57.14s）**、contracts 在 `REQUIRE_MYSQL_TESTS=1` 下 **78 passed（17.81s）**、down 九条子句回 legacy `IN` 且 `purpose/status` 实测仍非字节精确（未被误收紧）、raw `ACTIVE` upgrade 后 3819 拒且 downgrade 后可写回、专库全 DROP、`db_remaining=0`、锁释放；Arch PASS。合后 Plan 在专库实跑 upgrade exit 0 链到 `b6f2d8a1c507`、contracts **78 passed（31.37s）**、`alembic heads` 单头、`db_remaining=0`；`make docs-check` 267/0。红的三轮都是 BE 测试文件自身问题（`organizations.parent_key` 是生成列不能显式插、`key` 是保留字要反引号、MySQL 渲染子句带反引号致前缀断言写错；另有一次把 `:v` 绑定参数重构掉致 27 红），不是迁移缺陷。`not_run`：全量 pytest、`make check-db`、远端 CI、真实 HTTP。
- 2026-11-26 G6 第三批 3d 七列字节精确已合入 `main@2d95efe`（`22b998d`，6 文件 +525/−7：4 个 `models.py` 同步 + 迁移 `c9e4b7d2a6f1`（接 `b6f2d8a1c507`）+ 回归 361 行）。5 表 7 列、5 条 `ALTER`：`privacy_requests.subject_type`/`.action`/`.decision`（三列一条）、`consent_events.purpose`/`.action`（两列一条）、`support_access_requests.decision`、`quota_reservations.status`；**只换比较方式、值集不变**；`chk_privacy_requests_decision_shape` 一行没碰（仍等号结构判定、`decision_shape_untouched=True`）；3e/3h 的列（`auth_challenges`、`configuration_revisions`、`connection_events`、`download_tickets`、`delivery_attempts`）一个没动。验收：QA 绑 `22b998d` 独立 PASS——五步 exit 0、定向 **58 passed**、contracts `REQUIRE_MYSQL_TESTS=1` **78 passed**、down 七条子句回 legacy `IN` 且 raw `MARKETING` 可写回、专库全 DROP、`db_remaining=0`；Arch PASS；BE 自跑累计定向 313 passed（203.20s）、contracts 17.18s，预检门禁另库留 `purpose='SERVICE'` 脏行时 upgrade exit 1 被拒。合并说明：`22b998d` 与合后 `2d95efe` 在 `Service/` 上差 119 行，全部来自同批 NO PAD docstring 笔 `f72e17f`（纯注释、AST 6/6 等价、断言未动），不是合并事故。首轮 1 红是 BE 测试文件自身问题（`privacy_requests.decided_by`/`job_id` 为 BINARY(16) 漏 `UNHEX`），不是迁移缺陷。`not_run`：全量 pytest、`make check-db`、远端 CI、真实 HTTP。
- 2026-11-26 G6 第三批 3e 六列字节精确已合入 `main@962f620`（`dafc8b3`，6 文件 +546/−24：3 个 `models.py` 同步 + 迁移 `e5b9c3a7d2f4`（接 `c9e4b7d2a6f1`）+ 回归 367 行，另 3c 回归 37 行跟随翻转）。6 表 6 列：`auth_challenges.purpose`/`.status`（同表一条 `ALTER`）、`configuration_revisions.origin`/`.validation`（同表一条）、`auth_sessions.access_mode`、`connection_event_inbox.status`；**只换比较方式、值集不变**，`configuration_revisions` 的 `active_passed`/`initial_shape`/`validation_shape` 三条复合 CHECK 结构一行没动。验收：QA 绑 `dafc8b3` 独立 PASS——五步 exit 0、定向 **125 passed（73.89s）**、contracts `REQUIRE_MYSQL_TESTS=1` **78 passed（20.37s）**、`db_remaining=0`、锁释放；Arch PASS；3g **#4 `chk_configuration_revisions_validation_shape`** 同窗口实跑通过（`failed`+空 errors → 3819 精确命中 shape；反向 `FAILED`+非空 → 只命中单列）。合后 Plan 实跑 contracts 78（31.80s）、`make docs-check` 267/0、单头 `e5b9c3a7d2f4`、`db_remaining=0`。`not_run`：全量 pytest、`make check-db`、远端 CI、真实 HTTP。
- 2026-11-26 G6 第三批 3f+3h 八列字节精确已合入 `main@efbe324`（`8da8b1f`，6 文件 +719/−11：4 个 `models.py` 同步 + 迁移 `f6c1d4b8e3a7`（接 `e5b9c3a7d2f4`）+ 回归 497 行）。5 表 8 列：`contact_identities.identity_type`、`message_policy_checks.decision`、`privacy_erase_files.reason`/`.status`（同表一条 `ALTER`）、`privacy_erase_receipts.phase`、`connection_events.to_state`（`_STATE_SQL` → 复用已存在的 `_STATE_BINARY_SQL`）、`download_tickets.subject_type`、`delivery_attempts.outcome`（**保留 `NULL`、不加 `NOT NULL`、不绑 `finished_at`**）；**只换比较方式、值集不变**；`chk_privacy_erase_files_status_shape`、`chk_privacy_erase_receipts_phase_shape` 结构一行没动。Arch 首签 **REWORK `8a562ab`**：down 把 `download_tickets.subject_type` 退化成单元素 `IN ('member')`，语义等价但不是原句；`8da8b1f` 只改 down 单值分支恢复等号 + docstring（up 一字未动），Arch 复签 PASS。验收：QA 绑 `8da8b1f` PASS——五步 exit 0、定向 **71 passed（42.08s）**、contracts **78 passed（17.89s）**、down `subject_type` 等号实测 True、3g **#5/#6** 同窗口精确命中、`db_remaining=0`；中途 QA 专库被误删致首轮作废，按同 SHA 重跑（清理规则已记 WORK-LOG：只删自己会话后缀的库）。合后 Plan 实跑 contracts 78（30.56s）、`docs-check` 267/0、单头 `f6c1d4b8e3a7`、`Service/` 与候选 0 行、`db_remaining=0`。`not_run`：全量 pytest、`make check-db`、远端 CI、真实 HTTP。
- 2026-11-27 前端页面测试基线（`main@8c6e9cb`）：admin 测试文件 **75** 个；`vue/admin/src/features/**` 页面/视图组件 **57** 个 = **53 有直接用例 / 1 仅间接（`PlatformAuthPanel`，被 `PlatformAuditLogsView`、`PlatformJobsView`、`DomainsView` 渲染）/ 3 无用例（`MenusView`、`NotFoundView`、`PublicView`）**。判定口径：直接=测试文件 import 并 mount；间接=无直接用例但被有直接用例的组件静态 import 并在其测试中渲染；静态扫描，未跑覆盖率工具。

## 1. 本轮文档任务

- [x] DOC00 建立文档中心、现状 README、功能/PRD/决策、AI 规则入口。
- [x] DOC01 建立 WF/SM/数据/API/事件/验收/任务初稿。
- [x] DOC02 完成追踪矩阵和结构自审，记录校验结果；这不代表产品或外部联调通过。
- [x] DOC07 修正文档审查的 8 类断点，同步 API/数据/状态/权限/验收。
- [x] DOC08 逐条推演 66 条需求并补齐 66 图业务字段/操作处理记录；条件能力仍受 DEC/DOC 门槛。
- [x] DOC09 重跑八项修订断言、追踪/链接/版本及 66 条推演/66 图处理覆盖检查；实际结果见 WORK-LOG，产品测试仍 not_run。

## 2. 开发前的冻结门槛

| 编号 | 状态 | 交付与可验证完成条件 | 依赖 |
| --- | --- | --- | --- |
| DOC03 | done | 按选定数据库生成完整字段/外键/索引/擦除与迁移规格；核对 unique null、锁和租户复合关联（T02 域：`architecture/DATA-MODEL-SPEC.md`，38 表 + unique-null O1-O12 + 锁矩阵 L1-L7，2026-09-17） | DEC01/DEC02/DEC03（已批 2026-09-17） |
| DOC04 | done | 将获批 API Markdown 转 OpenAPI 3.1，所有请求/响应/枚举/错误/示例具备 schema；跑 lint/ref/正负示例验证（T02 域 API01-03：`api/OPENAPI-31.json`，51 端点/50 schema，2026-09-17 验证全过）；provider 内核回调（DEC04 已批内核首发）、公开订阅号码归属验证属 T03/T12 域，登记为待办缺口，不冒充完成 | DEC04/DEC07/DEC08/DEC09/DEC11 相关项（T02 域：DEC11 已批；DEC07 项标注条件，DEC13 验证码字段标候选） |
| DOC05 | in_progress | 每个工作包细化可执行 TDD 计划；实际测试/文件/命令/预计结果/提交范围，不能只写“实现接口”（T02-P1 计划已落盘 `superpowers/plans/2026-09-17-t02-identity-tenancy.md`，9 任务全量 TDD；T02-P2 计划已落盘并执行完毕 `superpowers/plans/2026-09-22-t02-p2-platform-identity.md`，6 任务全量 TDD，2026-09-23 复选框按终态勾选；T02-P3 计划已落盘并执行完毕 `superpowers/plans/2026-09-23-t02-p3-org-members-roles.md`，7 任务全量 TDD，2026-09-23 复选框按终态勾选；T02-P4 计划已落盘并执行完毕 `superpowers/plans/2026-09-23-t02-p4-support-access.md`，5 任务全量 TDD，2026-09-23 复选框按终态勾选；P5 计划已落盘并执行完毕 `superpowers/plans/2026-09-24-t02-p5-account-operations.md`，4 任务全量 TDD，2026-09-24 复选框按终态勾选；P5b MFA step-up 计划已落盘并执行完毕 `superpowers/plans/2026-09-26-t02-p5b-mfa-step-up.md`，2 任务全量 TDD，2026-09-27 复选框按终态勾选） | 对应 PRD/WF/SM/数据/API 经批准 |
| DOC06 | done | 用户批准所选发布范围、文档版本、例外/延期项；对每个 T 登记 ready（已批范围：T01 骨架 2026-09-15；T02-P1 九任务 2026-09-17 用户批准，subagent-driven 执行，计划见 `superpowers/plans/2026-09-17-t02-identity-tenancy.md`） | DEC01-DEC12 中影响当前阶段的项 |

这些不是空白占位：已有本轮逻辑稿，表内列明从评审稿到工程合同需要的实质工作。未完成 DOC04 的复杂 JSON/外部协议不能靠 AI 随意填充后实现。

## 3. 产品工作包

沿用旧总体方案 T01-T15，避免重复编号；旧文件只作路径/周期候选，新文档没有批准其 Python 选型。

| 编号 | 状态 / 依赖 | 覆盖 | 拟改动边界（均尚不存在） | 验收出口 |
| --- | --- | --- | --- | --- |
| T01 | done；DEC01/02/10、DOC06 | 工程与工具链（骨架实施完毕，CI 证据见 WORK-LOG） | 候选 `Service/`、`vue/`、`packages/`、`infra/`、测试/锁文件/CI；Java 路线需重新定结构 | 新环境启动/健康/三端构建；秘密/fake 生产禁用；未装工具不称通过 |
| T02 | done（P1-P5 + P5b 全相位：P1 2026-09-21，P2/P3/P4 2026-09-23，P5 2026-09-24，P5b MFA step-up 2026-09-27） | P1：F01 tenant M 面闭环及 G/T 身份物理地基；P2：P 平台身份闭环（bootstrap CLI、`/platform-auth` 路由组、audience 隔离、登录节流 rev4）；P3：F02/F03 组织·成员·角色·菜单·资源授权 + P 面租户元数据/域名验证 Platform Job 与 DNS worker（F21.02-H1C-A） + `GET /jobs/{id}` 作业读取；P4：F03.03 支持访问 S 面——P 申请、M 审批（L6 行锁+子集+非自批）生成限时 grant、P 换独立 S 只读会话（三重绑定）、S 注册表白名单只读（AC03.03 S 面）；P5：F01 密码重置（O 面防枚举 202 + L3 一次性消费 + 改密吊销跨租户 M/P 全会话、S 连带惰性失效）、切换租户（必须已属于目标租户、换上下文撤旧发新、restricted 降级）、会话列表与撤销（本人/授权管理员、列表四键白名单不回 token）；P1-P5 全相位收官；P5b：DEC11 ② 切换进管理员上下文 MFA step-up——`POST /auth/mfa/step-up` 验 TOTP 置会话标记、switch 目标权限命中 `ADMIN_PERMISSIONS` 时要求该标记（403 固定文案指路）、rev7 加 `auth_sessions.mfa_verified` | `Service/app/modules/identity/`、rev6（support_access_requests/support_access_grants/support_sessions）、rev7（auth_sessions.mfa_verified）、隔离 MySQL tests | P5b MFA step-up CI [run 36310989590](https://github.com/BiaogeAI002/whatapp/actions/runs/36310989590)：442 passed，line 97.44%、branch 91.87%；P5 CI [run 35998049328](https://github.com/BiaogeAI002/whatapp/actions/runs/35998049328)：419 passed，line 97.40%、branch 91.71%；P4 CI [run 35967428891](https://github.com/BiaogeAI002/whatapp/actions/runs/35967428891)：383 passed，line 97.24%、branch 91.12%；P3 CI [run 35882747148](https://github.com/BiaogeAI002/whatapp/actions/runs/35882747148)：321 passed，line 96.78%、branch 89.63%；P2 CI [run 35835149584](https://github.com/BiaogeAI002/whatapp/actions/runs/35835149584)：166 passed，line 95.95%、branch 86.59%；P1 CI：122 passed，line 94.76%、branch 82.32%；AC01.03、AC02.03 队列停发、套餐不在 P1-P5；AC03.03 下载面属 T12 |
| T03 | done；T02、DEC04（已批）；rev8 + 浏览器 AC05 与 F05.03-A 连接可观测性已完成 | F05，F04/19 连接部分 | connections、provider adapter（Evolution 首发、WAHA 备选）、onboarding、连接详情/能力/事件、健康检查 Job 轮询 | AC05 + AC05.03A，自有账号内核扫码接入与撤销真实证明，能力不虚报 |
| T04 | in progress；T03 done；F06.01 M/K-read done/connected；F06.02A 文本回复 done/connected；F06.02B 入站图片/文档 local accepted、已合并 main（PR #8，4b1b818），REV-051 的 3 High 与 NEW-1 已修复、窄范围复审 PASS，真实 Evolution/Chrome smoke not_run；F10-A contact/consent core done/connected；F10.01-C error download done/connected；F20.01-A/B private-file and download core、F20.02-A/B1/B2A done/connected；F06.02 媒体**外发** done/connected（T04-C，`main@a552fa5`：契约 204 ops/257 schemas（T04-C 合入时点，已被现版取代）、后端+worker+前端时间线合入，本地+mock 全链路；真实 provider `sendMedia` smoke `not_run`，能力保持 `unverified`）；F06.02C 模板**发送** local accepted（`8a7dea3`：五列迁移、七字段 DTO、`kind="template"` 入队、`send_template` 三态、worker 三态、`MessageView` 三字段；QA 定向 27/27、契约 55/55、text/media 19/19、mock 6/6、前端 34/34、门控 1/1，全 exit 0；真实 provider `send_template`、DEC09 额度、全量门禁、远端 CI `not_run`，能力保持 `unverified`；能力视图已显式返回 `send_template` 三态（缺省 `unverified`），合入 `main@97a995d`（读侧补默认、不回写库、契约零改动）；真实 provider 能力仍未验证，`send_template` 维持 `unverified`，真实发送 smoke 仍 `not_run`）；F06.03 planned | F06、F10/20 基础 | conversations/messages/attachments/contacts/consent/files/exports、Outbox/Inbox、聊天 UI | AC06.01、AC06.02A、K只读扩展、AC10.01A、AC20.02A、F20.02-B1/B2A 已通过；AC06.02B 本地 MySQL/ClamAV/UI 通过、REV-051 窄范围复审 PASS、外部 provider/Chrome 待补；AC06.02C 本地+mock 通过（真实 provider/DEC09 额度/全量门禁/远端 CI `not_run`）；AC06.02/06.03、完整 AC10.02/03 后续；消息附件复用 F20 File 但不在通用 File 入口暴露 |
| T05 | in progress；T05-A/B/C 与 F08.03-A done/connected；T04、DEC09；计费型 F08.02B、sandbox_send、F17 与 K发送保持 planned | F08.01A、F08.02A、K消息读取 scope、F08.03-A 评审工件与 read_connection Job、F08后续、F17配额 | developer_api/keys/idempotency/api_requests；API key、调用观测、K 会话只读、固定契约/示例下载和只读 provider 测试已接入；计费用量、发送沙箱与额度管理待做 | AC08.01A/08.02A/08.01K 与 F08.03-A 已通过；完整 AC08.01/08.02/08.03、AC17.02 后续；DEC09 后再做计费口径与 100 并发额度 |
| T06 | in progress；T06-A1/A1H F07.02 done/connected；T06-A2F F09.01-F09.03 done/connected；F07.01-A/B done/connected；F07.03 done/connected（AC07.03 收口；真实翻译供应商未接，通道仍 mock） | F07/F09 | A1/A1H/A2F 已落地话术和关键词；F07.01-A 已落地 rev18 管理端会话、消息、成员 view、CAS 状态流转和管理页；F07.01-B 已落地公开访客最小闭环（6 条 `/public/*`、默认关闭、Bearer V、幂等、访客已读游标、客服 claim 转人工） | AC07.02、AC09.01-03、AC07.01A、AC07.01B 已通过；邀请 AC07.01 全域与 AC07.03 后续 |
| T07 | in progress；F10.01-A/B/C 与 F10.03-A 联系人导出 done/connected；F11.01-A 模板读取、独立模板页、Campaign 预检、收件人预览与无媒体内容预设 done/connected；F11.01-B 发送链路、F11.02 暂停/恢复/取消前端权限与时区、F11.02-B 派发前逐收件人重验退订/同意（AC11.02B）、validation 期同意时点口径（AC11.01B-A）、F11.03 活动报告（后端两条只读端点 + 前端报告区）、F11.01-C 活动媒体（预设 media_file_id + 派发 kind=media + 能力闸）done/connected；报告、媒体和公开订阅核验 planned；T04/T05 | F10/F11 导入、导出与营销剩余面 | contact imports/exports、campaigns/message_templates/content_presets/worker、导入/活动/模板/报告页 | AC10.01A/B、F10.03-A 与 AC11.01-A provider-independent 子集、AC11.01B、AC11.02A、AC11.03、AC11.01C 已通过；AC10.02/03、完整 AC11.01 及 AC11.02/03 后续 |
| T08 | planned；T02/T04、DEC08 模板范围 | F12/F13 | template registry/schema/review/install/publications、模板/配置/预览 | AC12/13；恶意包拒绝，版本固定，原子发布/回滚 |
| T09 | planned；T06/T08、DEC08 | F14、F07 公开端 | 公开 H5/PC、隐私同意、本站客服、条件互动 | AC14、AC07.01；五视口与真实本站客服，不关联消费者账号 |
| T10 | planned；T05/T07/T09；DEC05 retention defaults approved 2026-10-25 | F04/F15/F16 | visitors/analytics/exports、KPI/透视/实时页 | AC04/15/16；指标可复算，PV/UV/在线去重和权限；REV-011 仍需专项计划/指标口径及容量证据 |
| T11 | in progress；DEC09-A/DEC09-A1 已批准，F17.02-A 配额只读快照、工作台面板与排期额度预检 done/connected（AC17.04/AC17.05/AC17.06）；plans/ledger/billing 仍 planned | F17 | plans/subscriptions/quota/ledger/billing、套餐/账单页 | AC17；整数金额/价格版本/幂等用量，无默认真实支付 |
| T12 | in progress；F20.01-A/B、F20.02-A/B1/B2A 私有文件、下载、删除和 retention、F20.03-A/B 公告与字典、F21.01-A/B/C/D/E/F 审计、通知、运行日志和在线成员、F21.02-A/B/C/D Job 查询/取消/安全内部重试/本地 running cancel、F21.02-E unknown 消息对账、F21.02 人工 unknown 补账、F21.02-I Provider 主动对账、F21.02-H1C-A 域名验证 Platform Job、F21.02-H1C 平台 Job cancel/retry、同域活动 Job 唯一性、执行前撤权复验与权威 retry-child 可见性、F21.02-F-A 本地 Job 恢复证据、F21.02-G 外部连接 Job 恢复、F21.03-A 隐私请求审批、F21.03-B1 导出、F21.03-B2 本地擦除、F21.02-J 运维恢复证据链、F21.01-H 多实例运行日志、F21.02-K provider 远端删除 done/connected；配额、preview、多实例日志、provider 远端删除和运维恢复后续；T02/T04、DEC07 真实 SMTP/其他渠道 | F18/F19/F20/F21 UI，F01 外部渠道 | settings/files/notifications/egress/announcements/dictionaries/audit/jobs/conversations/privacy/ops；已落地 intent、扫描、handoff、export、下载票据、引用/删除、retention、公告、字典、租户/权限/认证失败/通知日志、P 运行日志摘要、在线成员、email capture/SMTP 边界、受控通知重试、Job 查询、取消/重试、stale unknown 恢复、精确 provider 外部 ID 主动对账、可信回执配额结算、人工 unknown 补账、双 Session Job 领取与 generation fence、外部 connection check/revoke 租约与 unknown 边界、隐私请求复核、Contact JSON 导出、tombstone/receipt/File erase、平台 Job cancel/retry、P 审计、domain/version 活动 Job 串行化与 retry-child 权威状态 | AC18-20、AC21.04、F21.01-H、AC21.03、F21.02-J、AC21.05、F21.02-K、F21.01-A/B/C/D/E/F、F21.02-A/B/C/D/E/F-A/G/I/H1C-A/H1C/人工补账、F21.03-A/B1/B2、AC01.03；AC21.01 本地通过（真实 SMTP external smoke not_run）、平台 Job 和 AC21.03 恢复证据待补 |
| T13 | planned；T09；DEC06 已定为 A（2026-11-27：不交付结账、仅保留原型）→ 不进入编码 | F22（条件） | demo_commerce、商品/确认订单/沙箱付款 | AC22；服务端算价、越权/重复/过期、production 禁用模拟 |
| T14 | in progress；T14-A 本地加密备份/隔离恢复 done/local accepted；完成仍需 T02-T12 | F21 运维 | 已落地 test-only AES-256-GCM 备份、文件 hash manifest、隔离恢复、unknown 不重放和 runbook；生产部署/告警/容量仍未开始 | AC21.03 本地恢复证据通过；真实生产 RPO/RTO、对象存储、跨区域恢复和最终冻结算例后演练仍归 OPS-001 |
| T15 | planned；全部获批任务+DOC06；切片/全量/nightly 门禁与固定验收环境底座已于 2026-11-01 落地 | 全范围集成 | e2e/security/contracts/reports、真实项目根 README/操作手册 | 所有获批 AC、有证据的集成与发布；合并队列和自托管 nightly runner 配置后完成发布门禁 |

### 当前工作包汇总（2026-11-01）

T01–T15 共 15 个工作包：**done 3 个**（T01/T02/T03），**in progress 6 个**（T04/T05/T06/T07/T12/T14），**planned 6 个**（T08/T09/T10/T11/T13/T15）。已完成的子切片不自动关闭整个工作包；T14-A 仅本地恢复验收通过，生产门槛仍属 OPS-001。按功能域归纳的能力、剩余范围与证据见[整体开发进度](../progress/whatapp-development-progress.md)。

## 4. 详细任务必须具备的内容

任务引用 F、WF、SM、表名、API、AC；写清 consumes/produces 数据合同、精确拟建/修改/测试路径、前置权限、并发/幂等和外部条件。每个步骤一个动作，先写失败测试并实际确认失败原因，再写最小代码、跑测试、审查、提交当前任务文件。

例如 T04 不能一个提交实现全部消息平台，应拆为：签名回调持久化/去重、规范化入站、已授权发送意图、Outbox 派发、回执乱序/unknown 核对、私有媒体、消息 UI、真实上游联调；每个切分必须能独立验收。这里不提供尚未批准技术栈的伪完整代码。

本轮增加的必测范围归原任务：T02 包含 P/M/S 独立身份及 MFA 初始化、restricted 会话；T04 包含 ensure_conversation、持久 SendIntent、早到回执/retry_wait、鉴权下载；T07 包含 ImportView/hash 和 validation.result_resource；T08 包含查询 slot/首发 CAS；T09/T10 包含 resume/tab/分析 Cookie 分离、事件上报与撤回传播；T13 包含固定规格、虚构配送、运费及须知快照。没有新开产品任务或跳过原依赖。

T04 实施发送所必需的额度事务原语（bucket/reservation），T05 才增加面向开发者的 key/配额管理界面及计量合同；不能让 T04 等待依赖于自己的 T05。计费参数未批准时只运行明确隔离的测试配置，不启用真实发送。T02 同理包含最小邀请通知适配器，T12 是完整供应商配置 UI，不让登录开通等到所有系统设置完成。

## 5. 状态和变更纪律

`planned -> ready -> in_progress -> done`；遇依赖转 blocked 并写具体条件，条件解决回 ready/in_progress。只有审批过的范围和对应 AC 证据齐全才 done。用户批准文档不自动批准生产部署、外部发送或 Git 操作。

工作包之间公共合同变化先更新 PRD/状态/模型/API/AC/traceability，评审影响再实施。不能同时改两个不相干模块逃避验收，也不能把别的任务输出加入本次提交。

## 6. 原文档冻结轮次结束时（历史记录）

DEC01/DEC03/DEC11 已批准（2026-09-17），DOC06 已批准 T02-P1。T02-P1 tenant-M 子范围已通过隔离 MySQL gate 并标记 done（当时的阶段注记）；T02 后续 P2-P5 各自分批编写计划并已全部执行完毕——T02 overall 现为 done（P1-P5 全相位 2026-09-24 + P5b DEC11 ② MFA step-up 2026-09-27，见上表），未以任何单相位验收扩张范围。下一步为 T03+（业务域，DEC04 已批 2026-10-21，待 T03 契约实测钉版与任务计划）。

## LOG01 运行诊断补充任务（2026-10-12）

范围：日志缺口报告 LOG01，T01 横切设施维护、T14 诊断基础准备；不完成 T14 的生产/监控/恢复验收。当前本地实现已具备字段白名单访问日志、错误分类、请求关联和等级配置；执行证据与最终状态见 WORK-LOG 的 LOG01 条目。新增不改变 T01-T15、DEC 和既有 AC 的业务范围。

后续 LOG02-LOG04 仍按日志报告的前置决策单独推进。

## DEC05 分域保留清理（2026-10-25）

- [x] rev17 `c4f7a9b1d2e3` 增加身份、支持、审计、关键词终态时间索引，模型 metadata 与迁移零漂移。
- [x] identity：M/P sessions 30 天、auth challenges 30 天；自然过期、撤销、消费、锁定分别按真实终态时间，被 S 会话引用的平台会话延后删除。
- [x] support：`support_sessions`、已决申请、terminal grants 90 天；删除顺序 session→request→grant，pending 申请不清理。
- [x] audit：租户和平台审计 365 天，只允许由运维 CLI 清理，不开放 HTTP 删除。
- [x] keywords：hit/scan 90 天，规则版本至少 365 天且保护当前版本与仍被 hit 引用的版本。
- [x] `scripts/purge_dec05_retention.py` 支持 identity/support/audit/keywords/all、batch/run 上限和 dry-run。
- [x] 真实 MySQL 合并套件 15 passed；全量后端 693 passed，line 94.69% / branch 83.10%；隔离库 rev16→rev17→check、Ruff、mypy 通过。
- [ ] 生产调度频率、部署地区、备份与恢复演练仍归 OPS-001/T14。

## F05.03-A 连接详情与状态事件（2026-10-29）

- [x] 复用既有 capabilities/events API，在 `/connections` 增加只读详情抽屉，
  展示 mask 号码、状态、最近检查、错误码、version、能力和分页事件。
- [x] supported/unsupported/unverified 原值和中文说明同时展示；error 不回退
  demo，不显示 secret、instanceName、apikey 或原始 provider payload。
- [x] 事件首屏 limit=20，下一页精确复用服务端 cursor；不伪造总数或进度。
- [x] 健康检查 202 后轮询 Job，仅在终态刷新连接/详情；failed/unknown 显示
  error_code，不把 202 或 Job succeeded 错当连接 healthy。
- [x] Admin 全量 286 passed；真实 Evolution `connection_check` Job succeeded，
  provider normalized status=degraded 页面如实显示异常，事件 20+5 条。
- [x] F05.03-A 转 done/connected。
- [ ] 后端事件实时推送、运行日志、外部主动轮询及 connection cancel/retry
  仍后续；REV-045 独立复查已 passed and merged 2026-11-01（登记表 `:80`）；后续项保留。

## F10-A 联系人与同意内核（2026-10-25）

- [x] rev19 `e6b9c1d3f5a7` 增加 `contacts.tags`、`consent_events`、四项 contacts 权限和联系人/同意菜单。
- [x] M-only 联系人列表、创建、详情和 If-Match CAS 编辑；E.164 规范化、租户边界、号码遮罩与 `contacts.pii.read` 完整号码边界已实现。
- [x] 追加式同意历史、未来时间拒绝、grant/withdraw、乱序最终状态推导和 opt-out 抑制已实现。
- [x] API Client 七方法与 `/contacts`、`/consents` 真实页面已接入。
- [x] 真实 Chrome 验证管理员创建/编辑/搜索/标签、grant→withdraw→opt-out，以及只读成员遮罩和隐藏写入口。
- [ ] 公开订阅确认、营销发送和供应商号码注册检查仍未实现；联系人导出已由 F10.03-A 完成。

- [x] REV-016 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。

## F10.01-A 联系人手工导入（2026-10-26）

- [x] rev20 `f7ca0b2d4e61` 新增 `contact_imports`、`contact_import_rows`、`contacts.import` 权限和联系人手工导入菜单；不建立占位 `file_id`。
- [x] M-only 手工创建、版本化 Import/rows、加密有效 E.164、非法原文不落库、PII 双权限和 cursor 已实现。
- [x] 独立 contact import worker 实现校验/应用 Job、租约 generation、权限重验、错误/重复/冲突分类和中途恢复。
- [x] `infra/t03/compose.yml` 增加独立常驻 `contact-import-worker` 服务。
- [x] 冲突决议使用 If-Match；确认使用 source/config hash、If-Match 和持久 Idempotency-Key。
- [x] 应用阶段复用既有联系人，不覆盖名称、标签、source、同意、退订、suppression 或擦除状态；重复确认不重复创建。
- [x] `/contact-imports` 替换固定演示为真实手工导入页；文件上传保持禁用并指向 F10.01-B。
- [x] 真实 Chrome 通过 6 行混合输入、冲突选择、processing 刷新、完成结果和非 PII 遮罩。
- [x] F10.01-C 错误清单下载已由后续切片完成；F10.03-A 联系人导出也已由后续切片完成。

- [x] REV-017 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。

## F10.01-B 文件联系人导入（2026-10-26）

- [x] rev22 `b41f7c9d2e10` 为 `contact_imports` 增加 tenant-bound `file_id`、持久 mapping、source shape 约束和 tenant/file 索引。
- [x] CSV/XLS/XLSX 有界解析：10 MiB、1,000 行、50 列、ZIP 解压预算、公式拒绝、UTF-8 与稳定行级错误码。
- [x] POST `/contact-imports` 与 GET `/contact-imports/files/{id}/columns` 要求 M 会话、`contacts.import`、`files.read`、CSRF 和持久幂等；文件必须同租户、purpose 正确且扫描 ready。
- [x] 文件来源与手工来源共享加密行快照、validation/conflict/apply Job；manual-v1 与 csv/xls/xlsx-v1 hash 分离，旧手工 hash 不漂移。
- [x] `/contact-imports` 增加真实上传、扫描等待、列映射、自定义变量、权限控制和 trace 展示，并保留原 validation/冲突/确认 UI。
- [x] 真实 Chrome 对 CSV、XLS、XLSX 分别完成上传→ClamAV ready→映射→冲突选择→确认→completed→刷新恢复；pending File 返回 `409 FILE_NOT_READY`。
- [x] 最终门禁：Service 763 passed，line 93.14% / branch 80.06%；rev22 往返/check、Ruff、mypy、OpenAPI lock、API Client 38/38、Admin 212/212、typecheck/lint/build 和 Compose 通过。
- [x] F10.01-C 错误清单下载已由后续切片完成；F10.03-A 联系人导出、通用 `/files` 页面、删除/引用/保留也已由后续切片完成。

- [x] REV-019 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。

## F10.01-C / F20.01-B Import 错误清单下载（2026-10-26）

- [x] rev23 `c52a8e0f3d21` 新增 `export_jobs`、`download_tickets`、内部 `files.purpose=export` 和 tenant-bound 索引/外键；迁移 `version` 列延续 MySQL `UNSIGNED`。
- [x] POST `/exports`、GET `/exports/{id}` 和独立 export worker 生成固定 `import_errors` CSV；只导出 error/duplicate/conflict，最多 1,000 行/10 MiB，号码遮罩、UTF-8 BOM、公式前缀转义。
- [x] 导出 File 保留 24 小时；POST `/exports/{id}/download-tickets` 生成最长 60 秒 member/M auth session 绑定 ticket，数据库只保存 SHA-256。
- [x] GET/HEAD `/file-downloads/{ticket}` 每次重验当前租户、成员、认证会话、`contacts.import`、export/File 状态和到期；支持单段 Range，禁止 302、对象存储地址和日志明文 ticket。
- [x] `/contact-imports` 增加真实错误清单下载、Job 轮询、ticket 获取和 trace 错误展示；页面标识更新为 `F10.01-B/C · connected`。
- [x] 真实 Chrome 对 4 行合成 Import 完成 239-byte CSV 下载、BOM/公式防护、HEAD 200、同会话 Range 206 和跨会话 403。
- [x] 自动测试覆盖撤权 403、ticket/export 过期与撤销 410、未知/跨租户 404、worker 权限撤销失败、租约/generation 和 rev23 往返。
- [x] 最终门禁：Service 790 passed，line 93.07% / branch 80.07%；export/ticket 定向 26 passed；OpenAPI、API Client、Admin、Ruff、mypy 和 Compose 通过。
- [ ] 公开下载仍未开放；联系人导出、通用文件页、私有 File ticket、删除和到期清理已由后续切片完成。

- [x] REV-020 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。

## F10.03-A 授权联系人导出（2026-10-26）

- [x] DEC15 冻结 `dataset=contacts`：`contacts.read` 必需，完整号码显式模式额外要求当前 `contacts.pii.read`。
- [x] rev24 `e14b8c7d925a` 将 `export_jobs.dataset` CHECK 扩展为 `import_errors/contacts`，down/up/check 通过。
- [x] 固定字段、tag/source/suppressed 过滤、擦除排除、稳定排序、10,000 行/10 MiB 和 UTF-8 BOM/公式防护已实现。
- [x] Export worker 按 dataset 加载和重验权限；完整号码在创建、worker、ticket、GET/HEAD/Range 都要求当前 PII 权限。
- [x] `/contacts` 增加导出对话框和完整号码权限开关；API Client 增加通用 `createExport`。
- [x] 真实 Chrome 通过遮罩/PII CSV、公式防护、擦除/过滤排除、HEAD 200、Range 206 和跨会话 403。
- [x] 最终门禁：Service 808 passed，line 93.12% / branch 80.19%；API Client 40/40、Admin 215/215、OpenAPI、Ruff、mypy 和 Compose 通过。
- [x] 通用文件页、引用保护、私有删除和到期清理已由 F20.02-A/B1/B2A 完成。

- [x] REV-021 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。

## F20.02-A 私有文件引用保护与安全删除（2026-10-26）

- [x] 冻结 `DELETE /files/{id}`：`files.write`、CSRF、`If-Match`、`Idempotency-Key`，返回 `202 file_delete` Job。
- [x] File DTO 增加 Contact Import/Export 白名单引用；列表支持 `contact_import/export` purpose 与状态过滤。
- [x] 请求阶段拒绝处理中状态和活动引用；同键同 File/version 复用 Job，失败 Job 不被复用。
- [x] 独立 file delete worker 按 Job 租约 generation 复验当前权限、File 版本、状态和引用，再删除私有字节并保留 metadata。
- [x] Contact Import 在读取和最终落库阶段拒绝活动删除 Job，并锁定 File 复验解析时版本/hash/MIME。
- [x] `FilesView.vue` 接入真实列表、引用、权限、CAS 删除、Job 轮询、刷新和 trace 错误；registry 转 F20.02-A connected。
- [x] OpenAPI 锁与生成 TS 类型同步 `FileReferenceView.references` 和 DELETE 路由。
- [x] 真实 Chrome 通过 Contact Import/Export 引用阻断、扫描状态 409、跨租户 404、幂等重放、UI/API 删除和磁盘字节移除。
- [x] Export 到期清理由 F20.02-B1 完成，Contact 本地隐私擦除由 F21.03-B2 完成。
- [ ] 生产清理调度和恢复门槛仍归 OPS-001。

- [x] REV-022 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。

## F20.02-B1 到期 Export File 自动清理（2026-10-26）

- [x] rev25 `f2002b1a` 增加 `(purpose,status,expires_at,id)` 索引和 `FileView.expires_at`；upgrade/downgrade/check 通过。
- [x] 有界选择只处理 File/Export 均到期、owner `export_generate` Job succeeded、状态 ready 的 Export File。
- [x] 系统 `file_delete` Job 使用 `initiator_type=system`，在原 worker 中重验版本、到期、唯一 Export 所有权和引用，不复用成员权限旁路。
- [x] 独立 `file-retention-worker`、dry-run/max-runs/process-jobs CLI 和 Compose 调度已实现。
- [x] `/files` 显示 `expires_at`；只有成功 Export 且到期时显示“已到期，等待清理”，owner pending 不误报。
- [x] 真实 Chrome/CLI：dry-run 选 1；正式清理 1；到期对象字节消失；未到期、Contact Import、owner pending 对象均保留。
- [ ] Contact 本地隐私擦除已由 F21.03-B2 完成；文件配额、preview/缩略图和备份副本删除仍未实现。

- [x] REV-023 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。

## F20.02-B2A 私有 File 下载票据（2026-10-27）

- [x] DEC16：Contact Import raw File 要求 files/import/PII；Export 继续按 owning dataset 权限。
- [x] 复用 `download_tickets`，统一 File ticket 签发和 GET/HEAD/Range 授权，无新 migration。
- [x] 新增 `POST /files/{id}/download-tickets`、`api.createPrivateFileDownloadTicket` 和 `/files` 私有下载入口。
- [x] 跨 member/session、跨租户、撤权、非 ready、活动删除、到期和存储缺失均有测试。
- [x] 真实 Chrome：42-byte 完整下载、Range 206、缺 PII 403、新会话复用 403。
- [x] 最终门禁：Service 845 passed，line 92.85% / branch 80.10%；rev25 check、OpenAPI 双跑、API Client 42/42、Admin 224/224、typecheck/lint/build、Ruff、mypy 139 文件和 Compose 通过。
- [ ] Contact 本地隐私擦除已由 F21.03-B2 完成；文件配额、preview/缩略图、公开分享和 K/S/P 下载仍未开放。

- [x] REV-024 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。

## F20.03-A 公告发布核心（2026-10-27）

- [x] rev26 `a4d7e9c1b260` 新增 `announcements`、`announcement_audiences`、`announcements.read/write` 权限和公告菜单；upgrade→downgrade→upgrade→check 通过。
- [x] M-only 公告列表/详情/组织选择、幂等草稿创建、CAS 编辑、发布和停用；正文按安全纯文本展示。
- [x] 每条公告要求至少一个去重、同租户、启用组织；发布要求到期时间晚于服务端当前时间，DELETE 只停用并保留历史。
- [x] `/announcements` 从演示页切换为真实 API 页面，支持权限控制、草稿/发布/到期状态、trace 错误和无 demo fallback。
- [x] 真实 Chrome：草稿→发布 v2→编辑 v3→停用 v4；只读成员无写入口；跨租户 404；HTML 只作为文本显示。
- [x] 最终门禁：Service 859 passed，line 92.87% / branch 80.09%；rev26 check、OpenAPI 双跑、API Client 43/43、Admin 229/229、Ruff、mypy 144 文件和 Compose 通过。
- [ ] 字典已由 F20.03-B 完成；平台全局公告、附件、公开投递和公告分析仍未实现。

- [x] REV-025 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F20.03-B 字典值管理（2026-10-27）

- [x] rev27 `b5e8f0d2c361` 新增 `dictionaries` 表、`dictionaries.read/write` 权限和字典菜单；upgrade→downgrade→upgrade→check 通过。
- [x] 固定 `contact_source/service_region/customer_tier` 类别；code 归一化小写且 category/code 创建后不可修改。
- [x] M-only 列表/详情、幂等创建和 label/enabled CAS；tenant+category+code 唯一，跨租户/未知 404，旧版本/重复 code 409。
- [x] `/dictionaries` 从演示页切换为真实 API 页面；移除伪 referenceCount 和“历史引用”抽屉。
- [x] 真实 Chrome：`Offline_Event→offline_event`、改名、停用/启用 v4、重复 code/旧版本 409、只读隐藏和跨租户 404。
- [x] 最终门禁：Service 873 passed，line 92.83% / branch 80.11%；rev27 check、OpenAPI 双跑、API Client 44/44、Admin 233/233、Ruff、mypy 149 文件和 Compose 通过。
- [ ] 真实消费方历史快照、平台全局字典和任意类别仍未实现。

- [x] REV-026 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F21.01-A 租户审计只读查询（2026-10-27）

- [x] rev28 `d2a7f9c4e610` 新增 action 查询索引、`audit.read` 和审计菜单；`audit.read` 纳入管理员 MFA 语义，restricted 会话裁剪。
- [x] M-only `GET /audit-logs` 支持 actor/action/from/to/result/limit/cursor；tenant 从会话取得，cursor 绑定 tenant 与过滤条件。
- [x] DTO 只返回白名单字段；读侧对 legacy JSON 再次丢弃 token/cookie/authorization/secret 等禁止键。
- [x] `/audit-logs` 从演示页切换为真实 API 页面；无修改、删除、审计清空或导出入口，无权限不回退演示数据。
- [x] API Client、OpenAPI lock、生成 TypeScript、frontend registry 和 runtime demo 清理同步；F21 其余页面保持 demo-only。
- [x] 真实 Chrome：审批 201 → audit 页面过滤 1 行；只读成员可见；无权限 403；跨租户 0 行；敏感值缺席；截图与 JSON 已归档。
- [x] 完整 Service 882 passed，line 92.88% / branch 80.15%；rev28 往返、OpenAPI 双跑、API Client 45/45、Admin 238/238、全 workspace 门禁、Ruff、mypy 153 文件和 Compose 通过。
- [ ] 权限变更、认证失败及通知日志/重试已由 F21.01-B/C/D 完成；真实 SMTP smoke 和运行日志仍待完成。

- [x] REV-027 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F21.02-A 租户 Job 只读查询（2026-10-27）

- [x] rev29 `e3b8a1c5d720` 新增三个 Job 列表索引、`jobs.read` 和 Job 菜单；权限纳入管理员 MFA，restricted 会话裁剪。
- [x] M-only `GET /jobs` 支持 status/kind/from/to/limit/cursor；tenant 从会话取得，cursor 绑定 tenant 与过滤条件。
- [x] 现有 `GET /jobs/{id}` 保持当前租户会话可读，不因新增 `jobs.read` 破坏邀请、导出、文件和连接流程的 `status_url`。
- [x] Job DTO 继续使用白名单，不返回 tenant/initiator/lease/payload/secret；本切片无 cancel/retry/delete/clear。
- [x] `/jobs` 从演示页切换为真实列表、过滤、分页和详情；不伪造 total 或进度百分比，无权限不回退演示数据。
- [x] API Client、OpenAPI lock、生成 TypeScript、frontend registry 和 runtime demo 同步；F21 运行日志/通知/隐私保持 demo-only。
- [x] 真实 Chrome：邀请发放生成 succeeded Job；列表过滤/详情正常；无 jobs.read 的成员仍可读取旧 status_url；列表 403、跨租户空列表/404；无 mutation 控件。
- [x] Service 完整运行 888 passed；旧审核台账断言更新后单项通过，当前总计 889。line 92.91% / branch 80.23%；rev29 往返、OpenAPI 双跑、API Client 46/46、Admin 241/241、全 workspace 门禁、Ruff、mypy 153 文件和 Compose 通过。
- [ ] 本地取消/重试/租约恢复、消息 unknown 对账和平台 Job 读取已由后续切片完成；外部取消/通用重试、人工补账和完整平台命令仍未开放。

- [x] REV-028 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F21.02-B 待领取 Job 取消（2026-10-27）

- [x] rev30 `f4c9b2d6e831` 新增 `jobs.cancel`，纳入管理员 MFA 语义并从 restricted 允许集排除。
- [x] M-only `POST /jobs/{id}/cancel` 要求 CSRF、精确 If-Match、tenant-bound 行锁和 pending/no-lease 双条件。
- [x] 成功只把 Job 迁移为 cancelled 并递增 version；stale、非 pending、已租约和跨租户拒绝路径均有测试。
- [x] `/jobs` 只对有权限的 pending 行显示取消入口，确认文案限定为 worker 领取前，并以服务端响应更新行。
- [x] 真实 Chrome：pending file_scan -> cancelled v2；worker claim 为空、File 不变、stale 409、reader 403、跨租户 404、无 retry 入口。
- [x] Service 894 passed；API Client 47/47、Admin 244/244、全 workspace 构建和类型检查通过；全量 coverage line 92.98% / branch 80.31%。
- [ ] 安全内部重试、在途取消和本地租约恢复已由 F21.02-C/D/F-A 完成；外部取消/通用重试和人工补账仍未开放。

- [x] REV-029 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F21.02-C 安全内部 Job 重试（2026-10-28）

- [x] 用户批准计划并要求记录并开始；冻结不可变源 Job、子 Job 谱系、五个本地 kind 白名单和外部 unknown 排除边界。
- [x] rev31 `a6f1c8d2e947` 新增 `jobs.retry`、`retry_of_job_id`、唯一 lineage 约束和 DTO 字段。
- [x] 实现五类资源重置、原发起人权限复验、job.retry 审计和失败终态归一化。
- [x] 实现带 CSRF、If-Match 和 Idempotency-Key 的 `POST /jobs/{id}/retry`。
- [x] 接入 API Client、`/jobs` 确认 UI 和 frontend registry。
- [x] 完成真实 Chrome、Service 922 passed、coverage line 93.17% / branch 80.39%、迁移往返和 OpenAPI 双跑。
- [x] F21.02-C-H 修正 200/202/428 契约与 24 小时重放窗口，并发同 key 收敛到同一 child，过期 key 清理但仍拒绝第二 child。
- [x] 补齐五类资源指针/状态/到期、原发起人停用、审计失败回滚、API 头格式、不同 source version、unknown source 和 restricted 会话回归；retry policy/API 42 passed。
- [x] 硬化最终门禁：Service 941 passed，line 93.21% / branch 80.56%；OpenAPI 双跑 SHA-256 `e611bff01fbd7f167a9babc0d2af651b0c7c17f01ce320e2d075eb6cae43d090`；Ruff、mypy 154 文件、Alembic、`pnpm check`、Compose 和 diff check 通过。
- [ ] 本地在途取消/租约恢复和精确 ID 消息对账已由后续切片完成；外部通用重试、人工补账和剩余平台命令仍未开放。

- [x] REV-030 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F21.02-D 本地 running/retrying Job 取消（2026-10-28）

- [x] rev32 `b7c2d9e3f104` 新增 `cancel_requested_at/by`、本租户成员复合 FK、Job DTO 字段和迁移往返。
- [x] pending/retrying 立即取消；五类本地 running Job 返回 202 并持久化停止请求；重复当前版本不增加 version。
- [x] file/import/export/keyword worker 在领取和处理提交前检查取消；到期租约只完成取消；contact apply 回滚未提交联系人。
- [x] `/jobs`、API Client、生成类型和 frontend registry 接入权限感知取消、202 提示和 `cancel_requested_at` 状态。
- [x] 真实 Chrome：running v1 → 请求 v2；重复 202 v2；worker 后 cancelled；File failed/`FILE_SCAN_CANCELLED`；无 retry child；外部 409、reader 403、跨租户 404。
- [x] 完整 Service 961 passed，line 93.18% / branch 80.68%；API Client 49/49、Admin 252/252、Ruff、mypy 155 文件、Alembic、全 workspace、Compose 和 OpenAPI 双跑通过。
- [x] F21.02-D 转 done/connected。
- [ ] 本地恢复、unknown 消息对账、外部连接恢复和平台只读链路已有后续验收；外部取消/通用重试、人工补账和剩余平台命令仍未开放。

- [x] REV-031 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F21.03-A 隐私请求复核与 pending Job 事务（2026-10-28）

- [x] rev33 `c8d3e0f2a501` 新增 `privacy_requests`、decision shape CHECK、
  requester/decider/Job 复合外键、唯一 Job 关联和列表索引。
- [x] 新增 `privacy.review`、`privacy.approve` 和 `menu.privacy`；两项权限要求
  MFA，restricted 会话不保留。
- [x] M-only 创建/列表/详情/批准/驳回；创建使用持久幂等键，同意图重放 200。
- [x] 批准在请求行锁内拒绝 self-approval，并同事务创建唯一 pending
  `privacy_export` / `privacy_erase` Job；驳回只记录原因且零 Job。
- [x] 审计 create/approve/reject；Contact-only 主体，visitor/site_identity
  在 T09 来源完成前返回 409。
- [x] API Client、OpenAPI、生成 TypeScript、`/privacy` 真实页面和 registry
  同步；页面保留只读恢复手册，无 demo fallback 或执行入口。
- [x] 真实 Chrome：申请零 Job；他人批准一 pending 擦除 Job；驳回零 Job；
  stale 409、self 403、unsupported 409、跨租户 404、reader/restricted 403。
- [x] privacy API 6 passed、rev33 往返 2 passed、Service 970 passed、
  coverage line 93.03% / branch 80.36%、OpenAPI/Client/Admin、Ruff、mypy、
  Alembic、Compose 和 `pnpm check` 通过。
- [x] F21.03-A 转 done/connected。
- [ ] Contact 本地导出/擦除 worker 已由 F21.03-B1/B2 完成；visitor/site identity、平台主体、对象存储/缓存及生产备份处理仍未完成。

- [x] REV-032 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F21.03-B1 Contact 隐私导出执行（2026-10-28）

- [x] rev34 `d9e4f1a2b603` 将 `export_jobs.dataset` 扩展为
  `privacy_contact`，并回填既有 approved privacy export 工件。
- [x] approved export 请求同事务创建 `privacy_export` Job 和唯一
  `ExportJob`；erase 保持无导出工件。
- [x] 独立 `privacy_worker` 使用 lease/generation、approved/Job/Export/
  Contact/approver 权限复核，失败落稳定 error_code。
- [x] 生成有界 `contact-privacy-export-v1` JSON：Contact、identities、同意、
  会话、文本和关键词命中；上限 1,000/10,000/10,000/10 MiB。
- [x] File 复用私有存储、24 小时到期、60 秒同 M session ticket 和 retention；
  通用 `/files` 隐藏隐私导出文件。
- [x] 新增导出状态与 ticket API、API Client 和 `/privacy` 状态/下载 UI；
  仅 requester/approver 可下载。
- [x] 真实 Chrome：worker 生成 2,692-byte JSON，2 条消息、1 个命中，
  跨租户数据排除；requester/approver 200，其他 reviewer/新会话 403。
- [x] Service 全量 992 passed，line 93.02% / branch 80.22%；rev34 3、
  报告 4、worker/retention 10、API 4、OpenAPI/Client/Admin、Ruff、mypy、
  Alembic 和 Compose 门禁通过。
- [x] F21.03-B1 转 done/connected。
- [ ] Contact 本地擦除已由 F21.03-B2 完成；附件字节导出、visitor/site identity、平台主体、对象存储/缓存和生产恢复仍未完成。

- [x] REV-033 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F21.03-B2 Contact 隐私擦除执行（2026-10-28）

- [x] rev35 `b7e2c4d6f8a1` 新增 erased receipt/file task、tenant-bound
  FK/unique、phase/status 约束和有成功 receipt 时拒绝 downgrade。
- [x] tenant-bound preflight 汇总 Contact 域/Import/Inbox/File；active
  Import/export、未知外发、非文本媒体、未知 File 和超过 200 Files
  fail-closed。
- [x] File 阶段删除派生字节、迁 `deleted`、撤销 ticket；FileNotFound
  幂等，存储失败保留 ready 并写稳定错误。
- [x] 数据库事务删除 identities/同意/会话/消息子表/关键词；Import 行、
  Inbox payload 和 PrivacyRequest reason 脱敏；Contact 保留无 PII tombstone。
- [x] 独立 `privacy_erase_worker` 实现 lease/generation、权限复核、内部 File
  重试、最终事务、成功/失败审计和 Compose 服务。
- [x] `GET /privacy-requests/{id}/erase`、API Client、`/privacy` 状态/计数/
  远端副本提示和 registry 接入；无 retry/cancel/download。
- [x] 真实 Chrome/MySQL/磁盘：2 Files 删除、主体 404、Import/Inbox/reason
  脱敏、非主体保留、跨租户 404、页面无 mutation controls。
- [x] Service 完整 1012 passed，最终 coverage line 92.87% / branch 80.07%；
  API Client 52、Admin 260、OpenAPI 双跑、Ruff、mypy 168、Alembic、Compose。
- [x] F21.03-B2 转 done/connected。
- [ ] Provider 远端副本、备份物理改写、visitor/site identity 和生产恢复门槛仍未完成；T14-A 仅完成隔离测试库恢复。

- [x] REV-034 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F21.02-E unknown 消息对账（2026-10-28）

- [x] 漂移评估后收敛范围：不新增 migration、Job kind、对账表、retry 或人工
  标记发送接口。
- [x] 新增 `message_reconciliation` 与独立 `message_reconciliation_worker`；
  默认 120 秒、batch 200，支持 `--once`、`--interval` 和
  `--older-than-seconds`，并加入 Compose。
- [x] stale same-generation `submitting` 原子转 unknown/`worker_lease_lost`；
  attempt 封口，reservation 转 `reconciliation_required`，bucket 保持预留。
- [x] 可信 external ID 或合法 UUID correlation 精确匹配
  tenant+connection+outbound intent；成功证据 consumed，确认失败 released。
- [x] submitting 在途回执封口 attempt；delivered/read 后迟到 failure 不回退；
  跨 connection/tenant、非法 correlation、queued 误推进和 replay 均零越界。
- [x] `/conversations` 显示“提交中/待对账”，提示不会自动重发，且无 retry
  或重发控件。
- [x] 真实 Chrome/MySQL：两个 stale submitting → 两个待对账；一条可信 READ
  回执后 read/consumed，另一条保持 unknown/reconciliation_required；
  最终 bucket `reserved=1 / consumed=1`。
- [x] Service 全量 1030 passed + 3 边界回归；聚合 coverage
  line 92.73% / branch 80.02%；Ruff、mypy 170、Alembic、`pnpm check`、
  Compose 和 diff check 通过。
- [x] F21.02-E 转 done/connected。
- [ ] 精确 provider ID 主动对账、通知受控重试和 T14-A 本地恢复已有后续验收；无 external ID 的安全恢复、人工补账及生产恢复仍未完成。

- [x] REV-035 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F21.02-F-A AC21.02 本地 Job 恢复证据（2026-10-28）

- [x] 漂移修正后不新增 migration、API、权限、状态、worker 或统一五次重试；
  只补五类已支持本地 Job 的恢复证据。
- [x] `file_scan`、Contact validation/apply、`export_generate`、
  `keyword_scan` 各用两个独立 Session 竞争过期 Job；每例仅一个 claim 成功，
  attempt/generation 只递增一次。
- [x] Contact validation/apply 与 Export 在 generation 被推进后，旧 worker
  返回 false 且零 ready/completed/File 写入。
- [x] 权限撤销、取消先到、replay、retry lineage 和终态不可重新领取引用既有
  回归矩阵，不重复开发同一机制。
- [x] 目标本地 Job 文件 20 passed；真实 Chrome 读取五类 succeeded Job，
  计数正确、无 mutation 控件、无敏感值。
- [x] Full 首跑 1038 passed + 旧审核台账断言；更新 REV-036 后断言复跑通过；
  coverage line 92.75% / branch 80.15%。
- [x] F21.02-F-A 转 done/connected（证据收口，不是新运行时功能）。
- [ ] 外部连接恢复、通知日志/受控重试、平台只读链路和 T14-A 本地恢复已有后续验收；外部取消/通用重试、运行日志及生产恢复仍未完成。

- [x] REV-036 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F21.02-G 外部连接 Job 恢复（2026-10-29）

- [x] 用户批准“外部连接 Job 恢复与并发硬化”计划，范围只覆盖
  `connection_check` / `connection_revoke`，不新增外部 cancel/retry API。
- [x] Job claim 提交 60 秒租约、`lease_generation` 和 version；旧 generation
  不得提交结果，同一连接只允许一个 live lease。
- [x] 领取和 provider I/O 前复核发起成员 active 与当前
  `connections.update/revoke` 权限。
- [x] check 暂态失败最多五次；明确 4xx 终止；revoke 网络/5xx/无效响应和
  running 死亡落 `EXTERNAL_RESULT_UNKNOWN`，不自动二次 logout。
- [x] Evolution `open/active` 归一到 active，`connecting/close` 归一到
  verifying/degraded；后台连接状态变化递增 connection version。
- [x] `/jobs` 展示安全错误文案且对外部 connection Job 不提供 cancel/retry。
- [x] 真实 Chrome 验证 unknown 文案、无 mutation 控件、跨租户隔离和
  cancel/retry 直调均 409。
- [x] 真实 Evolution smoke 完成只读 connection check，provider 写调用为 0。
- [x] 最终 Service 1162 passed；connection 集成 37 passed、JobsView 13 passed；
  coverage line 92.68% / branch 80.20%；Ruff、mypy 186、Alembic、
  `pnpm check`、Compose、JSON 和 diff check 通过。
- [ ] Provider 主动消息对账和平台只读/DNS worker 已由后续切片完成；人工 unknown 补账及剩余平台命令仍未开放。

- [x] REV-041 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F21.02-H1A Platform Job 只读基础（2026-10-29）

- [x] rev39 `b8f3d1a6c942` 新建 global `platform_job_runs`，不包含 tenant、
  retry 或 cancel 字段，并增加 created/status/kind 三个列表索引。
- [x] 新增 `platform.jobs.read` 并授予内置 `platform_admin`。
- [x] P-only `GET /platform-jobs`、`GET /platform-jobs/{id}` 支持 status/kind/
  time/limit/cursor；DTO 不返回发起人、租约或秘密。
- [x] tenant/platform Job 使用相同 UUID 仍按物理表隔离；M/S/K 访问 401，
  P 缺权限 403，未知 ID 404，命令路径未挂载。
- [x] OpenAPI 锁与生成 TypeScript 已更新，仅新增两条 P GET。
- [x] 全量产品测试 1166 passed；唯一旧审核分支断言独立修复后，最终
  审核/Platform-Job/契约定向 37 passed。Coverage line 92.72% / branch
  80.20%；Ruff、mypy 191、Alembic、`pnpm check`、Compose、JSON 和 diff
  check 通过。
- [ ] P 只读页面和域名验证 worker 已由 H1B/H1C-A 完成；通用平台创建/cancel/retry/delete 仍未开放。

- [x] REV-042 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F21.02-H1B Platform 任务页面（2026-10-29）

- [x] API Client 新增 `listPlatformJobs` / `getPlatformJob`，完整 Client
  55 passed。
- [x] 新增 P-only `/platform-jobs` 页面，使用 `platformAuthStore` 和
  `platform.jobs.read`；无 M/S/K fallback。
- [x] 列表、状态/类型/时间筛选、cursor 分页、详情和 trace 错误已接入；
  null resource URL 只显示非链接文本。
- [x] catalog、router、integration registry 转 F21.02-H1B connected；
  页面/registry/route 24 passed。
- [x] 真实 Chrome 完成 P 登录、列表/详情、无权限提示、P→M 401 和无 mutation
  控件验证；全 workspace、Ruff、mypy 191、Alembic、Compose、JSON、diff 通过。
- [ ] 域名验证 worker 已由 H1C-A 完成；通用平台创建/cancel/retry/delete 仍未开放。

- [x] REV-042 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F21.02-I Provider 主动消息对账（2026-10-29）

- [x] 真实 Evolution v2.3.7 能力探测确认可按精确 provider message key ID
  查询 `MessageUpdate`；空条件和无效请求可能返回最近 50 条，adapter 必须
  拒绝空外部 ID 并校验唯一匹配 record。
- [x] `sendText` 无客户端 correlation 字段；本切片只处理数据库已有
  `external_message_id` 的 unknown outbound 文本，禁止按号码、正文、时间或
  provider DB 内部行 ID 猜测。
- [x] adapter 只投影外部 ID 和 accepted/delivered/read/failed 状态；正文、
  remote JID、push name、context 和原始响应不进入领域结果或日志。
- [x] 复用 `messages.next_attempt_at` 做 batch≤100、默认 20、300 秒退避的
  `FOR UPDATE SKIP LOCKED` 领取；无 migration、API、权限或 Job kind。
- [x] provider 证据在 tenant+connection 锁内应用；read > delivered >
  accepted，纯 failed 才释放 reservation，空结果/故障/连接失效保持
  `reconciliation_required`，永不重发。
- [x] 受影响域回归 91 passed；定向行/分支覆盖 63 passed，
  line 93.58% / branch 88.78%；Ruff、mypy 191 和真实 MySQL 通过。
- [x] 真实 Evolution 只读查询把已知外部 ID 推进为 read/consumed；未知 ID
  保持 unknown/reconciliation_required；provider 写 0。
- [x] 真实 Chrome：已读/待对账状态正确，无 retry/重发按钮，截图与 JSON
  已归档。
- [x] F21.02-I 转 done/connected。
- [ ] 人工 unknown 补账、平台 Job、没有 external ID 的响应丢失恢复和通用
  retry 继续后续；REV-043 独立复查已 passed and merged 2026-11-01（登记表 `:78`）；后续项保留。

## F21.02-H1C-A 域名验证 Platform Job worker（2026-10-29）

- [x] P verify 端点从租户 `job_runs` 占位行迁移到 global
  `platform_job_runs`；同域同版本 active Job 复用，已验证域 409。
- [x] `JobView.status_url` 切到 `/api/v1/platform-jobs/{id}`，现有 Client
  方法保持兼容；平台页面真实展示 pending/running/retrying/succeeded/failed。
- [x] 标准库 UDP DNS adapter 只查询精确 host TXT，限制 nameserver fallback、
  timeout、response/record/value 大小，不访问 HTTP URL。
- [x] DB 保存 token SHA-256；worker 剥离 `wa-domain-verification=` 后常量时间
  比较。真实验收发现并修复了完整展示值误参与哈希的问题。
- [x] 独立 `platform_job_worker` 以 60 秒租约和 generation/fence 领取，DNS
  I/O 前后分事务；成功原子启用 domain，五次失败耗尽落
  `DNS_RETRY_EXHAUSTED`。
- [x] 自动化：定向 72 passed，line 90.60% / branch 83.33%；Admin 全量
  281 passed；Ruff、mypy 195、Compose 通过。
- [x] 真实回环 UDP DNS + Chrome：success job/domain 成功启用，failure job
  五次耗尽且 domain 保持未验证；页面无 mutation 控件。
- [x] F21.02-H1C-A 转 done/connected。
- [x] H1C 新增 global `platform_idempotency_records`、独立
  `platform.jobs.cancel/retry`、成对取消字段和唯一 child lineage。
- [x] P-only cancel 支持 pending/retrying 立即取消、running 持久请求和当前版本
  重放；worker 在 DNS 前后及过期租约路径响应取消。
- [x] 仅 `DNS_RETRY_EXHAUSTED` 可安全重试；复验 active 原 P 发起人及
  `platform.tenant.update`，child 继承原发起人/domain/version，24 小时幂等。
- [x] API Client、`/platform-jobs` 取消/重试控件和真实 Chrome/MySQL 验收通过。
- [x] ordinary verify 与 retry 共用 domain-first 锁和活动 Job 检查；disabled
  User、撤权及 worker DNS/激活前复验 fail closed。
- [x] 取消保持业务计数并以 `JOB_CANCELLED` 表示非失败终态；平台取消审计填写
  可解析的租户。
- [x] Platform Job 列表/详情返回服务端 `has_retry_child`，筛选/刷新不依赖当前页
  是否包含 child。
- [x] F21.02-H1C 转 done/connected。
- [ ] 通用 Platform Job create/delete、域名删除/公开发布和租户自定义
  nameserver 明确继续后续；REV-044 已于 2026-11-01 技术复查通过并合入 `main`。

## F21.02 人工 unknown 消息补账（2026-11-03）

- [x] rev42 新增不可变 `message_reconciliation_records`、tenant+message 唯一、
  target/evidence CHECK、同 tenant message/actor 复合 FK 与
  `messages.reconcile` 权限。
- [x] M 消息视图从待对账预留批量派生 `reconciliation_required`；K
  `ApiMessageView` 不暴露该字段。
- [x] 事务服务覆盖 accepted/delivered/read/failed、consume/release、消息
  version、observed_at 窗口、同 key/hash replay、不同 hash 409、审计回滚、
  并发锁和跨租户 404。
- [x] M-only HTTP 命令要求 MFA、CSRF/Origin、If-Match 和 Idempotency-Key；
  成功返回 `private, no-store` 与当前消息 ETag。
- [x] OpenAPI lock、手写 OPENAPI-31、API-CONTRACT、生成 TypeScript 和
  `reconcileMessage` Client 方法同步；无契约漂移。
- [x] `/conversations` 增加受控人工补账抽屉；只在服务器资格为 true 且具备
  权限时显示，成功只替换响应消息，无重发、原始证据或 demo fallback。
- [x] 定向 30 passed、Client 57 passed、ConversationsView 17 passed；
  `pnpm check` 全 workspace 通过；真实 Chrome/MySQL 与截图证据完成。
- [x] 最终 CI 隔离 MySQL 全量后端 1330 passed，line 92.89% / branch 80.94%；
  frontend 2m09s；Ruff、mypy 197、Alembic 往返/check、JSON 和 diff check
  通过，[run 41621249551](https://github.com/BiaogeAI002/whatapp/actions/runs/41621249551)。
- [x] REV-048：CHANGES_REQUESTED → Important-1/2/3 与 Minor 修复 → 窄范围复审 PASS；PR #12（`9ffd8ae`）已合并 `main`。通用 Platform Job create/delete、provider 远端删除、备份回写和批量补账仍排除。

## F21.01-B 权限变更审计（2026-10-28）

- [x] 复用现有 `audit_logs`，新增 `role.create`、`role.update`、
  `member.roles_changed`、`member.status_changed` 写侧 allowlist。
- [x] 角色创建/修改由当前 M actor 写安全 name/permission_codes/enabled
  before/after；空 PATCH 不写，审计失败回滚角色变化。
- [x] 成员 role_ids/status 实际变化写独立审计；同时变化共享 request trace；
  display_name/organization-only 修改不写；审计失败回滚成员和角色绑定。
- [x] 邀请接受授予角色写 `member.roles_changed`；审计失败回滚邀请消费、
  成员、用户和角色绑定。
- [x] `/audit-logs` 继续用原查询、权限、cursor 和读侧脱敏边界，无新 API。
- [x] 真实 Chrome 清除 `files.write` 并停用角色后，role.update 安全差异可见；
  JOB 权限撤销执行证据继续引用文件、Import、Export 和 Keyword worker 回归。
- [x] 角色/成员完整集成 77 passed、邀请 19 passed；全量 Service 1048
  passed；coverage line 92.77% / branch 80.28%。
- [x] F21.01-B 转 done/connected。
- [ ] 认证失败审计、平台审计查询和通知日志/受控重试已由 F21.01-C/D 完成；真实 SMTP smoke、审计导出和角色历史恢复仍未完成。

- [x] REV-037 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F21.01-C 认证失败审计（2026-10-29）

- [x] 平台审计 writer 新增 `auth.login_failed`、`auth.mfa_failed`、
  `auth.rate_limited`；actor 固定为 system，metadata 仅含 realm/stage/reason。
- [x] 租户/P 密码失败、停用/锁定原因和 MFA 无效码/挑战失效写入审计；
  计数或 challenge attempts 与审计同事务，审计失败整体回滚。
- [x] rev36 `e2101c8f4a2b` 新增 `platform_audit_logs(action,created_at,id)`
  索引并完成 downgrade/upgrade/check。
- [x] P `GET /platform-audit-logs` 实现 `platform.audit.read`、过滤/游标、
  白名单 DTO、读侧秘密键过滤、M/S/K 拒绝和 `private, no-store`。
- [x] API Client、`/platform-audit-logs` P 页面、registry 和只读
  action/tenant/time/result 过滤接入；无删除、清空、导出或登录重试。
- [x] 真实 Chrome/MySQL 生成租户密码、租户 MFA、P 密码和限流事件，P MFA
  登录后完成页面过滤与 trace 验证；页面/API 无原始身份或秘密。
- [x] Service 全量 1067 passed；coverage line 92.77% / branch 80.30%；
  Ruff、mypy 174 source files、Alembic、`pnpm check`、Compose、JSON 和
  diff check 通过。
- [x] F21.01-C 转 done/connected；通知日志和受控重试已由 F21.01-D 完成，真实 SMTP smoke 仍未运行。

- [x] REV-038 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## F21.01-D 通知记录与受控重试（2026-10-29）

- [x] DEC07-A 冻结邮件优先、SMTP 协议适配器、开发/测试 capture provider；
  短信/OAuth/翻译/出口继续延期。
- [x] rev37 新增 `notification_deliveries` 与 `notification_attempts`，
  分离可变投递状态和不可变尝试事实。
- [x] 邀请和密码重置同事务写入短时加密通知载荷；载荷不进入 API、审计或普通日志。
- [x] 独立 `notification_worker` 区分 accepted/failed/unknown；最多三次自动尝试，
  unknown 与过期载荷禁止重发。
- [x] `GET /notification-logs`、详情和受控 retry API；retry 要求 MFA 权限、
  CSRF、If-Match 与 Idempotency-Key。
- [x] `/notification-logs` 接入真实 API，补忘记密码/重置密码页面。
- [x] 使用 capture provider 完成真实 Chrome、自动化、迁移和全量门禁。
- [ ] 真实 SMTP 凭证 smoke 未提供前保持未运行，不宣称真实邮件送达。

- [x] REV-039 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## T14-A 本地备份与隔离恢复（2026-10-29）

- [x] 新增 test-only MySQL dump、私有文件 snapshot、确定性 SHA-256 manifest
  和分块 AES-256-GCM 认证加密。
- [x] restore 仅允许新 `_test` schema 与空目录，要求显式
  `--workers-stopped`，不启动任何 worker/provider。
- [x] 验证 migration head、关键表计数、external state、文件集合/大小/hash；
  失败时删除新建目标 schema。
- [x] 截断密文、错误 passphrase、路径穿越、文件 hash 变化、重复目标和
  production-like schema 均 fail-closed。
- [x] 真实 Docker MySQL/文件验收：2 会话/2 消息、1 FileRecord+私有字节和
  1 pending Job 保持；accepted/pending/unknown 保持，unknown
  `next_attempt_at=null`；源写入停止显式确认；本地备份+恢复 2.296 秒。
- [x] T14-A local accepted；生产 RPO/RTO、备份调度、对象存储、告警、跨区域
  恢复和 T02-T12 冻结后的最终演练仍归 OPS-001/T14。

- [x] REV-040 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## 2026-11-01 REV-025–042 技术补审

本批覆盖公告/字典、审计、Job 读取/取消/重试/恢复、隐私导出/擦除、通知、备份、连接/平台 Job 共 18 项。逐项发现与最终门禁见[技术补审报告](REV-025-042-TECHNICAL-REVIEW.md)，当前状态以[审核登记表](REVIEW-APPROVAL-REGISTER.md)为准。历史 local accepted、independent review pending 和未合并说明仅记录当时状态，不覆盖本次结论；完整 T12/T14、真实 SMTP 与 OPS-001 不由技术补审自动转 done。

## F11.01-A 模板读取与 Campaign 草稿预检（2026-11-03）

- [x] rev43 `f1101a2c4d6e` 新增模板、Campaign、validation 与 recipient
  事实表，四项权限和两个 M 菜单；独立 schema 迁移 roundtrip/check 通过。
- [x] M 模板列表/详情及 `message_template_sync` Job；Evolution v2.3.7
  `templates=unsupported` 明确失败，不写模板、不伪造 approved。
- [x] M Campaign draft create/list/get/patch；approved 同租户同连接模板，
  tags 内 OR、tags/contact_ids/import_id 间 AND，Import 仅 selected。
- [x] 闭集逐人变量、异步 `campaign_validate`、60 秒 lease/generation、
  campaign version/hash fence、发起人当前权限复验和原子 recipient 替换。
- [x] 15 分钟 HMAC validation token，数据库只存 SHA-256；Job succeeded、
  version/hash 未变且未过期时才允许读取结果。
- [x] `/campaigns` 接入模板选择、诚实同步错误、draft、受众/变量和预检结果；
  独立 `/message-templates` 页面接入真实 list/sync、审批、语言、版本、变量
  与诚实失败 Job。
- [x] 真实 Chrome/MySQL：approved/rejected 模板、sync failed
  `PROVIDER_CAPABILITY_UNSUPPORTED`、eligible 1、suppressed 1、
  `VARIABLE_MISSING(first_name)` 1、tenant B Campaign 0。
- [x] 最终门禁：F11.01-A 定向 27 passed；隔离 MySQL 全量后端 1423 passed、
  line 92.61% / branch 80.40%；Admin 329、API Client 60；Ruff、mypy 217、
  迁移单 head/check、`pnpm check` 和真实 Chrome/MySQL 通过；
  [ci-full 41772235250](https://github.com/BiaogeAI002/whatapp/actions/runs/41772235250)
  backend 1423 passed / 36:52、frontend 2:37。
- [x] F11.01-A 转 done/connected；完整 F11.01/AC11.01 未关闭。
- [ ] schedule、send、pause/resume/cancel、recipient/report、媒体和带媒体
  预设继续后续。该切片历史验收后，REV-050 已独立复评通过并随 Wave-1 合入 `main`。

## F11.01-A 收件人预览与无媒体内容预设（2026-11-04）

- [x] 合并 `feat/f11.01-recipient-previews` 与
  `feat/f11.01-content-presets`；不新增 F/AC/Task 编号，不改 `main`。
- [x] 收件人预览只读当前未过期、hash 未失效的 validation 物化结果；要求
  `campaigns.read + contacts.read + messages.read`，输出脱敏号码、固定变量、
  缺失原因和 snapshot_hash；cursor 绑定当前 tenant/campaign/config/filter
  与物化 anchor。
- [x] 新 validation 启动清空旧 hash；失败重验证不能让旧预览恢复；预览、
  分页和错误路径不产生 message/delivery/quota/provider Job。
- [x] rev `f1101c7d4e2a` 新增 tenant-local `content_presets` 与 Campaign
  复合外键；预设无媒体、名称租户内唯一、编辑递增 version、归档不物理删除。
- [x] Campaign 固定 preset id/version/name/body/locale/keys 快照；后续
  预设编辑或归档不修改旧 Campaign。独立复核 Important 修复为只有 Campaign
  preset ID/version 均非空时才读取 `content.content_preset`，并补模板同名
  字段 RED→GREEN。
- [x] API Client、registry、手写/runtime OpenAPI、生成 TypeScript 与
  Campaign UI 同步；126 路径，两功能并存，无发送/排期/媒体控件。
- [x] 真实 Chrome/MySQL 验收预览脱敏与原因、tenant B 隔离、预设 v1→v2→
  归档后旧 Campaign 固定 v1；证据见
  [集成验收](F11.01A-PREVIEW-PRESETS-INTEGRATION-TEST.md)。
- [x] 最终唯一库 `make check-db`：全后端 **1445 passed / 24:30**，line
  **92.79%** / branch **80.51%**，Ruff、mypy 222 通过；`alembic check`
  无漂移。此为集成分支历史证据；REV-050 及主线状态见本页顶部。

## AUD-04 手写 OpenAPI 覆盖重基线（2026-11-23）

- [x] 从 `main@8f7ef00` 新建 `feat/aud04-rebaseline-20261123-180445`，只移植冻结计划、checker/sync 与快照测试；不移植旧分支的 `OPENAPI-31.json`。
- [x] 基线（2026-11-23 AUD-04 时点）：运行时 203 operations / 293 schemas；手写文档 163 / 205；缺 40 operations / 48 schemas。当前（2026-11-25 `main@dbaf1ff`）：手写文档 204 operations / 260 schemas；运行时 lock 204 operations / 299 schemas（两者 schema 口径不同，不直接相减）。
- [x] `sync_openapi_doc_coverage.py --write` 只补齐 40/48；同步器未改写任何既有 operation/schema；`GET /platform-jobs` 与 `GET /platform-jobs/{id}` 的 operationId/参数/响应表示（inline ErrorBody、429 Retry-After）对齐当前运行时锁，旧中文响应说明已恢复。
- [x] 结果：checker `203 operations, 253 schemas`；sync `--check` unchanged；33 项 focused tests passed；`make check-fast` 全绿（59 工具测试、357 后端单测、Ruff、mypy 229、Admin 355、API Client 63）；JSON/diff check passed。
- [x] `check-contract-coverage` 接入 `make check` / `make check-fast`；`ci.yml` / `ci-full.yml` 接入。
- [x] 复审后最终全量 `make check-db`（schema `wa_aud04_rebaseline_20261123_r3_test`）：迁移往返通过，**1474 passed**，coverage line **92.82% / branch 80.44%**，Ruff、mypy 229、exit 0。
- [x] `make docs-check` 0 errors/0 missing paths；`pnpm --filter @wa/api-client run generate` + `git diff --exit-code` 无漂移；`pnpm -r run build` 通过（仅 chunk-size 警告）。
- [x] merged into main via PR #3（merge commit `bc3fed1`，2026-11-24）；local independent review PASS（3 轮，0 findings）；远端 CI **not_run**（GitHub Actions billing/限额）。证据：[审查报告](AUD04-REV003-REVIEW.md)。
- 证据：[AUD-04 OpenAPI Coverage](AUD04-OPENAPI-COVERAGE.md)

## G6 第三批审计台账（2026-11-26 建表；45 条已全部收紧，逐条标批次与状态）

来源：后端BE 只读审计（AST 扫 `Service/app/**/models.py` 的 117 条 CHECK）；本文档Docs 独立复扫源码核对，117 条 = 已字节精确 24 + legacy 单列枚举 42 + 复合 20 + 其它（数值范围/JSON 形状/非枚举条件）31，与 BE 的 42 条清单逐条对上。**约束名交叉核对（Docs 实测，更正 BE 报的 91）**：`migrations/versions/` 里的 `chk_*` 名去重后同样是 **117 个**，与 ORM 侧集合**完全一致**——「迁移有、ORM 无」与「ORM 有、迁移无」两个差集都是空。因此 live DB 核对只剩一项待做：**同名约束的表达式是否与 ORM 当前定义一致**（这要连库看 `information_schema.check_constraints`，等窗口）。**本表建表时每一行仍是大小写不敏感 `IN (...)`、状态一律「待收紧」；截至 3f+3h 合入（`main@efbe324`），45 条已全部字节精确**（3a–3f、3h 见批次列；3g 是判定项、不写迁移，其 7 条复合 CHECK 的复验结论见 §8）。本表已无「待开工」批次行。 收紧口径沿用 P0/P1 模板：值集只换比较方式、不增删；HEX 预检在首条 DDL 前中止；同表单条 `DROP+ADD`；down 恢复原 `IN (...)`。下面批次划分是本文档按「每笔 ≤10 列」给的建议，最终批次由 Chief 定。

**真库核对已完成（2026-11-26，Docs 实测，绑 `main@ba548fc`）**：唯一后缀库 `wa_docs_g6b3_1795684372_test`，`alembic upgrade head` exit 0 后逐条比对，跑完 DROP、`db_remaining=0`。结果——ORM **117** 条对 DB **117** 条；**「DB 有、ORM 无」= 0**（没有迁移遗留而 ORM 已抹掉的隐藏约束）、**「ORM 有、DB 无」= 0**（没有声明缺失）；117 条里有 44 条同名约束文本有差异，经归一（大小写、反引号、`_utf8mb4` 前缀、`as char charset binary`、空白与括号、单元素 `IN (x)`→`=x`、`NOT bool`→`0 = bool`）后**语义漂移 0**；2 条 f-string 动态表达式（`business_connections.status` 走 `_STATE_BINARY_SQL`、`connection_events.to_state` 走 `_STATE_SQL`）无法从字面量比对、跳过。**因此本台账已从「源码推断」升级为「真库证据」**，唯一未覆盖项就是上述 2 条动态表达式。复跑：`flock -n -E 75 /var/tmp/wa-d10-serial.lock bash Service/runtime/run-g6b3-audit.sh`（flock 内自建唯一后缀库、跑完自动 DROP）。

### 1. 有 `Literal` 暴露面（31 列）

| 批次 | 表.列 | 约束名 | 当前值域 |
| --- | --- | --- | --- |
| 3a（已合 `main@691dee6`） | `job_runs.status` | `chk_job_runs_status` | pending/running/retrying/succeeded/failed/cancelled |
| 3a（已合 `main@691dee6`） | `job_runs.initiator_type` | `chk_job_runs_initiator` | member/api_key/system |
| 3a（已合 `main@691dee6`） | `platform_job_runs.status` | `chk_platform_job_runs_status` | pending/running/retrying/succeeded/failed/cancelled |
| 3a（已合 `main@691dee6`） | `platform_job_runs.initiator_type` | `chk_platform_job_runs_initiator` | platform_member/system |
| 3a（已合 `main@691dee6`） | `api_keys.status` | `chk_api_keys_status` | active/revoked/expired |
| 3a（已合 `main@691dee6`） | `auth_sessions.status` | `chk_auth_sessions_status` | active/revoked/expired |
| 3a（已合 `main@691dee6`） | `platform_sessions.status` | `chk_platform_sessions_status` | active/revoked/expired |
| 3a（已合 `main@691dee6`） | `support_sessions.status` | `chk_support_sessions_status` | active/revoked/expired |
| 3b（已合 `main@fc89674`） | `message_reconciliation_records.target_status` | `chk_message_reconciliation_records_target` | accepted/delivered/read/failed |
| 3b（已合 `main@fc89674`） | `message_reconciliation_records.evidence_kind` | `chk_message_reconciliation_records_evidence` | provider_export/support_ticket |
| 3b（已合 `main@fc89674`） | `business_connections.provider` | `chk_business_connections_provider` | evolution |
| 3b（已合 `main@fc89674`） | `provider_configs.provider` | `chk_provider_configs_provider` | evolution |
| 3b（已合 `main@fc89674`） | `files.purpose` | `chk_files_purpose` | contact_import/export/message_attachment |
| 3b（已合 `main@fc89674`） | `contact_imports.source_kind` | `chk_contact_imports_source_kind` | manual/csv/xls/xlsx |
| 3b（已合 `main@fc89674`） | `export_jobs.dataset` | `chk_export_jobs_dataset` | import_errors/contacts/privacy_contact |
| 3c（已合 `main@fe5dc23`） | `audit_logs.actor_type` | `chk_audit_logs_actor_type` | member/api_key/system |
| 3c（已合 `main@fe5dc23`） | `audit_logs.result` | `chk_audit_logs_result` | success/failure |
| 3c（已合 `main@fe5dc23`） | `platform_audit_logs.actor_type` | `chk_platform_audit_logs_actor_type` | platform_member/system |
| 3c（已合 `main@fe5dc23`） | `platform_audit_logs.result` | `chk_platform_audit_logs_result` | success/failure |
| 3c（已合 `main@fe5dc23`） | `auth_challenges.audience` | `chk_auth_challenges_audience` | platform/tenant |
| 3c（已合 `main@fe5dc23`） | `organizations.kind` | `chk_organizations_kind` | department/agency |
| 3c（已合 `main@fe5dc23`） | `platform_memberships.status` | `chk_platform_memberships_status` | active/disabled |
| 3c（已合 `main@fe5dc23`） | `resource_grants.subject_type` | `chk_resource_grants_subject` | member/organization |
| 3c（已合 `main@fe5dc23`） | `idempotency_records.actor_type` | `chk_idempotency_records_actor_type` | member/api_key/visitor_tab |
| 3d（已合 `main@2d95efe`） | `privacy_requests.subject_type` | `chk_privacy_requests_subject_type` | contact/visitor/site_identity |
| 3d（已合 `main@2d95efe`） | `privacy_requests.action` | `chk_privacy_requests_action` | export/erase |
| 3d（已合 `main@2d95efe`） | `privacy_requests.decision` | `chk_privacy_requests_decision` | pending/approved/rejected |
| 3d（已合 `main@2d95efe`） | `support_access_requests.decision` | `chk_support_access_requests_decision` | pending/approved/rejected |
| 3d（已合 `main@2d95efe`） | `quota_reservations.status` | `chk_quota_reservations_status` | reserved/consumed/released/reconciliation_required |
| 3d（已合 `main@2d95efe`） | `consent_events.purpose` | `chk_consent_events_purpose` | service/marketing |
| 3d（已合 `main@2d95efe`） | `consent_events.action` | `chk_consent_events_action` | grant/withdraw |

### 2. 纯内部、无 `Literal` 暴露面（11 列，防御性收紧）

写入只来自受控 worker/服务，不在响应里做 `Literal` 反序列化；按 G6 标尺风险低，但同属大小写不敏感比较。

| 批次 | 表.列 | 约束名 | 当前值域 |
| --- | --- | --- | --- |
| 3e（已合 `main@962f620`） | `auth_challenges.purpose` | `chk_auth_challenges_purpose` | login/mfa_enrollment |
| 3e（已合 `main@962f620`） | `auth_challenges.status` | `chk_auth_challenges_status` | pending/consumed/expired/locked |
| 3e（已合 `main@962f620`） | `auth_sessions.access_mode` | `chk_auth_sessions_access_mode` | normal/restricted |
| 3e（已合 `main@962f620`） | `configuration_revisions.origin` | `chk_configuration_revisions_origin` | initial/candidate/defaults/rollback |
| 3e（已合 `main@962f620`） | `configuration_revisions.validation` | `chk_configuration_revisions_validation` | pending/passed/failed |
| 3e（已合 `main@962f620`） | `connection_event_inbox.status` | `chk_connection_event_inbox_status` | pending/processing/processed/failed |
| 3f（已合 `main@efbe324`） | `contact_identities.identity_type` | `chk_contact_identities_type` | lid/msisdn |
| 3f（已合 `main@efbe324`） | `message_policy_checks.decision` | `chk_message_policy_checks_decision` | allow/deny |
| 3f（已合 `main@efbe324`） | `privacy_erase_files.reason` | `chk_privacy_erase_files_reason` | privacy_export/contact_export/import_source/import_errors_export/message_attachment |
| 3f（已合 `main@efbe324`） | `privacy_erase_files.status` | `chk_privacy_erase_files_status` | pending/deleted/failed |
| 3f（已合 `main@efbe324`） | `privacy_erase_receipts.phase` | `chk_privacy_erase_receipts_phase` | preflight/files/database/succeeded/failed |

### 3. 清单外补漏与 3g 补入（3 条，3h 已合 `main@efbe324`）

前两条是审计按 `IN (...)` 形态扫时漏掉的同类约束（形态不同，未计入 42）；第三条不是审计漏项，是 3g 逐条判定后认定需要收紧、补入 3h 的：

| 批次 | 表.列 | 约束名 | 形态 | 事实与建议 |
| --- | --- | --- | --- | --- |
| 3h（已合 `main@efbe324`） | `connection_events.to_state` | `chk_connection_events_to_state` | f-string 动态值集（`_STATE_SQL`） | 值域与 `_CONNECTION_STATES` 一致（pending_authorization/verifying/active/degraded/disabled/revoked/error/archived）；收紧时把 `_STATE_SQL` 换成已有的 `_STATE_BINARY_SQL`（该常量已在 `models.py:41` 定义但仅 status 列在用）。 |
| 3h（已合 `main@efbe324`） | `download_tickets.subject_type` | `chk_download_tickets_subject_type` | 单值等号 `subject_type='member'` | 大小写不敏感，单值域风险最低；收紧写法为 `CAST(subject_type AS BINARY) = CAST('member' AS BINARY)`。 |
| 3h（已合 `main@efbe324`） | `delivery_attempts.outcome` | `chk_delivery_attempts_outcome` | 可空单列枚举（原表达式 `outcome IS NULL OR outcome IN ('accepted','rejected','unknown')`） | **来自 3g 判定、不在原 42 条审计里**：它是可空单列枚举、没有独立值域兜底，`NULL` 表示尚无投递结果。只把三个值换字节比较，**保留 `NULL`、不加 `NOT NULL`、不绑定 `finished_at`**；down 恢复原表达式。复验要覆盖 `NULL`、三种合法值、大小写/尾空格拒绝。 |

### 4. 复合 CHECK（20 条；其中 7 条含枚举且 3g 判定为「保留」，另 1 条判定为收紧、已并入 3h）

7 条含枚举字面量比较，但都是「多条件形态」（值域 + 结构条件一起管），3g 判定**保留原结构**：单列 CHECK 收紧值域后，复合 CHECK 该继续管字段组合。**它们不结案**——每条要等对应单列收紧合入后逐条复验「合法枚举值 + 非法字段组合」仍被拒，不复验不算结案：

| 批次 | 表 | 约束名 |
| --- | --- | --- |
| 3g（判定） | `files` | `chk_files_upload_terminal_shape`、`chk_files_creator_shape` |
| 3g（判定） | `contact_imports` | `chk_contact_imports_source_shape` |
| 3g（判定） | `configuration_revisions` | `chk_configuration_revisions_validation_shape` |
| 3g（判定） | `privacy_erase_files` | `chk_privacy_erase_files_status_shape` |
| 3g（判定） | `privacy_erase_receipts` | `chk_privacy_erase_receipts_phase_shape` |
| 3g（判定） | `message_attachments` | `chk_message_attachments_file_shape` |

**逐条复验矩阵见 §8**（依赖批次、合法输入、非法组合、断言约束名、谁跑都在那张表里；不复验不算结案）。

其余 12 条是数值范围、计数、配对或 JSON 形状类，不属大小写不敏感枚举比较，本批不处理：`chk_content_presets_body`、`chk_messages_outbound_intent`、`chk_message_attachments_fetch_attempt`、`chk_message_attachments_scan_attempt`、`chk_message_attachments_failed_error`、`chk_api_requests_status_code`、`chk_notification_deliveries_lease`、`chk_platform_job_runs_cancel_request_pair`、`chk_privacy_requests_decision_shape`、`chk_configuration_revisions_numbers`、`chk_configuration_revisions_active_passed`、`chk_configuration_revisions_initial_shape`。

### 5. 批次与笔数（Chief 2026-11-26 定）

**45 条**按「每笔 ≤10 列」分 **7 笔 + 1 次判定**：3a（8 列，**已合 `main@691dee6`**）、3b（7 列，**已合 `main@fc89674`**）、3c（9 列，**已合 `main@fe5dc23`**）、3d（7 列，**已合 `main@2d95efe`**）、3e（6 列，**已合 `main@962f620`**）、3f（5 列，**已合 `main@efbe324`**）、3h（**3 列，已合 `main@efbe324`**：2 条形态不同的补漏 + 3g 判定补入的 `delivery_attempts.outcome`）；**3g 对 8 个含枚举复合 CHECK 逐条判定、不写迁移**——7 条保留原结构（按列归属挂复验），1 条（`delivery_attempts.outcome`）判定收紧并移入 3h。数字变为 45 是 3g 判定补入，不是审计漏项。

4 个 stage 的装法：stage 1 = 3a；stage 2 = 3b + 3c；stage 3 = 3d + 3e + 3f + 3h；stage 4 = 3g 判定 + 收口 + 终局门禁。

4 个 stage 的装法随之调整（Chief 定）：stage 1 = 3a；stage 2 = 3b + 3c + 3d（23 列、3 笔）；stage 3 = 3e + 3f + 3h（14 列、2 笔）；stage 4 = 3g 保留项逐条复验 + 收口 + 终局门禁。

3e / 3f 的内部列拆分（**2026-11-26 Chief 定**，覆盖本文档早先按域给的建议）：3e = `auth_challenges.purpose`、`auth_challenges.status`、`auth_sessions.access_mode`、`configuration_revisions.origin`、`configuration_revisions.validation`、`connection_event_inbox.status`（六列，一笔）；3f = `contact_identities.identity_type`、`message_policy_checks.decision`、`privacy_erase_files.reason`、`privacy_erase_files.status`、`privacy_erase_receipts.phase`（五列，与 3h 三列合成一笔）。**两笔的列集合与旧版不同、总数不变（14 列、45 条口径不变）**；上表批次列已按此排，旧「按域」名单作废。

### 6. 相关未覆盖项（不属于台账列）

- **前端运行期枚举大小写：未覆盖。** 2026-11-26 三版静态守卫全部**作废、不入库**：`aec0d78`（按全源码文本扫，误伤展示文案 `label="EMAIL"` 与合法比较 `name.toUpperCase() === name`）、`d8cb935`（改按属性名扫，同名展示对象 `{ status: 'Pending' }` 仍误报，真实请求体 `{ 'status': 'Pending' }` 与赋值 `payload.status = 'Pending'` 漏报）、`d3734c9`（收窄到 `api.*` 调用参数，但赋值扫描仍在全文件跑，`display.status = 'Pending'` 误报；真实调用 `api.listJobs(requestQuery(cursor))` 的字段在 helper 里、不在调用字面量内）。**根因是无法机械锚定「哪些字段是出站请求字段」**——按属性名或全文扫描都做不到，继续迭代只是把假阳假阴挪位置，按 Chief 止损口径不再做第四版。
- **现状**：仅靠 `packages/api-client/src/generated/schema.d.ts` 的生成字面量联合类型在**编译期**约束；运行期大写/混合大小写**没有静态测试拦截**。风险由 **G6 字节精确 CHECK + 请求 `Literal` 拒绝（422）兜底**：非法大小写写不进库，也就不再出现「raw 入库 → 响应反序列化 500」。
- 若将来要补，前置条件是先把扫描点机械锚定到 api-client 出站方法的参数（含 `requestQuery` 这类 helper 组装路径），否则不做。

### 7. 收尾检查口径（2026-11-26 Chief 定；QA not_run/flake 清单为输入）

**只认目标三项 + 单头**：① 每笔专库往返五步 `exit 0`（upgrade → check → downgrade → upgrade → check）；② 逐列定向回归（raw 大写/混合大小写/尾空格被 **3819** 拒、合法值落库字节精确、同表兄弟约束与复合 CHECK 存活）；③ contracts 在 `REQUIRE_MYSQL_TESTS=1` 下 **78+ passed**；另加 `alembic heads` **单头**。四项不齐不结案。**本节只写口径、不重复抄计数**：四项已由终局门禁在最终 main 上实跑通过，回执见本节末「终局门禁回执（M = `e0970c5`）」，数字以那份日志为准。

**A. 能补未补（收口阶段由 QA 完整跑一次）**

1. `make check-fast` 的 `pytest tests/unit`（无库单测全量）+ `unittest scripts/tests`——各笔只跑过定向 migration 回归，这两个分量没单独全量跑过；**无 DB**，跑前先看内存。
2. FLK-1：`test_concurrent_campaign_create_replay_after_expiry_creates_one_replacement`（`Service/tests/integration/campaigns/test_f11_01a_api.py:1953`）MySQL **1213 死锁** flake——锁内单独复跑 **3 次**定性（不算全量），判定是代码问题还是 15G 内存环境问题。

**B. 记 `not_run`（不跑，逐条写原因与兜底）**

3. `make check-db`（全量 MySQL pytest + 行/分支 ≥80% 双覆盖率）——**not_run**：用户明确禁止全量 MySQL 套件（本机 15G 内存 + 3G swap，并发跑会 OOM 且可能把桌面会话杀掉），且目标检查项不含它。
4. `make check` 全绿判定集——**not_run**：依赖第 3 项，check-db 记 not_run 后不作收口依据。
5. `make check-media-picker`（真实浏览器 D11）——**not_run（环境限制）**：需本机 Chrome + stub 后端，不进 `check-fast`/CI。另有一条 `HARNESS_REAL=1` 的真实后端 + 专库链路历史通过 14/14（`eab76ee`/`5adfdbc`），但它不是本 target 的 stub 模式，故本条仍记 `not_run`，本轮也未重跑。
6. `make ci-status`（GitHub Actions）——**not_run（环境限制）**：私有仓库需 `GITHUB_TOKEN` 或 `gh auth login`。
7. live 存量非规范值盘点（大写/混合大小写 raw 写入存量）——**not_run**：只做过源码级扫描；兜底是迁移首条 DDL 前的 `CAST(col AS BINARY)` 预检，遇非规范存量即列 HEX 中止，不 `LOWER`/`TRIM` 静默归一。

**C. 已覆盖（对照，不算缺口）**

以下数字是 2026-11-26 的**复跑对照**，不是收口门禁计数，也不用来推断 3c–3h 的结果：

- `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；`make check-contract-coverage` → **手写件 205 operations / 262 schemas；运行时锁 205 operations / 301 schemas**（2026-11-26 复跑）；`ruff`/`mypy`/`pnpm lint+typecheck+test` 分量在各笔已跑。
- live `information_schema.check_constraints` 117 条同名约束比对（ORM 117 = DB 117、两个差集 0、44 条文本差异归一后语义漂移 0，2 条 f-string 动态表达式跳过）。

**边界**：本小节是**交付记录**，不改 AC 编号、不改 `traceability.json` 的机读语义；[ACCEPTANCE](../quality/ACCEPTANCE.md) 侧只加日期式摘要指回本条。`not_run` 不得写成通过，也不得以「定向已过」推断全量已过。

**终局门禁回执（2026-11-26，跑在 M = `main@e0970c5`）**

- 被跑 SHA：`e0970c5c08c1ac05b70f7e4402acf8f41e202d4d`；脏行数 **1**（仅用户的 `M AGENTS.md`，未夹带任何业务改动）。
- 四项：`make check-fast` **exit 0**；`tests/integration/contracts`（`REQUIRE_MYSQL_TESTS=1`、专库唯一后缀、trap 清理）**exit 0**；`make docs-check` **exit 0**；`alembic heads` **exit 0**，单头 **`f6c1d4b8e3a7`**（`heads_count=1` 是脚本硬断言，不等于 1 即退出）。
- 库残留：脚本自查 + 额外全库查询两次核对，`wa_*_test` 总数 **0**（不只查脚本自库）。
- 完整日志：`qa-evidence/final-gate-1795691703/`（`summary.txt` 末行 `FINAL_GATE_PASS sha=e0970c5…`；门禁脚本 `final-gate.sh` sha256 `199a1296…`）。
- 回填边界（M → M'）：本小节这一笔只改 `docs/`，`Service/` diff **0 行**；`docs-check` 已在 M' 上重跑一次（267 路径 / 0 缺失链接 / 0 错误 / exit 0），`check-fast` 与 contracts 不因 M' 重跑，数字仍绑定 M。

### 8. 3g 七条保留项复验矩阵（2026-11-26 出表，收口阶段直接执行）

七条复合 CHECK 由 3g 判定**保留原结构**（单列 CHECK 收紧值域后，它们继续负责「字段组合」这一层）。下表逐条给出：依赖哪批单列收紧、合法输入、应当被拒的非法组合、断言哪条约束名、以及在哪个窗口由谁跑。**判「已复验」的唯一标准**：① 合法行 INSERT 成功；② 非法行被 MySQL **3819** 拒且错误文本里出现**本行指定的约束名**（只看到「插入失败」不算）；③ 若用 UPDATE 触发，失败后原值不变。

**执行纪律（七条通用）**

- 枚举列一律填**规范小写字节**（如 `export`、`ready`、`failed`）：否则会先被单列 CHECK 拒，测到的不是复合 CHECK。
- 「值域内的合法枚举 + 非法结构组合」是主断言；「枚举本身非法」只作对照，不能用来证明复合 CHECK 还在。
- 同一张表可能有多条 CHECK 同时命中，断言必须比对**约束名**而不是只比对 SQLSTATE。
- 专库串行、唯一后缀、跑完 DROP 并报 `db_remaining=0`；证据绑 `git rev-parse HEAD` + 脏行数 + 库名。

| # | 约束（断言命中） | 表 | 依赖的单列收紧 | 合法输入（应成功） | 非法组合（应 3819 命中本约束） | 窗口 / 谁跑 | 复验证据 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `chk_files_upload_terminal_shape` | `files` | `files.purpose`（3b 已合 `fc89674`）+ `files.status`（首批已收紧） | `purpose='export'`、`status='ready'`、`created_by=<member>`、`sha256=<64 hex>`、`upload_token_hash=NULL`、`upload_expires_at=NULL`（export 终态不要求过期时间） | ① 同结构仅 `sha256=NULL`；② `status='ready'` + `purpose='contact_import'` + `upload_expires_at=NULL`（contact_import 终态要求非空）；③ `status='pending_upload'` + `sha256` 非空 | **现在就绪**（QA 已接 Arch 规格，随 3c 复验同窗口） | ✅ QA PASS 2026-11-26（绑 `c15276f`，库 `wa_g63g_1795686672_test`，`db_remaining=0`，锁释放）：合法 `export` 终态 INSERT 成功；仅 `UPDATE sha256=NULL` → **3819 命中本约束**。QA 自报一处脚本显示 bug：`sha256 preserved` 比对写错（列存 64 位 hex 字符串、`HEX()` 返回 128 字符），核心「3819 + 约束名」断言不受影响，UPDATE 失败原子性保证原值不变。＋Arch 新规格重跑（绑 `444e10a`，库 `wa_g63g123_1795689443_test`，`db_remaining=0`）：`sha256` 原值改 `SELECT sha256` 直比 = True（已修 HEX 比对，非产品缺陷）；`export` 终态合法、仅 `sha256=NULL` 仍 3819 命中本约束。 |
| 2 | `chk_files_creator_shape` | `files` | `files.purpose`（3b 已合 `fc89674`） | `purpose='message_attachment'` + `created_by=NULL`（入站由服务端拉取）；或 `purpose='export'` + `created_by=<member>` | ① `purpose='export'` + `created_by=NULL`；② `purpose='contact_import'` + `created_by=NULL` | **现在就绪** | ✅ QA PASS（同上 SHA/库）：`contact_import` + `created_by=NULL` → **3819 命中 `chk_files_creator_shape`**。注：该组合同时违反 creator_shape 与 upload_terminal_shape，MySQL 报表定义序靠前者；以实际报出的约束名为准，另一条由 #1 覆盖。＋Arch 新规格重跑（绑 `444e10a`，库 `wa_g63g123_1795689443_test`，`db_remaining=0`）：`export`+`created_by=NULL` → 3819 命中 `chk_files_creator_shape`（同时违反 upload_terminal_shape，MySQL 报表定义序靠前者，如实报命中）。 |
| 3 | `chk_contact_imports_source_shape` | `contact_imports` | `contact_imports.source_kind`（3b 已合 `fc89674`） | `source_kind='manual'` + `file_id=NULL` + `mapping=NULL`；或 `source_kind='csv'` + `file_id` 与 `mapping` 均非空 | ① `source_kind='manual'` + `file_id` 非空；② `source_kind='csv'` + `mapping=NULL` | **现在就绪** | ✅ QA PASS：`manual` + `file_id`/`mapping` 均 NULL 成功；`manual` + `file_id` 非空 → **3819 命中本约束**。＋Arch 新规格重跑（绑 `444e10a`，库 `wa_g63g123_1795689443_test`，`db_remaining=0`）：`manual`+`file_id`/`mapping` 均 NULL 成功、`manual`+`file_id` 非空 3819 命中，同结论。 |
| 4 | `chk_configuration_revisions_validation_shape` | `configuration_revisions` | `configuration_revisions.validation`（3e `dafc8b3` 已合 `962f620`） | `validation='failed'` + `JSON_LENGTH(validation_errors)>0`；或 `validation='passed'` + `validation_errors='[]'` | ① `validation='failed'` + `validation_errors='[]'`；② `validation='passed'` + 非空 errors | 随 3e 复验同窗口（QA） | ✅ QA PASS 2026-11-26（绑 `dafc8b3`，库 `wa_g63g4_1795689378_test`，`db_remaining=0`，锁释放）：shape check_clause 无 `charset binary`（结构未动）；`validation='failed'`+`validation_errors='[]'` → **3819 精确命中 `chk_configuration_revisions_validation_shape`**（含引号完整名、不含单列）；反向 `validation='FAILED'`+非空 errors → 3819 精确命中 `chk_configuration_revisions_validation`（单列，shape 的 ai_ci 等号放过大小写）；合法 `failed`+非空 errors、`passed`+空 errors 均成功。 |
| 5 | `chk_privacy_erase_files_status_shape` | `privacy_erase_files` | `privacy_erase_files.status`（3f+3h 已收紧） | `status='failed'` + `error_code` 非空；或 `status='deleted'` + `error_code=NULL` | ① `status='failed'` + `error_code=NULL`；② `status='pending'` + `error_code` 非空 | 随 3f+3h 复验同窗口（QA） | ✅ QA PASS 2026-11-26（绑 `8da8b1f`，库 `wa_g63g56_1795690979_test`，`db_remaining=0`，锁释放）：shape check_clause 无 charset binary（结构未动）；`status='failed'`+`error_code=NULL` → 3819 精确命中 `chk_privacy_erase_files_status_shape`（不含单列）；反向 `status='FAILED'`+非空 error → 3819 精确命中 `chk_privacy_erase_files_status`（单列）；合法 failed+非空、deleted+NULL 均成功。 |
| 6 | `chk_privacy_erase_receipts_phase_shape` | `privacy_erase_receipts` | `privacy_erase_receipts.phase`（3f+3h 已收紧） | `phase='succeeded'` + `evidence_sha256` 为 64 字节 hex + `completed_at` 非空 + `error_code=NULL`；或 `phase='files'` + `completed_at=NULL` + `error_code=NULL` | ① `phase='succeeded'` + `evidence_sha256=NULL`；② `phase='files'` + `completed_at` 非空；③ `phase='failed'` + `completed_at=NULL` | 随 3f+3h 复验同窗口（QA） | ✅ QA PASS 2026-11-26（绑 `8da8b1f`，库 `wa_g63g56_1795690979_test`，`db_remaining=0`，锁释放）：shape check_clause 无 charset binary（结构未动）；`phase='succeeded'`+`evidence_sha256=NULL` → 3819 精确命中 `chk_privacy_erase_receipts_phase_shape`（不含单列）；反向 `phase='SUCCEEDED'`+全配 → 3819 精确命中 `chk_privacy_erase_receipts_phase`（单列）；合法 succeeded+full、files+empty 均成功。 |
| 7 | `chk_message_attachments_file_shape` | `message_attachments` | `message_attachments.status`（G6-P0 已收紧 `08356b6`） | `status='scanning'` + `file_id=NULL`（未终态允许无文件）；或 `status='ready'` + `file_id` 非空 | ① `status='ready'` + `file_id=NULL`；② `status='rejected'` + `file_id=NULL` | **现在就绪，无待依赖 → 可结案** | ✅ QA PASS：`pending_fetch` + `file_id=NULL` 成功；`ready` + `file_id=NULL` → **3819 命中本约束**。**无待依赖，本条已结案。** |

**待跑与回填**

- 分工：**QA 执行**（专库串行、唯一后缀）；**Arch 验签**（确认合法行成功、非法行 3819 且错误文本命中本行约束名，两条都看）；**Docs 只维护本表**与回填文字，不跑库、不改约束。
- **已复验 7 条**（2026-11-26，均 `db_remaining=0`、锁已释放）：#1/#2/#3/#7 首复绑 `c15276f`（库 `wa_g63g_1795686672_test`）；#1/#2/#3 按 Arch 新规格重跑绑 `444e10a`（库 `wa_g63g123_1795689443_test`）；#4 绑 `dafc8b3`（库 `wa_g63g4_1795689378_test`）；#5/#6 绑 `8da8b1f`（库 `wa_g63g56_1795690979_test`）。逐条证据见上表「复验证据」列；**七条全部复验结案。**
- 7 条全部复验回填完毕，无待跑项。
- 复验结果**回填到本表同一行**（追加「复验证据」列或在行尾加「✅ 已复验 `SHA` / 库名 / 定向计数」），由执行人贴、Docs 落笔；**没回填不算结案**。
- 7 条全部回填后，本批 8 个含枚举复合 CHECK 才算收口（7 条保留复验完 + `delivery_attempts.outcome` 在 3h 收紧完）。
