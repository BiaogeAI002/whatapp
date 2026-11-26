"""G6-T1 business_connections.status 字节精确 CHECK

Revision ID: f4b8d2e6a1c3
Revises: e2a7c4d9f1b8
Create Date: 2026-11-26

G6-T1 第四批（connections 模块）。连接状态直接进连接页的 StrEnum 出参，并参与
发送门禁判断；raw 写入大小写变体会落库后 500 或让状态机判错。该 collation 是
**NO PAD**：尾空格/空白变体在 legacy `IN (...)` 下本来就不相等、原本就被拒，
不属本批缺口——本批修掉的是**大小写不敏感**。

与前三批同形：预检 HEX 中止 → 单条 ALTER DROP+ADD → 不改列类型/collation。
同表的 `chk_business_connections_provider`、`connection_events.to_state` 与
生成列 `active_external_number_id` 都不动（本批只收 status）。
down 恢复原 `IN (...)`，即恢复大小写不敏感语义（不可逆点）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f4b8d2e6a1c3"
down_revision: str | None = "e2a7c4d9f1b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "business_connections"
_COLUMN = "status"
_CONSTRAINT = "chk_business_connections_status"
_VALUES = (
    "pending_authorization",
    "verifying",
    "active",
    "degraded",
    "disabled",
    "revoked",
    "error",
    "archived",
)


def _exact_in() -> str:
    return ", ".join(f"CAST('{value}' AS BINARY)" for value in _VALUES)


def _legacy_in() -> str:
    return ", ".join(f"'{value}'" for value in _VALUES)


def upgrade() -> None:
    conn = op.get_bind()
    invalid = list(
        conn.execute(
            sa.text(
                f"SELECT DISTINCT HEX({_COLUMN}) FROM {_TABLE} "
                f"WHERE CAST({_COLUMN} AS BINARY) NOT IN ({_exact_in()}) ORDER BY 1"
            )
        ).scalars()
    )
    if invalid:
        raise RuntimeError(
            f"{revision}: {_TABLE}.{_COLUMN} 存在非规范字节（HEX），拒绝静默归一化: {invalid}"
        )
    conn.exec_driver_sql(
        f"ALTER TABLE {_TABLE} DROP CHECK {_CONSTRAINT}, "
        f"ADD CONSTRAINT {_CONSTRAINT} "
        f"CHECK (CAST({_COLUMN} AS BINARY) IN ({_exact_in()}))"
    )


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        f"ALTER TABLE {_TABLE} DROP CHECK {_CONSTRAINT}, "
        f"ADD CONSTRAINT {_CONSTRAINT} CHECK ({_COLUMN} IN ({_legacy_in()}))"
    )
