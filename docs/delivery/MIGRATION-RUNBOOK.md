# 迁移运行说明（字节精确 CHECK 与 DDL 失败处置）

版本：0.3.0-draft。日期：2026-11-26。适用对象：`campaigns.status`（G1）、messages/attachments/回执/campaign_recipients 等枚举列（G6）、导入/附件/通知投递状态列（G6-P0）这类「列值 + 枚举字面量都按 `CAST(... AS BINARY)` 比较」的迁移，以及同 revision 内多表 DDL 的失败处置。

只授权本地与验收环境的 `_test` 专库；不授权生产迁移。

## 迁移前

1. **停相关表写入**：包括子表，以及会写该枚举列的导入、回填和脚本路径。窗口内不并发写。
2. **预检不是最终保障**：迁移在首条 DDL 前扫描旧值并报非法 HEX，但预检与生效后的 CHECK 之间仍有一个窗口，旧规则允许的并发写可以穿过。停写才是可靠保障。
3. **多表 DDL 可能部分生效**：附件、回执这类 revision 含两条隐式提交的 DDL，第二条失败时第一条可能已生效，而 `alembic_version` 尚未推进。up 和 down 都一样。

## 失败处置

- **不要盲目重跑 `upgrade`**。先对照两件事：
  - `alembic current` 与库内 `alembic_version` 实际值：revision 是否已推进；
  - 涉及表的 `SHOW CREATE TABLE`：CHECK 名、collation 是否已部分生效。
- 再决定路径：未生效 → 修因后 `upgrade`；已部分生效 → `downgrade` 回已知 revision（down 只恢复旧 collation 与比较语义，不改数据），或按表手工收口并在回执里写明。
- **不许把归一化当兜底**：重新 `upgrade` 会再次拒绝非规范值并报 HEX，不替脏数据猜映射。

## 回滚前置检查（T04-C `files` 迁移 `23da8a5dc250`，G4）

该迁移把 `files` 的两条 CHECK 放宽到允许 `purpose='message_attachment' AND created_by=<member>`；`downgrade` 加回旧形状约束时，若库内已有这类行会因约束失败——迁移 docstring 记为「已知限制、设计取舍，不是 bug」。**降级前必须执行以下检查**：

1. **停写**：按「迁移前」第 1 条停 `files` 及出站媒体写入路径，窗口内不并发写。
2. **核对 revision**：`alembic current` 应为 `23da8a5dc250` 或其后续 revision；`alembic heads` 必须单头，否则先停止并核对链。
3. **查存量（为 0 才可降级）**：
   ```sql
   SELECT COUNT(*) AS outbound_message_attachments
   FROM files
   WHERE purpose = 'message_attachment' AND created_by IS NOT NULL;
   ```
4. **处置分流**：`= 0` → 可执行 `alembic downgrade`（目标 `0a863d6da2fb`，或按当前计划 revision）；`> 0` → 先把这些行的 `created_by` 改回 `NULL`，或按引用/审计要求删除并留痕，复查计数为 0 后再降级。
5. **失败即回查**：downgrade 报约束错误 = 仍有出站媒体行或停写失败；回第 3 步复查，**不得 `stamp`、不得手工改 `alembic_version`**。
6. **回执**：记录降级前后 count、`alembic current`、命令退出码；本 runbook 只授权 `_test` 专库，生产未授权。

## 知会口径

- DDL 是否重建表、元数据锁时长，本仓**未实测**（`not_run`），不得当作运维窗口保障。
- 降级只恢复比较语义：`utf8mb4_0900_ai_ci` 是 NO PAD 但大小写不敏感，down 后 `DRAFT` 会再次被接受；重新 up 会拒绝，不静默归一。
- **尾空格不是本批缺口**：`utf8mb4_0900_ai_ci` 是 NO PAD，尾空格变体在 legacy `IN (...)` 下本来就不相等、原本就被拒；本批修掉的是**大小写不敏感**。回归里保留尾空格用例只作**不变量**，不得当判别力证据。
- 迁移跑完 DROP `_test` 专库并复查残留 `0`；保留预检输出与 `SHOW CREATE TABLE` 作为回执。

## 已落地实例

