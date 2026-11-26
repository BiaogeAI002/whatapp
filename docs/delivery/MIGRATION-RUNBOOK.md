# 迁移运行说明（字节精确 CHECK 与 DDL 失败处置）

版本：0.3.0-draft。日期：2026-11-25。适用对象：`campaigns.status`（G1）、messages/attachments/回执/campaign_recipients 等枚举列（G6）这类「列值 + 枚举字面量都按 `CAST(... AS BINARY)` 比较」的迁移，以及同 revision 内多表 DDL 的失败处置。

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

## 知会口径

- DDL 是否重建表、元数据锁时长，本仓**未实测**（`not_run`），不得当作运维窗口保障。
- 降级只恢复比较语义：`utf8mb4_0900_ai_ci` 是 NO PAD 但大小写不敏感，down 后 `DRAFT` 会再次被接受；重新 up 会拒绝，不静默归一。
- 迁移跑完 DROP `_test` 专库并复查残留 `0`；保留预检输出与 `SHOW CREATE TABLE` 作为回执。

## 已落地实例

- G1 `campaigns.status`：`ascii_bin` + 字节精确 CHECK（迁移 `c8b7a1d2e3f4`，2026-11-25 合入 main）。
- G6 八列五表：见 `Service/migrations/versions/` 中 `b7d4e9c1a2f3`、`c9e5f1a3b7d2`、`e2a7c4d9f1b8` 等，同 revision 内首条 DDL 前预检。
