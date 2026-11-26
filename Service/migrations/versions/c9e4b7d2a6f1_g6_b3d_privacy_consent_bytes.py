"""G6-3d：隐私/支持访问/额度/同意七列枚举字节精确

Revision ID: c9e4b7d2a6f1
Revises: b6f2d8a1c507
Create Date: 2026-11-26

G6 第三批 d：隐私请求主体/动作/决策、支持访问审批决策、额度预留状态、同意事件
用途与动作七列，旧 CHECK 用默认 `utf8mb4_0900_ai_ci` 的 `IN (...)` 比较（NO PAD，
尾空格本来就不相等；真实缺口是大小写不敏感），raw 写入 `'EXPORT'` 一类变体会落库，
随后在响应 `Literal`（`PrivacySubjectType`/`PrivacyAction`/`PrivacyDecision`/审批
决策/同意对）反序列化时 500，或让额度状态机按大小写判错：

- `privacy_requests.subject_type` / `.action` / `.decision`
- `support_access_requests.decision`
- `quota_reservations.status`
- `consent_events.purpose` / `.action`

做法与 P0/P1/3a/3b/3c 一致：
- 不归一化：逐列 `CAST(col AS BINARY)` 预检，发现非规范存量即列 HEX 并在首条
  DDL 前 RuntimeError，不 LOWER/TRIM；
- 同一张表的多列合成**一条 ALTER**（`privacy_requests` 三列、`consent_events`
  两列），不留同表 CHECK 半收紧窗口；
- 值集只换比较方式，不增删允许值；
- `privacy_requests.decision` 被复合 `chk_privacy_requests_decision_shape` 引用
  （等号形态、结构性判定），按 3g 判定**结构不动**，由收紧后的单列值域守门；
  同表其它 CHECK、索引与列不动。

down 逐字恢复原 `IN (...)`：即恢复大小写不敏感语义（不可逆点）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c9e4b7d2a6f1"
down_revision: str | None = "b6f2d8a1c507"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    (
        "privacy_requests",
        "subject_type",
        "chk_privacy_requests_subject_type",
        ("contact", "visitor", "site_identity"),
    ),
    (
        "privacy_requests",
        "action",
        "chk_privacy_requests_action",
        ("export", "erase"),
    ),
    (
        "privacy_requests",
        "decision",
        "chk_privacy_requests_decision",
        ("pending", "approved", "rejected"),
    ),
    (
        "support_access_requests",
        "decision",
        "chk_support_access_requests_decision",
        ("pending", "approved", "rejected"),
    ),
    (
        "quota_reservations",
        "status",
        "chk_quota_reservations_status",
        ("reserved", "consumed", "released", "reconciliation_required"),
    ),
    (
        "consent_events",
        "purpose",
        "chk_consent_events_purpose",
        ("service", "marketing"),
    ),
    (
        "consent_events",
        "action",
        "chk_consent_events_action",
        ("grant", "withdraw"),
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
