"""f11.01 local content presets

Revision ID: f1101c7d4e2a
Revises: f1101a2c4d6e
Create Date: 2026-11-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.dialects.mysql import VARCHAR

revision: str = "f1101c7d4e2a"
down_revision: str | Sequence[str] | None = "f1101a2c4d6e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "content_presets",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("name", VARCHAR(80), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("locale", VARCHAR(16), nullable=False),
        sa.Column("variable_keys", sa.JSON(), nullable=False),
        sa.Column("media_file_id", sa.BINARY(length=16), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("archived_at", MySQLDateTime(fsp=6), nullable=True),
        sa.Column("created_by", sa.BINARY(length=16), nullable=False),
        sa.Column("id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column(
            "version",
            MySQLInteger(unsigned=True),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_content_presets_created_by",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_content_presets_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_content_presets"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_content_presets_name"),
        sa.CheckConstraint("version >= 1", name="chk_content_presets_version"),
        sa.CheckConstraint(
            "char_length(body) between 1 and 4096",
            name="chk_content_presets_body",
        ),
    )
    op.create_index(
        "ix_content_presets_tenant_enabled_created",
        "content_presets",
        ["tenant_id", "enabled", "created_at", "id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_campaigns_content_preset",
        "campaigns",
        "content_presets",
        ["tenant_id", "content_preset_id"],
        ["tenant_id", "id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_campaigns_content_preset",
        "campaigns",
        type_="foreignkey",
    )
    op.drop_index("ix_content_presets_tenant_enabled_created", table_name="content_presets")
    op.drop_table("content_presets")
