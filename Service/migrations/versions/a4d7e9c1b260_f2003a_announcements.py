"""f20_03a_announcements

Revision ID: a4d7e9c1b260
Revises: f2002b1a
Create Date: 2026-10-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.dialects.mysql import VARCHAR

revision: str = "a4d7e9c1b260"
down_revision: str | None = "f2002b1a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """F20.03-A announcement aggregate, audience scope, permissions and menu."""

    op.create_table(
        "announcements",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("title", VARCHAR(120), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "published",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("expires_at", MySQLDateTime(fsp=6), nullable=True),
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
            name="fk_announcements_created_by",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_announcements_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_announcements"),
    )
    op.create_index(
        "ix_announcements_tenant_state_created",
        "announcements",
        ["tenant_id", "published", "expires_at", "created_at", "id"],
    )

    op.create_table(
        "announcement_audiences",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("announcement_id", sa.BINARY(length=16), nullable=False),
        sa.Column("organization_id", sa.BINARY(length=16), nullable=False),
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
            ["tenant_id", "announcement_id"],
            ["announcements.tenant_id", "announcements.id"],
            name="fk_announcement_audiences_announcement",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "organization_id"],
            ["organizations.tenant_id", "organizations.id"],
            name="fk_announcement_audiences_organization",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_announcement_audiences_tenant",
        ),
        sa.PrimaryKeyConstraint(
            "tenant_id",
            "id",
            name="pk_announcement_audiences",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "announcement_id",
            "organization_id",
            name="uq_announcement_audiences_scope",
        ),
    )
    op.create_index(
        "ix_announcement_audiences_tenant_announcement",
        "announcement_audiences",
        ["tenant_id", "announcement_id"],
    )

    for permission_id, code, description in (
        (
            "00000000-0000-4000-8000-000000000151",
            "announcements.read",
            "M 读取公告",
        ),
        (
            "00000000-0000-4000-8000-000000000152",
            "announcements.write",
            "M 管理公告",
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
        "VALUES (UNHEX(REPLACE('00000000-0000-4000-8000-000000000153','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'menu.announcements',NULL,"
        "'announcements','announcements.read',63)"
    )


def downgrade() -> None:
    """Remove announcement menu, grants, permissions and tables."""

    op.execute("DELETE FROM menus WHERE code = 'menu.announcements'")
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code IN "
        "('announcements.read','announcements.write')"
    )
    op.execute(
        "DELETE FROM permissions WHERE code IN "
        "('announcements.read','announcements.write')"
    )
    op.drop_table("announcement_audiences")
    op.drop_table("announcements")