- G1 `campaigns.status`：`ascii_bin` + 字节精确 CHECK（迁移 `c8b7a1d2e3f4`，2026-11-25 合入 main）。
- G6 两批共 14 列：第一批 8 列见 `Service/migrations/versions/` 中 `b7d4e9c1a2f3`、`c9e5f1a3b7d2`、`e2a7c4d9f1b8` 等；第二批 6 列见 `d5b2c8e4f7a1`（`files` 两列，up/down 各合成一条 `ALTER`）与 `e8c3a7d2f5b1`（4 个封闭枚举列）。均在首条 DDL 前预检，发现非规范存量即列 HEX 中止。注意 `files.detected_mime` 是**规范形约束**（`NULL` 允许；非 NULL 时非空且字节等于自身 `LOWER(TRIM())`），不是封闭枚举——值域开放，做封闭会打断导入/拒收路径。
- G6-P0 三列（迁移 `b7c1e9a4d2f6`，2026-11-26 合入 `08356b6`）：`contact_imports.status`（6 值）、`message_attachments.status`（7 值）、`notification_deliveries.status`（6 值）。**只把大小写不敏感的 `IN (...)` 换成 `CAST(... AS BINARY)`，值集一个没增删**；每表单条 `ALTER` 内 `DROP+ADD`，不碰同表其它 CHECK、索引与列；down 恢复原 `IN (...)`（即恢复大小写不敏感语义，是这项的不可逆点）。与 G6 前两批合计 **17 列**。
- G6-P1 六列（迁移 `c4d8f2a6e1b9`，2026-11-26 合入 `ca8cd99`）：5 表 6 列——`keyword_rules.mode`、`keyword_rule_versions.mode`、`keyword_scan_runs.mode`、`notification_deliveries.kind`+`channel`（同表合成一条 `ALTER`）、`notification_attempts.outcome`。同样**只改比较方式、值集不变**，只同步 ORM CHECK，DTO/服务/契约零改动；`messages.kind` 已在第一批，不重复处理。G6 至此累计 **23 列**（8 + 6 + 3 + 6）。
- G6-3a 八列（迁移 `d8a4e2f6c1b3`，接 `c4d8f2a6e1b9`，2026-11-26 合入 `691dee6`）：`job_runs.status`/`.initiator_type`、`platform_job_runs.status`/`.initiator_type`、`api_keys.status`、`auth_sessions.status`、`platform_sessions.status`、`support_sessions.status`。两张作业表各自把 `status` 与 `initiator_type` 合成**一条 `ALTER`**，不留同表半收紧窗口；同样是**值集不变、只换比较方式**，down 恢复原 `IN (...)`。G6 至此累计 **31 列**（8 + 6 + 3 + 6 + 8）。
- G6-3b 七列（迁移 `e3b7a9c14d28`，接 `d8a4e2f6c1b3`，2026-11-26 合入 `fc89674`）：5 表 7 列——`message_reconciliation_records.target_status`+`.evidence_kind`（同表合成一条 `ALTER`）、`business_connections.provider`、`provider_configs.provider`、`files.purpose`、`contact_imports.source_kind`、`export_jobs.dataset`。**只换比较方式、值集不变**；不碰同表复合 CHECK（`chk_files_creator_shape`、`chk_files_upload_terminal_shape`、`chk_contact_imports_source_shape`、`chk_business_connections_status`）；首条 DDL 前按 `CAST(col AS BINARY)` 预检存量、发现非规范即列 HEX 中止；down 逐字恢复原 `IN (...)`（真库验过七条子句回 legacy 且 raw `'EVOLUTION'` 可写回，即不可逆点）。G6 至此累计 **38 列**（8 + 6 + 3 + 6 + 8 + 7）。
- G6-3c 九列（迁移 `b6f2d8a1c507`，接 `e3b7a9c14d28`，2026-11-26 合入 `fe5dc23`）：7 表 9 列——`audit_logs.actor_type`/`.result`、`platform_audit_logs.actor_type`/`.result`（两审计表各两列合成一条 `ALTER`）、`auth_challenges.audience`、`organizations.kind`、`platform_memberships.status`、`resource_grants.subject_type`、`idempotency_records.actor_type`。**只换比较方式、值集不变**；不碰 3e 的 `auth_challenges.purpose`/`status`（down 后实测仍 `binary=False`，即未被误收紧）；首条 DDL 前按 `CAST(col AS BINARY)` 预检，另一库 downgrade 留 `status='ACTIVE'` 脏行时 `upgrade` 直接 exit 1 被拒；down 逐字恢复原 `IN (...)`。G6 至此累计 **47 列**（8 + 6 + 3 + 6 + 8 + 7 + 9）。
- G6-3d 七列（迁移 `c9e4b7d2a6f1`，接 `b6f2d8a1c507`，2026-11-26 合入 `2d95efe`）：5 表 7 列、5 条 `ALTER`——`privacy_requests.subject_type`/`.action`/`.decision`（三列一条）、`consent_events.purpose`/`.action`（两列一条）、`support_access_requests.decision`、`quota_reservations.status`。**只换比较方式、值集不变**；`chk_privacy_requests_decision_shape` 结构不动（仍等号判定）；down 逐字恢复原 `IN (...)`。G6 至此累计 **54 列**（8 + 6 + 3 + 6 + 8 + 7 + 9 + 7）。
- G6-3e 六列（迁移 `e5b9c3a7d2f4`，接 `c9e4b7d2a6f1`，2026-11-26 合入 `962f620`）：6 表 6 列——`auth_challenges.purpose`/`.status`（同表一条 `ALTER`）、`configuration_revisions.origin`/`.validation`（同表一条）、`auth_sessions.access_mode`、`connection_event_inbox.status`。**只换比较方式、值集不变**；`configuration_revisions` 的 `chk_configuration_revisions_active_passed`/`initial_shape`/`validation_shape` 三条复合 CHECK 结构不动（单列收紧后由 TASKS §8 #4 复验确认仍生效）；down 逐字恢复原 `IN (...)`。G6 至此累计 **60 列**（8 + 6 + 3 + 6 + 8 + 7 + 9 + 7 + 6）。
- G6-3f/3h 八列（迁移 `f6c1d4b8e3a7`，接 `e5b9c3a7d2f4`，2026-11-26 合入 `efbe324`）：5 表 8 列——`contact_identities.identity_type`、`message_policy_checks.decision`、`privacy_erase_files.reason`/`.status`（同表一条）、`privacy_erase_receipts.phase`、`connection_events.to_state`、`download_tickets.subject_type`、`delivery_attempts.outcome`。**down 逐列语义不同，必须逐字恢复**：`to_state` 换回 `_STATE_SQL`；单值列 `download_tickets.subject_type` 恢复**等号**（不是单元素 `IN`——首份候选 `8a562ab` 正是栽在这里被 Arch 打回）；可空列 `delivery_attempts.outcome` 恢复 `outcome IS NULL OR outcome IN (...)`，**保留 `NULL`、不加 `NOT NULL`、不绑 `finished_at`**；其余回 `IN (...)`。`privacy_erase_files.status_shape`、`privacy_erase_receipts.phase_shape` 结构不动。`connection_events.to_state` 复用 `models.py` 已有的 `_STATE_BINARY_SQL`，不新造常量。G6 至此累计 **68 列**（8 + 6 + 3 + 6 + 8 + 7 + 9 + 7 + 6 + 8）——第三批 45 条全部落地，加上此前 23 列合计 68。
- 跨表 revision 中途失败（**G9 已修**，2026-11-26 合入 `1a2bf3b`）：先核 `alembic_version` 与每张表 `SHOW CREATE TABLE`，再直接重跑 `upgrade` 即可。`e8c3a7d2f5b1` 的跳过判定改为读 `information_schema.check_constraints` 的真实文本：按 `constraint_schema = DATABASE()` + `constraint_name` + `table_name` 经 `table_constraints` 关联收口（该视图本身没有 `table_name`，同名约束跨表靠这两列区分），文本压空白、转小写后比对 MySQL 8.4 实际保存的 `` cast(`col` as char charset binary) `` 与 `` cast(_utf8mb4\'v\' as char charset binary) ``（兼容未转义与 `as binary` 旧形）。缺约束、列 CAST 不符、任一允许值缺字节精确 CAST、或只剩旧 `IN (...)` 都判为未收紧。因此重跑时已收紧的表被跳过、只补未完成的表，四张表都收紧时重跑零 `ALTER`；此前用 `"as binary"` 子串匹配永不命中，会退化成每次重跑都重做一遍 DDL。
