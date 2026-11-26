"""G6 下一批：四个封闭枚举列字节精确（导入行 / 访客会话 / 访客消息 / 模板审批）

Revision ID: e8c3a7d2f5b1
Revises: d5b2c8e4f7a1
Create Date: 2026-11-26

G6 下一批第 2 笔。四列值域都是封闭集合，且都在响应 DTO 里按 Literal 反序列化：

- `contact_import_rows.disposition`：CSV/XLS 导入解析结果，外部输入决定取值；
- `visitor_conversations.status` / `visitor_messages.sender_type`：访客端与坐席
  状态机写入；
- `message_templates.approval`：模板同步结果，值语义来自上游。

原 CHECK 都用库默认 `utf8mb4_0900_ai_ci` 比对 `IN (...)`。该 collation 是 NO PAD
但大小写不敏感（实测 `'IMAGE/PNG' = 'image/png'` → 1、`'image/png ' = 'image/png'`
→ 0），所以 raw 写入 `'VALID'`、`'OPEN'`、`'APPROVED'` 能过 CHECK，随后读接口在
Literal 反序列化时 500。本迁移统一收紧为
`CAST(col AS BINARY) IN (CAST('valid' AS BINARY), ...)`。

边界与取舍：
- 不做存量归一化：预检按 `CAST(... AS BINARY)` 找非规范存量，发现即列 HEX 抛错
  中止，不静默 LOWER/TRIM、不猜测映射（与 G1/C 及前几批一致）。
- 不改列类型/collation；每表单条 ALTER 里 DROP+ADD，避免同一列两条 CHECK 前后
  不一致的窗口。
- **跨表批次不是原子的**：MySQL DDL 隐式提交，四张表的 ALTER 无法一起回滚。若
  中途某张表失败，已完成的表会保留字节精确约束（这是更严的方向，不产生脏数据），
  剩下的表仍是旧约束。恢复办法是查明失败表的原因后**直接重跑本 revision**：
  upgrade 会按 `information_schema.check_constraints` 的真实文本（经
  `table_constraints` 关联表名）识别已收紧的表并跳过，只补剩下的。

  该文本由 MySQL 规范化生成，实测形如
  ``cast(`disposition` as char charset binary) ... cast(_utf8mb4\'valid\' as char charset binary)``：
  列名带反引号、值带字符集介绍符且引号被反斜杠转义，因此跳过判定必须匹配这些
  真实 marker，不能用 `"as binary"` 子串（它永远不命中，会退化成每次重跑都执行
  ALTER）；缺任一允许值的 marker 同样视为未收紧。
- 不碰同表其它 CHECK（`chk_contact_import_rows_*`、`chk_visitor_messages_seq`、
  `chk_message_templates_version` 等）、索引与列。
- down 恢复原 `IN (...)` 表达式：恢复大小写不敏感语义（可再次写入 'VALID'），
  属不可逆点，docstring 记录。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e8c3a7d2f5b1"
down_revision: str | None = "d5b2c8e4f7a1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    (
        "contact_import_rows",
        "disposition",
        "chk_contact_import_rows_disposition",
        ("valid", "error", "duplicate", "conflict"),
    ),
    (
        "visitor_conversations",
        "status",
        "chk_visitor_conversations_status",
        ("open", "assigned", "waiting", "resolved", "closed"),
    ),
    (
        "visitor_messages",
        "sender_type",
        "chk_visitor_messages_sender_type",
        ("visitor", "member"),
    ),
    (
        "message_templates",
        "approval",
        "chk_message_templates_approval",
        ("unverified", "pending", "approved", "rejected", "disabled"),
    ),
)


def _exact_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"CAST('{value}' AS BINARY)" for value in values)


def _legacy_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def _current_clause(conn: sa.Connection, *, table: str, name: str) -> str | None:
    """读取约束在 MySQL 里真实保存的 CHECK 文本（已压空白、转小写）。

    MySQL 的 `information_schema.check_constraints` 没有 `table_name` 列，
    表归属要经 `table_constraints` 关联；同名约束跨表时靠这两列一起收口。
    """
    row = conn.execute(
        sa.text(
            "SELECT cc.check_clause FROM information_schema.check_constraints cc "
            "JOIN information_schema.table_constraints tc "
            "  ON tc.constraint_schema = cc.constraint_schema "
            " AND tc.constraint_name = cc.constraint_name "
            "WHERE cc.constraint_schema = DATABASE() "
            "  AND tc.table_name = :table AND cc.constraint_name = :name"
        ),
        {"table": table, "name": name},
    ).scalar_one_or_none()
    return None if row is None else " ".join(str(row).split()).lower()


def _canonical_forms(
    column: str, values: tuple[str, ...]
) -> tuple[tuple[str, ...], tuple[tuple[str, ...], ...]]:
    """MySQL 8 规范化后的字节精确写法。

    实测 `CAST(status AS BINARY)` 落库文本是
    ``cast(`status` as char charset binary)``，值带字符集前缀
    ``cast(_utf8mb4'active' as char charset binary)``；列名与值的反引号、
    字符集介绍符都是 MySQL 自己加的，不写在原始 DDL 里。这里同时接受
    未带字符集介绍符的旧规范化形态，避免已知文本形态变化时误判为已收紧。
    """
    column_forms = (
        f"cast(`{column}` as char charset binary)",
        f"cast(`{column}` as binary)",
    )
    # MySQL 会把字符串字面量的引号转义后再存，实测形如 _utf8mb4\'valid\'；
    # 未转义形态也接受，避免规范化细节变化时误判为未收紧。
    value_forms = tuple(
        (
            f"cast(_utf8mb4\\'{value}\\' as char charset binary)",
            f"cast(_utf8mb4'{value}' as char charset binary)",
            f"cast(_utf8mb4\\'{value}\\' as binary)",
            f"cast('{value}' as binary)",
        )
        for value in values
    )
    return column_forms, value_forms


def _is_exact_clause(
    clause: str | None, column: str, values: tuple[str, ...]
) -> bool:
    """判定该表的 CHECK 是否已经是本 migration 的字节精确形。

    缺约束、列 CAST 不对、任一允许值缺字节精确 CAST、或只有旧 `IN (...)`，
    一律视为未收紧（重跑时重新 DROP+ADD）。
    """
    if not clause:
        return False
    text = " ".join(clause.split()).lower()
    column_forms, value_forms = _canonical_forms(column, values)
    if not any(form in text for form in column_forms):
        return False
    return all(any(form in text for form in forms) for forms in value_forms)


def _swap(conn: sa.Connection, *, exact: bool) -> None:
    for table, column, name, values in _COLUMNS:
        if exact:
            expression = f"CAST({column} AS BINARY) IN ({_exact_in(values)})"
            clause = _current_clause(conn, table=table, name=name)
            if _is_exact_clause(clause, column, values):
                # 上一次跨表批次在中途失败后重跑：这张表已经收紧了，跳过即可。
                continue
        else:
            expression = f"{column} IN ({_legacy_in(values)})"
        conn.exec_driver_sql(
            f"ALTER TABLE {table} DROP CHECK {name}, "
            f"ADD CONSTRAINT {name} CHECK ({expression})"
        )


def upgrade() -> None:
    conn = op.get_bind()
    invalid: dict[str, list[str]] = {}
    for table, column, _, values in _COLUMNS:
        rows = list(
            conn.execute(
                sa.text(
                    f"SELECT DISTINCT HEX({column}) FROM {table} "
                    f"WHERE CAST({column} AS BINARY) NOT IN ({_exact_in(values)}) "
                    "ORDER BY 1"
                )
            ).scalars()
        )
        if rows:
            invalid[f"{table}.{column}"] = rows
    if invalid:
        raise RuntimeError(
            f"{revision}: 枚举列存在非规范字节（HEX），未执行任何 DDL。"
            "请按上面列出的 HEX 人工核对并清理存量后重跑本 revision；"
            f"不要 LOWER/TRIM 归一化。明细: {invalid}"
        )
    _swap(conn, exact=True)


def downgrade() -> None:
    _swap(op.get_bind(), exact=False)
