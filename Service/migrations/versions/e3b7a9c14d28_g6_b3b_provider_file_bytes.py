"""G6-3b：会话/连接/文件七列枚举字节精确

Revision ID: e3b7a9c14d28
Revises: d8a4e2f6c1b3
Create Date: 2026-11-26

G6 第三批 b：补账证据、连接 provider、文件用途、导入来源与导出数据集七列，旧
CHECK 用默认 `utf8mb4_0900_ai_ci` 的 `IN (...)` 比较，大小写不敏感，raw 写入
`'EVOLUTION'` 一类变体会落库，随后在响应 `Literal` 反序列化时 500，或让业务按
provider/purpose 选错分支。该 collation 是 **NO PAD**：尾空格变体在 legacy `IN`
下本来就不相等、原本就被拒，不属本批缺口（回归里保留尾空格用例只作不变量）：

- `message_reconciliation_records.target_status` / `.evidence_kind`（补账证据）
- `provider_configs.provider` / `business_connections.provider`
- `files.purpose`（文件用途主开关）
- `contact_imports.source_kind`
- `export_jobs.dataset`

做法与 P0/P1/3a 一致：
- 不归一化：逐列 `CAST(col AS BINARY)` 预检，发现非规范存量即列 HEX 并在首条
  DDL 前 RuntimeError，不 LOWER/TRIM；
- 同一张表的多列合成**一条 ALTER**（`message_reconciliation_records` 两列），
  不留同表 CHECK 半收紧窗口；
- 值集只换比较方式，不增删允许值；
- 不碰同表其它 CHECK（`chk_files_creator_shape`、`chk_files_upload_terminal_shape`、
  `chk_contact_imports_source_shape`、`chk_business_connections_status` 等）、
  生成列、索引与列。

down 逐字恢复原 `IN (...)`：即恢复大小写不敏感语义（不可逆点）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e3b7a9c14d28"
down_revision: str | None = "d8a4e2f6c1b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    (
        "message_reconciliation_records",
        "target_status",
        "chk_message_reconciliation_records_target",
        ("accepted", "delivered", "read", "failed"),
    ),
    (
        "message_reconciliation_records",
        "evidence_kind",
        "chk_message_reconciliation_records_evidence",
        ("provider_export", "support_ticket"),
    ),
    (
        "provider_configs",
        "provider",
        "chk_provider_configs_provider",
        ("evolution",),
    ),
    (
        "business_connections",
        "provider",
        "chk_business_connections_provider",
        ("evolution",),
    ),
    (
        "files",
        "purpose",
        "chk_files_purpose",
        ("contact_import", "export", "message_attachment"),
    ),
    (
        "contact_imports",
        "source_kind",
        "chk_contact_imports_source_kind",
        ("manual", "csv", "xls", "xlsx"),
    ),
    (
        "export_jobs",
        "dataset",
        "chk_export_jobs_dataset",
        ("import_errors", "contacts", "privacy_contact"),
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
