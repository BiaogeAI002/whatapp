"""G6-T1 messages.direction / messages.kind 字节精确 CHECK

Revision ID: b7d4e9c1a2f3
Revises: c8b7a1d2e3f4
Create Date: 2026-11-26

G6：`messages.direction`/`kind` 原用库默认 utf8mb4_0900_ai_ci（大小写不敏感、
NO PAD）比对 `IN ('inbound','outbound')` 之类的字面量。绕过 ORM 的 raw 写入
（运维 SQL、导入/回填、迁移修补）可以落库 'INBOUND'、'inbound ' 等变体，
随后读接口按 Literal 枚举反序列化时 500。

本迁移把两条 CHECK 收紧为字节精确比较：
- `chk_messages_direction`：CAST(direction AS BINARY) IN (CAST('inbound' AS BINARY), ...)
- `chk_messages_kind`：CAST(kind AS BINARY) IN (CAST('text' AS BINARY), ...)

边界与取舍：
- 不做存量归一化：这两列没有已证坏值；预检发现非法值时列出 HEX 并抛错中止，
  不静默 LOWER/TRIM、不猜测映射（与 G1/C 的结论一致）。
- 不改列类型/collation：二进制 CAST 已拒绝大小写变体、首尾空格、制表符、内嵌
  NUL 与非 ASCII。DDL 是否只做校验扫描而不重建表、以及元数据锁时长，本仓未实测
  （not_run）；不要把它当作运维窗口的保障。
- 不碰其它 CHECK（`chk_messages_outbound_intent` 等复合规则）、索引与列。
- DROP+ADD 放在**同一条 ALTER** 里，避免两条 CHECK 前后不一致的窗口；MySQL
  单条 ALTER 失败后的残留状态未在本仓实测，预检才是主保障。
- down 恢复原 `IN (...)` 表达式：恢复大小写不敏感语义（可再次写入 'INBOUND'），
  属不可逆点，docstring 记录。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7d4e9c1a2f3"
down_revision: str | None = "c8b7a1d2e3f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("direction", "chk_messages_direction", ("inbound", "outbound")),
    ("kind", "chk_messages_kind", ("text", "media", "template")),
)


def _exact_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"CAST('{value}' AS BINARY)" for value in values)


def _legacy_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def _invalid_values(conn: sa.Connection, column: str, values: tuple[str, ...]) -> list[str]:
    return list(
        conn.execute(
            sa.text(
                f"SELECT DISTINCT HEX({column}) FROM messages "
                f"WHERE CAST({column} AS BINARY) NOT IN ({_exact_in(values)}) ORDER BY 1"
            )
        ).scalars()
    )


def _swap_checks(conn: sa.Connection, *, exact: bool) -> None:
    clauses: list[str] = []
    for column, name, values in _COLUMNS:
        values_sql = _exact_in(values) if exact else _legacy_in(values)
        if exact:
            clauses.append(f"DROP CHECK {name}")
            clauses.append(
                f"ADD CONSTRAINT {name} "
                f"CHECK (CAST({column} AS BINARY) IN ({values_sql}))"
            )
        else:
            clauses.append(f"DROP CHECK {name}")
            clauses.append(f"ADD CONSTRAINT {name} CHECK ({column} IN ({values_sql}))")
    conn.exec_driver_sql("ALTER TABLE messages " + ", ".join(clauses))


def upgrade() -> None:
    conn = op.get_bind()
    invalid = {
        column: hex_values
        for column, _, values in _COLUMNS
        if (hex_values := _invalid_values(conn, column, values))
    }
    if invalid:
        raise RuntimeError(
            "messages 的 direction/kind 存在非规范字节（HEX），拒绝静默归一化: "
            f"{invalid}"
        )
    # 数据检查先于 DDL：MySQL 的 ALTER 会隐式提交，不能让半截状态出现在坏数据上。
    _swap_checks(conn, exact=True)


def downgrade() -> None:
    _swap_checks(op.get_bind(), exact=False)
