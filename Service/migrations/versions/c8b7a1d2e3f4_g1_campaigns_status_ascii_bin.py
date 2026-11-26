"""G1 campaigns.status ascii_bin collation

Revision ID: c8b7a1d2e3f4
Revises: f06c02c7a1b2
Create Date: 2026-11-26

G1：campaigns.status 原先使用库默认 utf8mb4_0900_ai_ci（大小写不敏感），绕过
ORM 写入的 'DRAFT' 能通过 CHECK，随后读接口按 SM06 八值枚举序列化时 500。
本迁移把该列改为 ascii_bin（字节比较、拒绝非 ASCII），并在改 collation 前把
存量大小写变体归一化为小写、校验只剩八个枚举值。

两条明确边界：
- 不做写入侧归一化：升级后新写大写会被既有 CHECK 在数据库层拒绝，不会落库。
- 不修改其他列、CHECK 定义、枚举值或索引；down 只恢复原字符集/排序规则，
  已归一化的小写数据仍满足 CHECK，但不恢复历史大小写（不可逆点）。

存量统计由迁移外的验证脚本采集（扫描/命中/收敛/剩余），迁移本身在发现枚举外
值时抛错中止，且校验先于任何 MySQL 隐式提交的 DDL。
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
_STATUS_IN = ", ".join(f"'{value}'" for value in _STATUSES)


def _scalar(conn: sa.Connection, statement: str) -> int:
    return int(conn.execute(sa.text(statement)).scalar_one())


def upgrade() -> None:
    conn = op.get_bind()
    # 旧 collation 大小写不敏感，用 BINARY 比较才能数出真实的大小写变体。
    mixed_case = _scalar(
        conn,
        "SELECT COUNT(*) FROM campaigns "
        "WHERE CAST(status AS BINARY) <> CAST(LOWER(status) AS BINARY)",
    )
    conn.execute(
        sa.text(
            "UPDATE campaigns SET status = LOWER(status) "
            "WHERE CAST(status AS BINARY) <> CAST(LOWER(status) AS BINARY)"
        )
    )
    invalid = sorted(
        conn.execute(
            sa.text(
                "SELECT DISTINCT status FROM campaigns "
                f"WHERE status NOT IN ({_STATUS_IN})"
            )
        ).scalars()
    )
    if invalid:
        raise RuntimeError(
            "campaigns.status 存在枚举外值，无法安全改 ascii_bin: "
            f"{invalid}（待归一化的存量变体 {mixed_case} 行）"
        )
    op.alter_column(
        "campaigns",
        "status",
        existing_type=sa.String(length=12),
        type_=mysql.VARCHAR(length=12, collation="ascii_bin"),
        existing_nullable=False,
        existing_server_default="draft",
    )


def downgrade() -> None:
    op.alter_column(
        "campaigns",
        "status",
        existing_type=mysql.VARCHAR(length=12, collation="ascii_bin"),
        type_=mysql.VARCHAR(length=12),
        existing_nullable=False,
        existing_server_default="draft",
    )
