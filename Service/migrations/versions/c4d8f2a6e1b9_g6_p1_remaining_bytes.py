"""G6-P1：剩余六列字节精确（关键词模式 / 通知类型渠道结果）

Revision ID: c4d8f2a6e1b9
Revises: b7c1e9a4d2f6
Create Date: 2026-11-26

P1 六列，全部在 DTO 或查询参数里按 `Literal` 收口，raw 写入大小写变体在
`utf8mb4_0900_ai_ci` 下能过旧 CHECK，随后读接口反序列化 500（该 collation 是
**NO PAD**，尾空格变体在 legacy `IN` 下本来就不相等、原本就被拒，不属本批缺口）：

- `keyword_rules.mode` / `keyword_rule_versions.mode`：exact/contains，规则创建
  与版本快照共用；
- `keyword_scan_runs.mode`：range/gap_fill，扫描创建与详情；
- `notification_deliveries.kind` / `channel`：member_invitation/password_reset、
  email（列表与查询参数 `Literal`）；
- `notification_attempts.outcome`：accepted/failed/unknown，投递尝试列表。

做法与 P0 一致：
- 不归一化：逐列 `CAST(col AS BINARY)` 预检，发现非规范存量即列 HEX 并在首条
  DDL 前 RuntimeError，不 LOWER/TRIM；
- 同一张表的多列合成**一条 ALTER**（`notification_deliveries` 的 kind+channel），
  避免两列各自 DROP+ADD 之间出现半收紧窗口；
- 不碰同表其它 CHECK（`chk_keyword_scan_runs_window`、
  `chk_notification_deliveries_lease/attempt_count`、
  `chk_notification_attempts_number` 等）、索引与列。

`messages.kind` 已由 `b7d4e9c1a2f3` 收紧，本批不碰它。

down 恢复原 `IN (...)`：即恢复大小写不敏感语义（不可逆点）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4d8f2a6e1b9"
down_revision: str | None = "b7c1e9a4d2f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    (
        "keyword_rules",
        "mode",
        "chk_keyword_rules_mode",
        ("exact", "contains"),
    ),
    (
        "keyword_rule_versions",
        "mode",
        "chk_keyword_rule_versions_mode",
        ("exact", "contains"),
    ),
    (
        "keyword_scan_runs",
        "mode",
        "chk_keyword_scan_runs_mode",
        ("range", "gap_fill"),
    ),
    (
        "notification_deliveries",
        "kind",
        "chk_notification_deliveries_kind",
        ("member_invitation", "password_reset"),
    ),
    (
        "notification_deliveries",
        "channel",
        "chk_notification_deliveries_channel",
        ("email",),
    ),
    (
        "notification_attempts",
        "outcome",
        "chk_notification_attempts_outcome",
        ("accepted", "failed", "unknown"),
    ),
)


def _exact_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"CAST('{value}' AS BINARY)" for value in values)


def _legacy_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def _by_table() -> dict[str, list[tuple[str, str, tuple[str, ...]]]]:
    grouped: dict[str, list[tuple[str, str, tuple[str, ...]]]] = {}
    for table, column, name, values in _COLUMNS:
        grouped.setdefault(table, []).append((column, name, values))
    return grouped


def _swap(conn: sa.Connection, *, exact: bool) -> None:
    for table, entries in _by_table().items():
        parts = []
        for column, name, values in entries:
            if exact:
                expression = f"CAST({column} AS BINARY) IN ({_exact_in(values)})"
            else:
                expression = f"{column} IN ({_legacy_in(values)})"
            parts.append(f"DROP CHECK {name}")
            parts.append(f"ADD CONSTRAINT {name} CHECK ({expression})")
        conn.exec_driver_sql(f"ALTER TABLE {table} {', '.join(parts)}")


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
