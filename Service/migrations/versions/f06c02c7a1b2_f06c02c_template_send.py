"""f06c02c template send snapshot columns

Revision ID: f06c02c7a1b2
Revises: 23da8a5dc250
Create Date: 2026-11-25

F06.02C 单条模板发送（P0 冻结稿 §4）：messages 增加模板快照列。
模板 ID/版本/locale 可安全外露；变量与发送快照只存 AEAD 密文（variables_json），
variables_hash 仅覆盖变量 map，供重放与对账复算。非模板行保持 SQL NULL，
迁移不级联修改既有消息；kind CHECK 已允许 'template'，此处不改。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

import app.core.db_types

revision: str = "f06c02c7a1b2"
down_revision: str | None = "23da8a5dc250"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column(
            "message_template_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=True,
        ),
    )
    op.add_column(
        "messages",
        sa.Column("template_version", mysql.INTEGER(unsigned=True), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("locale", mysql.VARCHAR(length=16), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("variables_json", sa.JSON(), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column(
            "variables_hash",
            mysql.VARCHAR(length=64, collation="ascii_bin"),
            nullable=True,
        ),
    )
    op.create_foreign_key(
        "fk_messages_template",
        "messages",
        "message_templates",
        ["tenant_id", "message_template_id"],
        ["tenant_id", "id"],
    )


def downgrade() -> None:
    op.drop_constraint("fk_messages_template", "messages", type_="foreignkey")
    op.drop_column("messages", "variables_hash")
    op.drop_column("messages", "variables_json")
    op.drop_column("messages", "locale")
    op.drop_column("messages", "template_version")
    op.drop_column("messages", "message_template_id")
