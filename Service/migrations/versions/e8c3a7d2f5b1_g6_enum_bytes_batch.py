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
  upgrade 会跳过已是字节精确的约束（按 information_schema 比对），只补剩下的。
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


def _current_clause(conn: sa.Connection, name: str) -> str | None:
    row = conn.execute(
        sa.text(
            "SELECT check_clause FROM information_schema.check_constraints "
            "WHERE constraint_schema = DATABASE() AND constraint_name = :name"
        ),
        {"name": name},
    ).scalar_one_or_none()
    return None if row is None else " ".join(str(row).split())


def _swap(conn: sa.Connection, *, exact: bool) -> None:
    for table, column, name, values in _COLUMNS:
        if exact:
            expression = f"CAST({column} AS BINARY) IN ({_exact_in(values)})"
        else:
            expression = f"{column} IN ({_legacy_in(values)})"
        clause = " ".join(
            _current_clause(conn, name) or ""
        ).lower()
        already_exact = "cast(" in clause and "as binary" in clause
        if exact and already_exact:
            # 上一次跨表批次在中途失败后重跑：这张表已经收紧了，跳过即可。
            continue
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
