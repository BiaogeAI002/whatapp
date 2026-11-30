"""f0703_translation_natural_key

Revision ID: f0703d2e5f6a
Revises: f0703c1d2e4f
Create Date: 2026-11-30

F07.03 v1 幂等改由自然键唯一约束实现：同一 (tenant, message, channel, locale)
只允许一条 translation_jobs 行。手写迁移，只加/删唯一约束，不发 autogenerate。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f0703d2e5f6a"
down_revision: str | None = "f0703c1d2e4f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_HELPER_INDEX = "ix_translation_jobs_tenant_message"


def upgrade() -> None:
    # MySQL 会让 fk_translation_jobs_message 复用任何以 (tenant_id,message_id) 打头的
    # 索引；没有独立索引时，自然键唯一索引会被外键占用，downgrade 报 1553。
    indexes = {item["name"] for item in sa.inspect(op.get_bind()).get_indexes("translation_jobs")}
    if _HELPER_INDEX not in indexes:
        op.create_index(
            _HELPER_INDEX,
            "translation_jobs",
            ["tenant_id", "message_id"],
            unique=False,
        )
    op.create_unique_constraint(
        "uq_translation_jobs_natural_key",
        "translation_jobs",
        ["tenant_id", "message_id", "source_channel", "target_locale"],
    )


def downgrade() -> None:
    # 只删自然键唯一索引；独立外键索引保留（否则 MySQL 1553 拒绝）。
    indexes = {item["name"] for item in sa.inspect(op.get_bind()).get_indexes("translation_jobs")}
    if _HELPER_INDEX not in indexes:
        op.create_index(
            _HELPER_INDEX,
            "translation_jobs",
            ["tenant_id", "message_id"],
            unique=False,
        )
    op.drop_constraint(
        "uq_translation_jobs_natural_key",
        "translation_jobs",
        type_="unique",
    )
