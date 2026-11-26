"""G6-3a：会话/密钥/作业状态机八列字节精确

Revision ID: d8a4e2f6c1b3
Revises: c4d8f2a6e1b9
Create Date: 2026-11-26

G6 第三批 a：状态机类八列，旧 CHECK 用默认 `utf8mb4_0900_ai_ci` 的 `IN (...)`
比较，大小写不敏感，raw 写入 `'ACTIVE'` 一类的变体会落库，随后在会话/密钥/作业
响应里按 `Literal` 反序列化 500，或让状态机按大小写判错。该 collation 是
**NO PAD**：尾空格变体在 legacy `IN` 下本来就不相等、原本就被拒，不属本批缺口
（回归里的尾空格用例只作不变量）：

- `job_runs.status` / `job_runs.initiator_type`（T 作业状态机与发起人）
- `platform_job_runs.status` / `platform_job_runs.initiator_type`（P 作业）
- `api_keys.status`
- `auth_sessions.status`
- `platform_sessions.status`
- `support_sessions.status`

做法与 P0/P1 一致：
- 不归一化：逐列 `CAST(col AS BINARY)` 预检，发现非规范存量即列 HEX 并在首条
  DDL 前 RuntimeError，不 LOWER/TRIM；
- 同一张表的多列合成**一条 ALTER**（`job_runs`、`platform_job_runs` 各两列），
  避免同表两条 CHECK 半收紧窗口；
- 值集只换比较方式，不增删允许值；
- 不碰同表其它 CHECK（`chk_platform_job_runs_cancel_request_pair`、
  `chk_auth_sessions_access_mode` 等）、索引与列。

down 恢复原 `IN (...)`：即恢复大小写不敏感语义（不可逆点）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d8a4e2f6c1b3"
down_revision: str | None = "c4d8f2a6e1b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    (
        "job_runs",
        "status",
        "chk_job_runs_status",
        ("pending", "running", "retrying", "succeeded", "failed", "cancelled"),
    ),
    (
        "job_runs",
        "initiator_type",
        "chk_job_runs_initiator",
        ("member", "api_key", "system"),
    ),
    (
        "platform_job_runs",
        "status",
        "chk_platform_job_runs_status",
        ("pending", "running", "retrying", "succeeded", "failed", "cancelled"),
    ),
    (
        "platform_job_runs",
        "initiator_type",
        "chk_platform_job_runs_initiator",
        ("platform_member", "system"),
    ),
    ("api_keys", "status", "chk_api_keys_status", ("active", "revoked", "expired")),
    (
        "auth_sessions",
        "status",
        "chk_auth_sessions_status",
        ("active", "revoked", "expired"),
    ),
    (
        "platform_sessions",
        "status",
        "chk_platform_sessions_status",
        ("active", "revoked", "expired"),
    ),
    (
        "support_sessions",
        "status",
        "chk_support_sessions_status",
        ("active", "revoked", "expired"),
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
            f"{revision}: 状态列存在非规范字节（HEX），未执行任何 DDL。"
            "请按上面列出的 HEX 人工核对并清理存量后重跑本 revision；"
            f"不要 LOWER/TRIM 归一化。明细: {invalid}"
        )
    _swap(conn, exact=True)


def downgrade() -> None:
    _swap(op.get_bind(), exact=False)
