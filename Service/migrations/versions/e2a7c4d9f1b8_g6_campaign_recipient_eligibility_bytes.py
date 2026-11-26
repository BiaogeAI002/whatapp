"""G6-T1 campaign_recipients.eligibility 字节精确 CHECK

Revision ID: e2a7c4d9f1b8
Revises: c9e5f1a3b7d2
Create Date: 2026-11-26

G6-T1 第三批（campaigns 模块）。资格列直接进活动名单的 Literal 出参，raw 写入
大小写变体会落库后 500（**NO PAD**：尾空格/空白变体在 legacy `IN (...)` 下本来
就不相等、原本就被拒，不属本批缺口）。做法与 messages、message_attachments 两批一致：
预检 HEX 中止 → 单条 ALTER DROP+ADD → 不改列类型/collation、不碰同表其它约束。
down 恢复原 `IN (...)`，即恢复大小写不敏感语义（不可逆点）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e2a7c4d9f1b8"
down_revision: str | None = "c9e5f1a3b7d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "campaign_recipients"
_COLUMN = "eligibility"
_CONSTRAINT = "chk_campaign_recipients_eligibility"
_VALUES = ("eligible", "suppressed", "pending")


def _exact_in() -> str:
    return ", ".join(f"CAST('{value}' AS BINARY)" for value in _VALUES)


def _legacy_in() -> str:
    return ", ".join(f"'{value}'" for value in _VALUES)


def upgrade() -> None:
    conn = op.get_bind()
    invalid = list(
        conn.execute(
            sa.text(
                f"SELECT DISTINCT HEX({_COLUMN}) FROM {_TABLE} "
                f"WHERE CAST({_COLUMN} AS BINARY) NOT IN ({_exact_in()}) ORDER BY 1"
            )
        ).scalars()
    )
    if invalid:
        raise RuntimeError(
            f"{revision}: {_TABLE}.{_COLUMN} 存在非规范字节（HEX），拒绝静默归一化: {invalid}"
        )
    conn.exec_driver_sql(
        f"ALTER TABLE {_TABLE} DROP CHECK {_CONSTRAINT}, "
        f"ADD CONSTRAINT {_CONSTRAINT} "
        f"CHECK (CAST({_COLUMN} AS BINARY) IN ({_exact_in()}))"
    )


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        f"ALTER TABLE {_TABLE} DROP CHECK {_CONSTRAINT}, "
        f"ADD CONSTRAINT {_CONSTRAINT} CHECK ({_COLUMN} IN ({_legacy_in()}))"
    )
