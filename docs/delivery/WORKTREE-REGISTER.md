# 分支与 worktree 登记册

新增登记由维护人手工追加于此。旧登记保留在 [A 卷](BRANCH-ARCHIVE.md)，不搬迁、不重复登记。本册不按 § 编号；实际字节门限见[台账索引](LEDGER-INDEX.md)。

每笔写明分支全名、tip SHA 和内容去向。确需登记可清理的 worktree 时，核对目标后将其规范绝对路径单独写一整行，不加列表符、反引号、表格或注释。仅写在工作区不生效，清树脚本只读取本地 main 已提交的登记。分支指针仍保留。

## 登记记录（只追加）

- 2026-11-30：分支 `docs-404-mechanisms`（tip `1cf5cc5`，squash 落地为 `ef3dc25`，其后 `ef052bd` 再改同一文件；树 clean、内容已被 main 完全覆盖，无独有文件）。登记目的是放行清理这棵嵌套树（建在 `.agents/worktrees/` 下），分支指针保留。

/home/biaogeai002/desktop/worker-space/whatsapp/.agents/worktrees/docs-404-mechanisms

- 2026-11-30 12:36：上一行路径已由作者按脚本清理完毕，目录与 porcelain 条目均已消失。此行仅作历史留痕；若日后同名路径被重建，不得据本行直接清理，须重新登记或由作者本回合点名。
