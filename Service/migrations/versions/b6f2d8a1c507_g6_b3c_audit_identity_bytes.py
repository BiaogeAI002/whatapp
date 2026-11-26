"""G6-3c：审计/身份/授权九列枚举字节精确

Revision ID: b6f2d8a1c507
Revises: e3b7a9c14d28
Create Date: 2026-11-26

G6 第三批 c：审计结果与操作者、挑战受众、组织类型、平台成员状态、授权主体、
幂等记录操作者九列，旧 CHECK 用默认 `utf8mb4_0900_ai_ci` 的 `IN (...)` 比较
（NO PAD，尾空格本来就不相等；真实缺口是大小写不敏感），raw 写入 `'ACTOR'`
一类大小写变体会落库，随后在响应 `Literal` 反序列化时 500，或让审计/授权按
大小写判错：

- `audit_logs.actor_type` / `audit_logs.result`
- `platform_audit_logs.actor_type` / `platform_audit_logs.result`
- `auth_challenges.audience`
- `organizations.kind`
- `platform_memberships.status`
- `resource_grants.subject_type`
- `idempotency_records.actor_type`

做法与 P0/P1/3a/3b 一致：
- 不归一化：逐列 `CAST(col AS BINARY)` 预检，发现非规范存量即列 HEX 并在首条
  DDL 前 RuntimeError，不 LOWER/TRIM；
- 同一张表的多列合成**一条 ALTER**（两张审计表各两列），不留同表 CHECK 半收紧
  窗口；
- 值集只换比较方式，不增删允许值；
- 这九列没有被任何复合 CHECK 引用，故只替换目标 CHECK；同表其它 CHECK
  （`chk_auth_challenges_purpose`、`chk_auth_challenges_status`，属 3e 内部批）、
  索引与列不动。

down 逐字恢复原 `IN (...)`：即恢复大小写不敏感语义（不可逆点）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b6f2d8a1c507"
down_revision: str | None = "e3b7a9c14d28"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    (
        "audit_logs",
        "actor_type",
        "chk_audit_logs_actor_type",
        ("member", "api_key", "system"),
    ),
    ("audit_logs", "result", "chk_audit_logs_result", ("success", "failure")),
    (
        "platform_audit_logs",
        "actor_type",
        "chk_platform_audit_logs_actor_type",
        ("platform_member", "system"),
    ),
    (
        "platform_audit_logs",
        "result",
        "chk_platform_audit_logs_result",
        ("success", "failure"),
    ),
    (
        "auth_challenges",
        "audience",
        "chk_auth_challenges_audience",
        ("platform", "tenant"),
    ),
    (
        "organizations",
        "kind",
        "chk_organizations_kind",
        ("department", "agency"),
    ),
    (
        "platform_memberships",
        "status",
        "chk_platform_memberships_status",
        ("active", "disabled"),
    ),
    (
        "resource_grants",
        "subject_type",
        "chk_resource_grants_subject",
        ("member", "organization"),
    ),
    (
        "idempotency_records",
        "actor_type",
        "chk_idempotency_records_actor_type",
        ("member", "api_key", "visitor_tab"),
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
