"""G6-P0：三列状态字节精确（导入作业 / 附件 / 通知投递）

Revision ID: b7c1e9a4d2f6
Revises: e8c3a7d2f5b1
Create Date: 2026-11-26

stage 2 的 P0 三列。三列都在响应 DTO / 状态机里按封闭枚举使用，raw 写入大小写
变体在 `utf8mb4_0900_ai_ci` 下能过旧 CHECK，随后读接口 Literal 反序列化 500
（附件/导入）或让投递状态机误判（通知）。该 collation 是 **NO PAD**：尾空格变体
在 legacy `IN` 下本来就不相等、原本就被拒，不属本批缺口。

- `contact_imports.status`：导入作业状态（validating/ready/processing/completed/
  failed/cancelled），由导入 API 与 worker 写入；
- `message_attachments.status`：入站附件拉取/扫描状态（pending_fetch/fetching/
  retrying/scanning/ready/rejected/failed）；
- `notification_deliveries.status`：通知投递状态（pending/processing/retrying/
  accepted/failed/unknown）。

做法与 G6 前几批一致：
- 不归一化：preflight 按 `CAST(col AS BINARY)` 找非规范存量，发现即列 HEX 并
  在首条 DDL 前 RuntimeError，不 LOWER/TRIM、不猜测映射；
- 每表单条 ALTER 里 DROP+ADD，避免同列两条 CHECK 前后不一致的窗口；
- 不碰同表其它 CHECK（`chk_contact_imports_source_*`、
  `chk_message_attachments_fetch/scan_attempt`、
  `chk_notification_deliveries_kind/channel/lease/attempt_count` 等）与索引、列。

down 恢复原 `IN (...)`：即恢复大小写不敏感语义（不可逆点）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7c1e9a4d2f6"
down_revision: str | None = "e8c3a7d2f5b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    (
        "contact_imports",
        "status",
        "chk_contact_imports_status",
        ("validating", "ready", "processing", "completed", "failed", "cancelled"),
    ),
    (
        "message_attachments",
        "status",
        "chk_message_attachments_status",
        (
            "pending_fetch",
            "fetching",
            "retrying",
            "scanning",
            "ready",
            "rejected",
            "failed",
        ),
    ),
    (
        "notification_deliveries",
        "status",
        "chk_notification_deliveries_status",
        ("pending", "processing", "retrying", "accepted", "failed", "unknown"),
    ),
)


def _exact_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"CAST('{value}' AS BINARY)" for value in values)


def _legacy_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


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
            f"{revision}: 状态列存在非规范字节（HEX），未执行任何 DDL。"
            "请按上面列出的 HEX 人工核对并清理存量后重跑本 revision；"
            f"不要 LOWER/TRIM 归一化。明细: {invalid}"
        )
    for table, column, name, values in _COLUMNS:
        expression = f"CAST({column} AS BINARY) IN ({_exact_in(values)})"
        conn.exec_driver_sql(
            f"ALTER TABLE {table} DROP CHECK {name}, "
            f"ADD CONSTRAINT {name} CHECK ({expression})"
        )


def downgrade() -> None:
    conn = op.get_bind()
    for table, column, name, values in _COLUMNS:
        expression = f"{column} IN ({_legacy_in(values)})"
        conn.exec_driver_sql(
            f"ALTER TABLE {table} DROP CHECK {name}, "
            f"ADD CONSTRAINT {name} CHECK ({expression})"
        )
