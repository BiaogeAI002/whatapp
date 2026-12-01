"""F11.03-B 活动报告 CSV 导出数据集

Revision ID: b3f7c1e9a2d5
Revises: f1701a2c4d6e
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b3f7c1e9a2d5"
down_revision: str | None = "f1701a2c4d6e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CONSTRAINT = "chk_export_jobs_dataset"
_ALLOWED = (
    "import_errors",
    "contacts",
    "privacy_contact",
    "campaign_report",
)
_PREVIOUS = _ALLOWED[:-1]


def _exact_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"CAST('{value}' AS BINARY)" for value in values)


def _swap(values: tuple[str, ...]) -> None:
    # 与 models.py 的字节精确 CHECK 保持一致；大小写变体不允许落库。
    expression = f"CAST(dataset AS BINARY) IN ({_exact_in(values)})"
    op.execute(
        f"ALTER TABLE export_jobs "
        f"DROP CHECK {_CONSTRAINT}, "
        f"ADD CONSTRAINT {_CONSTRAINT} CHECK ({expression})"
    )


def upgrade() -> None:
    _swap(_ALLOWED)


def downgrade() -> None:
    # 降级会收窄枚举；已存在的导出记录一旦失去约束外取值就无法再表达，必须在
    # 任何 DDL 之前拒绝，避免半降级留下无法查询的导出行。
    count = op.get_bind().execute(
        sa.text(
            "SELECT COUNT(*) FROM export_jobs "
            "WHERE CAST(dataset AS BINARY)=CAST('campaign_report' AS BINARY)"
        )
    ).scalar_one()
    if count:
        raise RuntimeError(
            "存在 campaign_report 导出记录，拒绝收窄 chk_export_jobs_dataset；"
            "请先清理这些记录再降级"
        )
    _swap(_PREVIOUS)
