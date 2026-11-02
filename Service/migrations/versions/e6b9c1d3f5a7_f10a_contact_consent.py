"""f10a_contact_consent

Revision ID: e6b9c1d3f5a7
Revises: d5a8b0c2e4f6
Create Date: 2026-10-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger

revision: str = "e6b9c1d3f5a7"
down_revision: str | None = "d5a8b0c2e4f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "contacts",
        sa.Column("tags", sa.JSON(), nullable=True),
    )
    op.execute("UPDATE contacts SET tags=JSON_ARRAY()")
    op.alter_column(
        "contacts",
        "tags",
        existing_type=sa.JSON(),
        nullable=False,
        server_default=sa.text("(JSON_ARRAY())"),
    )

    op.create_table(
        "consent_events",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("contact_id", sa.BINARY(length=16), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("purpose", sa.String(length=16), nullable=False),
        sa.Column("action", sa.String(length=12), nullable=False),
        sa.Column("source", sa.String(length=100), nullable=False),
        sa.Column("evidence_ref", sa.String(length=255), nullable=False),
        sa.Column("policy_version", sa.String(length=40), nullable=False),
        sa.Column("occurred_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("version", MySQLInteger(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "purpose in ('service','marketing')",
            name="chk_consent_events_purpose",
        ),
        sa.CheckConstraint(
            "action in ('grant','withdraw')",
            name="chk_consent_events_action",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            name="fk_consent_events_contact",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_consent_events_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
    )
    op.create_index(
        "ix_consent_events_contact_purpose_time",
        "consent_events",
        ["tenant_id", "contact_id", "purpose", "occurred_at", "id"],
    )

    permissions = (
        (
            "00000000-0000-4000-8000-000000000170",
            "contacts.read",
            "M 读取联系人",
        ),
        (
            "00000000-0000-4000-8000-000000000171",
            "contacts.write",
            "M 创建和编辑联系人",
        ),
        (
            "00000000-0000-4000-8000-000000000172",
            "contacts.pii.read",
            "M 读取联系人完整号码",
        ),
        (
            "00000000-0000-4000-8000-000000000173",
            "contacts.consent",
            "M 登记同意与退订",
        ),
    )
    for permission_id, code, description in permissions:
        op.execute(
            "INSERT INTO permissions "
            "(id,created_at,updated_at,version,code,description) VALUES "
            f"(UNHEX(REPLACE('{permission_id}','-','')),UTC_TIMESTAMP(6),"
            f"UTC_TIMESTAMP(6),1,'{code}','{description}')"
        )
    menus = (
        (
            "00000000-0000-4000-8000-000000000174",
            "menu.contacts",
            "contacts",
            "contacts.read",
            66,
        ),
        (
            "00000000-0000-4000-8000-000000000175",
            "menu.consents",
            "consents",
            "contacts.consent",
            67,
        ),
    )
    for menu_id, code, route, permission, sort in menus:
        op.execute(
            "INSERT INTO menus "
            "(id,created_at,updated_at,version,code,parent_code,route_name,"
            "permission_code,sort) VALUES "
            f"(UNHEX(REPLACE('{menu_id}','-','')),UTC_TIMESTAMP(6),"
            f"UTC_TIMESTAMP(6),1,'{code}',NULL,'{route}','{permission}',{sort})"
        )


def downgrade() -> None:
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code IN "
        "('contacts.read','contacts.write','contacts.pii.read','contacts.consent')"
    )
    op.execute("DELETE FROM menus WHERE code IN ('menu.contacts','menu.consents')")
    op.execute(
        "DELETE FROM permissions WHERE code IN "
        "('contacts.read','contacts.write','contacts.pii.read','contacts.consent')"
    )
    op.drop_table("consent_events")
    op.drop_column("contacts", "tags")
