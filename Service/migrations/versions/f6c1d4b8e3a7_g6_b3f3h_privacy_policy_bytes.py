"""G6-3f+3h：隐私擦除/身份/策略/事件/票据/投递八列枚举字节精确

Revision ID: f6c1d4b8e3a7
Revises: e5b9c3a7d2f4
Create Date: 2026-11-26

G6 第三批 f+h 合并一笔（45 条口径的最后 8 条）：联系人身份类型、消息策略判定、
擦除文件原因与状态、擦除回执阶段、连接事件目标状态、下载票据主体类型、投递结果。
旧 CHECK 用默认 `utf8mb4_0900_ai_ci` 的 `IN (...)` 比较（NO PAD，尾空格本来就不
相等；真实缺口是大小写不敏感）。raw 写入 `'MSISDN'`、`'ALLOW'`、`'FAILED'`、
`'ACTIVE'` 一类变体会落库，随后服务层按枚举字面量比较走错分支，或让擦除完成、
策略放行、事件状态与库中值不一致：

- `contact_identities.identity_type`（lid/msisdn）
- `message_policy_checks.decision`（allow/deny）
- `privacy_erase_files.reason` / `.status`
- `privacy_erase_receipts.phase`
- `connection_events.to_state`（复用 `_CONNECTION_STATES` 的同源值集）
- `download_tickets.subject_type`（单值，原式为等号）
- `delivery_attempts.outcome`（**可空**，原式含 `IS NULL OR`）

做法与 P0/P1/3a–3e 一致：
- 不归一化：逐列 `CAST(col AS BINARY)` 预检，发现非规范存量即列 HEX 并在首条
  DDL 前 RuntimeError，不 LOWER/TRIM；
- 同一张表的多列合成**一条 ALTER**（`privacy_erase_files` 两列），不留同表 CHECK
  半收紧窗口；
- 值集只换比较方式，不增删允许值；
- **可空列保留 NULL 分支**：`delivery_attempts.outcome` 仍允许 NULL，不加 NOT NULL、
  不绑 `finished_at`，只把 `in (...)` 换成字节精确比较；
- **复合 CHECK 结构一律不动**：`chk_privacy_erase_files_status_shape`、
  `chk_privacy_erase_receipts_phase_shape`（3g #5/#6 判定为保留）继续用等号/IN 做
  字段组合判定，本批只让单列值域成为唯一收紧点。

down 逐字恢复原语义（不可逆点）：多值恢复 `IN (...)`、单值（
`download_tickets.subject_type`）恢复原等号、可空列（`delivery_attempts.outcome`）
保留 `IS NULL OR` 前缀。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f6c1d4b8e3a7"
down_revision: str | None = "e5b9c3a7d2f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (table, column, constraint, allowed values, nullable)
_COLUMNS: tuple[tuple[str, str, str, tuple[str, ...], bool], ...] = (
    (
        "contact_identities",
        "identity_type",
        "chk_contact_identities_type",
        ("lid", "msisdn"),
        False,
    ),
    (
        "message_policy_checks",
        "decision",
        "chk_message_policy_checks_decision",
        ("allow", "deny"),
        False,
    ),
    (
        "privacy_erase_files",
        "reason",
        "chk_privacy_erase_files_reason",
        (
            "privacy_export",
            "contact_export",
            "import_source",
            "import_errors_export",
            "message_attachment",
        ),
        False,
    ),
    (
        "privacy_erase_files",
        "status",
        "chk_privacy_erase_files_status",
        ("pending", "deleted", "failed"),
        False,
    ),
    (
        "privacy_erase_receipts",
        "phase",
        "chk_privacy_erase_receipts_phase",
        ("preflight", "files", "database", "succeeded", "failed"),
        False,
    ),
    (
        "connection_events",
        "to_state",
        "chk_connection_events_to_state",
        (
            "pending_authorization",
            "verifying",
            "active",
            "degraded",
            "disabled",
            "revoked",
            "error",
            "archived",
        ),
        False,
    ),
    (
        "download_tickets",
        "subject_type",
        "chk_download_tickets_subject_type",
        ("member",),
        False,
    ),
    (
        "delivery_attempts",
        "outcome",
        "chk_delivery_attempts_outcome",
        ("accepted", "rejected", "unknown"),
        True,
    ),
)


def _exact_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"CAST('{value}' AS BINARY)" for value in values)


def _legacy_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def _expression(column: str, values: tuple[str, ...], *, exact: bool, nullable: bool) -> str:
    if exact:
        body = f"CAST({column} AS BINARY) IN ({_exact_in(values)})"
    elif len(values) == 1:
        # down 逐字恢复原式：`download_tickets.subject_type` 原本就是等号，
        # 不能退化成 IN 单元素（语义等价但不是原子句）。
        body = f"{column}='{values[0]}'"
    else:
        body = f"{column} IN ({_legacy_in(values)})"
    if nullable:
        return f"{column} IS NULL OR {body}"
    return body


def _by_table() -> dict[str, list[tuple[str, str, tuple[str, ...], bool]]]:
    grouped: dict[str, list[tuple[str, str, tuple[str, ...], bool]]] = {}
    for table, column, name, values, nullable in _COLUMNS:
        grouped.setdefault(table, []).append((column, name, values, nullable))
    return grouped


def _swap(conn: sa.Connection, *, exact: bool) -> None:
    for table, entries in _by_table().items():
        parts = []
        for column, name, values, nullable in entries:
            expression = _expression(column, values, exact=exact, nullable=nullable)
            parts.append(f"DROP CHECK {name}")
            parts.append(f"ADD CONSTRAINT {name} CHECK ({expression})")
        conn.exec_driver_sql(f"ALTER TABLE {table} {', '.join(parts)}")


def upgrade() -> None:
    conn = op.get_bind()
    invalid: dict[str, list[str]] = {}
    for table, column, _, values, _nullable in _COLUMNS:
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
