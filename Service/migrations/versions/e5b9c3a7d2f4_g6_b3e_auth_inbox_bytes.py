"""G6-3e：认证挑战/会话/配置/事件收件箱六列枚举字节精确

Revision ID: e5b9c3a7d2f4
Revises: c9e4b7d2a6f1
Create Date: 2026-11-26

G6 第三批 e（按 TASKS 第 880 行列集）：登录挑战用途与状态、会话访问模式、配置修订
来源与校验状态、provider 事件收件箱状态六列，旧 CHECK 用默认 `utf8mb4_0900_ai_ci`
的 `IN (...)` 比较（NO PAD，尾空格本来就不相等；真实缺口是大小写不敏感）。这六列
都不进响应 `Literal`，收益在库层状态机与审计一致性：raw 写入 `'LOGIN'`、`'PASSED'`,
`'PROCESSED'` 一类变体会落库，随后服务层按枚举字面量比较时走错分支，或让「挑战已
消费」「配置已生效」「事件已处理」的判断与库中值不一致：

- `auth_challenges.purpose` / `.status`
- `auth_sessions.access_mode`
- `configuration_revisions.origin` / `.validation`
- `connection_event_inbox.status`

做法与 P0/P1/3a–3d 一致：
- 不归一化：逐列 `CAST(col AS BINARY)` 预检，发现非规范存量即列 HEX 并在首条
  DDL 前 RuntimeError，不 LOWER/TRIM；
- 同一张表的多列合成**一条 ALTER**（`auth_challenges`、`configuration_revisions`
  各两列），不留同表 CHECK 半收紧窗口；
- 值集只换比较方式，不增删允许值；
- **复合 CHECK 结构一律不动**：`chk_configuration_revisions_validation_shape`、
  `chk_configuration_revisions_initial_shape`、`chk_configuration_revisions_active_passed`
  继续用等号/IN 做字段组合判定（3g 判定为保留）；3c 已收紧的
  `chk_auth_challenges_audience`、3a 已收紧的 `chk_auth_sessions_status` 同样不动，
  本批只让六列单列值域成为唯一收紧点。

down 逐字恢复原 `IN (...)`：即恢复大小写不敏感语义（不可逆点）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5b9c3a7d2f4"
down_revision: str | None = "c9e4b7d2a6f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    (
        "auth_challenges",
        "purpose",
        "chk_auth_challenges_purpose",
        ("login", "mfa_enrollment"),
    ),
    (
        "auth_challenges",
        "status",
        "chk_auth_challenges_status",
        ("pending", "consumed", "expired", "locked"),
    ),
    (
        "auth_sessions",
        "access_mode",
        "chk_auth_sessions_access_mode",
        ("normal", "restricted"),
    ),
    (
        "configuration_revisions",
        "origin",
        "chk_configuration_revisions_origin",
        ("initial", "candidate", "defaults", "rollback"),
    ),
    (
        "configuration_revisions",
        "validation",
        "chk_configuration_revisions_validation",
        ("pending", "passed", "failed"),
    ),
    (
        "connection_event_inbox",
        "status",
        "chk_connection_event_inbox_status",
        ("pending", "processing", "processed", "failed"),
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
