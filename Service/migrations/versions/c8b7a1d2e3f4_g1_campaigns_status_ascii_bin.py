"""G1 campaigns.status ascii_bin collation + exact-byte CHECK

Revision ID: c8b7a1d2e3f4
Revises: f06c02c7a1b2
Create Date: 2026-11-26

G1：campaigns.status 原先使用库默认 utf8mb4_0900_ai_ci（大小写不敏感），绕过
ORM 写入的 'DRAFT' 能通过 CHECK，随后读接口按 SM06 八值枚举序列化时 500。

本迁移做三件事：
1. 存量归一化：按字节比较找出大小写/首尾空格变体，统一 LOWER(TRIM(status))；
2. 校验：归一化后仍不在八个合法状态（按字节精确比较）的存量值，列出 HEX 并
   抛错中止，不静默放行、不猜测映射；校验先于任何 MySQL 隐式提交的 DDL；
3. 列改 ascii_bin（拒绝非 ASCII 存储），并把 CHECK 收紧为
   `CAST(status AS BINARY) IN (CAST('draft' AS BINARY), ...)`——ascii_bin 本身是
   PAD SPACE，旧的 `status IN (...)` 仍会忽略尾随空格，`draft ` 能落库后读 500；
   字节比较可同时拒绝尾随空格、内嵌 NUL、制表符与大小写变体。

边界：
- 不做写入侧归一化：升级后新写非法值由 CHECK 在数据库层拒绝，不落库。
- 只改 campaigns.status 一列（含其 CHECK）；枚举值、索引、其他列不动。
- down 恢复原 utf8mb4_0900_ai_ci 与原 `status IN (...)` CHECK；已归一化的小写
  数据仍满足，但历史大小写/空格不恢复（不可逆点）。原 collation 是 NO PAD，
  旧 CHECK 降级后仍拒绝 'draft '（实测 3819），但因大小写不敏感，'DRAFT' 会
  再次被接受——本迁移修复的 500 根因在降级后重新出现。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "c8b7a1d2e3f4"
down_revision: str | None = "f06c02c7a1b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUSES = (
    "draft",
    "validating",
    "scheduled",
    "running",
    "paused",
    "completed",
    "cancelled",
    "failed",
)
_EXACT_IN = ", ".join(f"CAST('{value}' AS BINARY)" for value in _STATUSES)
_LEGACY_IN = ", ".join(f"'{value}'" for value in _STATUSES)
_NORMALIZED = "LOWER(TRIM(status))"


def _scalar(conn: sa.Connection, statement: str) -> int:
    return int(conn.execute(sa.text(statement)).scalar_one())


def upgrade() -> None:
    conn = op.get_bind()
    total = _scalar(conn, "SELECT COUNT(*) FROM campaigns")
    # 旧 collation 大小写不敏感，用 BINARY 比较才能数出真实的大小写/空格变体。
    changeable = _scalar(
        conn,
        "SELECT COUNT(*) FROM campaigns "
        f"WHERE CAST(status AS BINARY) <> CAST({_NORMALIZED} AS BINARY)",
    )
    conn.execute(
        sa.text(
            "UPDATE campaigns "
            f"SET status = {_NORMALIZED} "
            f"WHERE CAST(status AS BINARY) <> CAST({_NORMALIZED} AS BINARY)"
        )
    )
    invalid = list(
        conn.execute(
            sa.text(
                "SELECT DISTINCT HEX(status) FROM campaigns "
                f"WHERE CAST(status AS BINARY) NOT IN ({_EXACT_IN}) "
                "ORDER BY 1"
            )
        ).scalars()
    )
    if invalid:
        raise RuntimeError(
            "campaigns.status 归一化后仍存在非法值（HEX），拒绝静默放行: "
            f"{invalid}；total={total}, 归一化候选={changeable}"
        )
    # 以下 DDL 在 MySQL 上隐式提交；所有数据检查已先于它们完成。
    op.execute("ALTER TABLE campaigns DROP CHECK chk_campaigns_status")
    op.alter_column(
        "campaigns",
        "status",
        existing_type=sa.String(length=12),
        type_=mysql.VARCHAR(length=12, collation="ascii_bin"),
        existing_nullable=False,
        existing_server_default="draft",
    )
    op.execute(
        "ALTER TABLE campaigns ADD CONSTRAINT chk_campaigns_status "
        f"CHECK (CAST(status AS BINARY) IN ({_EXACT_IN}))"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE campaigns DROP CHECK chk_campaigns_status")
    op.alter_column(
        "campaigns",
        "status",
        existing_type=mysql.VARCHAR(length=12, collation="ascii_bin"),
        type_=mysql.VARCHAR(length=12),
        existing_nullable=False,
        existing_server_default="draft",
    )
    op.execute(
        "ALTER TABLE campaigns ADD CONSTRAINT chk_campaigns_status "
        f"CHECK (status in ({_LEGACY_IN}))"
    )
