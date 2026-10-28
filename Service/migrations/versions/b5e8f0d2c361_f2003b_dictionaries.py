"""f20_03b_dictionaries

Revision ID: b5e8f0d2c361
Revises: a4d7e9c1b260
Create Date: 2026-10-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.dialects.mysql import VARCHAR

revision: str = "b5e8f0d2c361"
down_revision: str | None = "a4d7e9c1b260"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """F20.03-B dictionary table, permissions and menu."""

    op.create_table(
        "dictionaries",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("category", VARCHAR(40), nullable=False),
        sa.Column("code", VARCHAR(80), nullable=False),
        sa.Column("label", VARCHAR(120), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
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
            ["tenant_id"],
            ["tenants.id"],
            name="fk_dictionaries_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_dictionaries"),
        sa.UniqueConstraint(
            "tenant_id",
            "category",
            "code",
            name="uq_dictionaries_tenant_category_code",
        ),
    )
    op.create_index(
        "ix_dictionaries_tenant_category_enabled_created",
        "dictionaries",
        ["tenant_id", "category", "enabled", "created_at", "id"],
    )

    for permission_id, code, description in (
        (
            "00000000-0000-4000-8000-000000000181",
            "dictionaries.read",
            "M 读取字典值",
        ),
        (
            "00000000-0000-4000-8000-000000000182",
            "dictionaries.write",
            "M 管理字典值",
        ),
    ):
        op.execute(
            "INSERT INTO permissions "
            "(id,created_at,updated_at,version,code,description) VALUES "
            f"(UNHEX(REPLACE('{permission_id}','-','')),UTC_TIMESTAMP(6),"
            f"UTC_TIMESTAMP(6),1,'{code}','{description}')"
        )
    op.execute(
        "INSERT INTO menus "
        "(id,created_at,updated_at,version,code,parent_code,route_name,"
        "permission_code,sort) "
        "VALUES (UNHEX(REPLACE('00000000-0000-4000-8000-000000000183','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'menu.dictionaries',NULL,"
        "'dictionaries','dictionaries.read',64)"
    )


def downgrade() -> None:
    """Remove dictionary menu, grants, permission and table."""

    op.execute("DELETE FROM menus WHERE code = 'menu.dictionaries'")
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code IN "
        "('dictionaries.read','dictionaries.write')"
    )
    op.execute(
        "DELETE FROM permissions WHERE code IN "
        "('dictionaries.read','dictionaries.write')"
    )
    op.drop_table("dictionaries")
