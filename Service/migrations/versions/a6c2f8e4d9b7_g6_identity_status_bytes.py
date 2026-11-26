"""G6-T1 tenants.status / memberships.status 字节精确 CHECK

Revision ID: a6c2f8e4d9b7
Revises: f4b8d2e6a1c3
Create Date: 2026-11-26

G6-T1 第五批（identity 模块）。这两列既是出参 Literal/StrEnum 的输入，也被服务
层用 `status == "active"` 之类的 Python 比较做鉴权前置：raw 写入 'ACTIVE' 会让
判定落到「不活跃」（多数 fail-closed）。该 collation 是 **NO PAD**：尾空格变体在
legacy `IN (...)` 下本来就不相等、原本就被拒，不属本批缺口——本批修掉的是
**大小写不敏感**。

与其它批同形：预检 HEX 中止 → 每表一条 ALTER DROP+ADD → 不改列类型/collation。
down 恢复原 `IN (...)`，即恢复大小写不敏感语义（不可逆点）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a6c2f8e4d9b7"
down_revision: str | None = "f4b8d2e6a1c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    ("tenants", "status", "chk_tenants_status", ("active", "suspended", "expired", "archived")),
    ("memberships", "status", "chk_memberships_status", ("invited", "active", "disabled", "removed")),
)


def _exact_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"CAST('{value}' AS BINARY)" for value in values)


def _legacy_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def _swap(conn: sa.Connection, *, exact: bool) -> None:
    for table, column, name, values in _COLUMNS:
        if exact:
            expression = f"CAST({column} AS BINARY) IN ({_exact_in(values)})"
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
            f"{revision}: identity 枚举列存在非规范字节（HEX），拒绝静默归一化: {invalid}"
        )
    _swap(conn, exact=True)


def downgrade() -> None:
    _swap(op.get_bind(), exact=False)
