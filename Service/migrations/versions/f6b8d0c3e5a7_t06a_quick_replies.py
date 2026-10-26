"""t06a_quick_replies

Revision ID: f6b8d0c3e5a7
Revises: e5a7c9b2d4f6
Create Date: 2026-10-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.dialects.mysql import VARCHAR

revision: str = "f6b8d0c3e5a7"
down_revision: str | None = "e5a7c9b2d4f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """F07.02 话术表、读/写权限和话术库菜单。"""

    op.create_table(
        "quick_replies",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("organization_id", sa.BINARY(length=16), nullable=True),
        sa.Column("title", VARCHAR(80), nullable=False),
        sa.Column("category", VARCHAR(40), nullable=True),
        sa.Column("body", VARCHAR(4096), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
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
            ["tenant_id", "organization_id"],
            ["organizations.tenant_id", "organizations.id"],
            name="fk_quick_replies_organization",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_quick_replies_created_by",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_quick_replies_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_quick_replies"),
    )
    op.create_index(
        "ix_quick_replies_tenant_org_enabled_created",
        "quick_replies",
        ["tenant_id", "organization_id", "enabled", "created_at", "id"],
        unique=False,
    )
    permission_rows = (
        (
            "00000000-0000-4000-8000-000000000141",
            "quick_replies.read",
            "M 读取话术",
        ),
        (
            "00000000-0000-4000-8000-000000000142",
            "quick_replies.write",
            "M 管理话术",
        ),
    )
    for permission_id, code, description in permission_rows:
        op.execute(
            "INSERT INTO permissions "
            "(id,created_at,updated_at,version,code,description) VALUES "
            f"(UNHEX(REPLACE('{permission_id}','-','')),UTC_TIMESTAMP(6),"
            f"UTC_TIMESTAMP(6),1,'{code}','{description}')"
        )
    op.execute(
        "INSERT INTO menus "
        "(id,created_at,updated_at,version,code,parent_code,route_name,permission_code,sort) "
        "VALUES (UNHEX(REPLACE('00000000-0000-4000-8000-000000000143','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'menu.quick-replies',NULL,'quick-replies',"
        "'quick_replies.read',62)"
    )


def downgrade() -> None:
    """回滚话术菜单、权限与表。"""

    op.execute("DELETE FROM menus WHERE code = 'menu.quick-replies'")
    # 话术表移除后同步撤销角色读写权，避免会话保留无效动作。
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code IN "
        "('quick_replies.read','quick_replies.write')"
    )
    op.execute(
        "DELETE FROM permissions WHERE code IN "
        "('quick_replies.read','quick_replies.write')"
    )
    # 该索引同时承担组织复合外键索引职责，DROP TABLE 时由 MySQL 一并释放。
    op.drop_table("quick_replies")
