"""G6-T1 message_attachments.media_type / message_receipts.status 字节精确 CHECK

Revision ID: c9e5f1a3b7d2
Revises: b7d4e9c1a2f3
Create Date: 2026-11-26

G6-T1 第二批（conversations 模块剩余两列）。两列都在读接口以 Literal 枚举
反序列化（附件媒体类型、送达回执状态），raw 写入大小写变体会落库后 500。
该 collation 是 **NO PAD**：尾空格/空白变体在 legacy `IN (...)` 下本来就不相等、
原本就被拒，不属本批缺口——本批修掉的是**大小写不敏感**。

与上一批同一套做法：
- 预检按 CAST(col AS BINARY) 找非规范存量，发现即列 HEX 抛错中止，不归一化；
- 每表一条 ALTER 同时 DROP+ADD CHECK，避免中途无约束窗口；
- 不改列类型/collation，不碰同表其它 CHECK（如 chk_message_attachments_status）。

down 恢复原 `IN (...)` 表达式，即恢复大小写不敏感语义（不可逆点）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c9e5f1a3b7d2"
down_revision: str | None = "b7d4e9c1a2f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    (
        "message_attachments",
        "media_type",
        "chk_message_attachments_media_type",
        ("image", "document"),
    ),
    (
        "message_receipts",
        "status",
        "chk_message_receipts_status",
        ("accepted", "delivered", "read", "failed"),
    ),
)


def _exact_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"CAST('{value}' AS BINARY)" for value in values)


def _legacy_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def _swap(conn: sa.Connection, *, exact: bool) -> None:
    for table, column, name, values in _COLUMNS:
        if exact:
            values_sql = _exact_in(values)
            expression = f"CAST({column} AS BINARY) IN ({values_sql})"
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
        raise RuntimeError(f"{revision}: 枚举列存在非规范字节（HEX），拒绝静默归一化: {invalid}")
    # 数据检查先于 DDL：MySQL ALTER 隐式提交，坏数据上不能留半截约束状态。
    _swap(conn, exact=True)


def downgrade() -> None:
    _swap(op.get_bind(), exact=False)
