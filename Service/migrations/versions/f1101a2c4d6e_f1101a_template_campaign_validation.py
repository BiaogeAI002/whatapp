"""f11.01a template campaign validation

Revision ID: f1101a2c4d6e
Revises: c9e2f4a7b615
Create Date: 2026-11-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.dialects.mysql import VARCHAR

revision: str = "f1101a2c4d6e"
down_revision: str | Sequence[str] | None = "c9e2f4a7b615"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _permission_rows() -> tuple[tuple[str, str, str], ...]:
    return (
        (
            "00000000-0000-4000-8000-0000000001a0",
            "message_templates.read",
            "M 读取消息模板",
        ),
        (
            "00000000-0000-4000-8000-0000000001a1",
            "message_templates.sync",
            "M 同步消息模板",
        ),
        (
            "00000000-0000-4000-8000-0000000001a2",
            "campaigns.read",
            "M 读取营销活动",
        ),
        (
            "00000000-0000-4000-8000-0000000001a3",
            "campaigns.edit",
            "M 编辑与验证营销活动",
        ),
    )


def upgrade() -> None:
    """F11.01-A 模板、活动、验证和收件人事实表及菜单权限。"""

    op.create_table(
        "message_templates",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("connection_id", sa.BINARY(length=16), nullable=False),
        sa.Column("external_id", VARCHAR(255), nullable=True),
        sa.Column("name", VARCHAR(80), nullable=False),
        sa.Column("locale", VARCHAR(16), nullable=False),
        sa.Column(
            "template_version",
            MySQLInteger(unsigned=True),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column("approval", sa.String(length=16), nullable=False),
        sa.Column("body_schema", sa.JSON(), nullable=False),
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
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_message_templates_connection",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_message_templates_tenant"),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_message_templates"),
        sa.UniqueConstraint(
            "tenant_id",
            "connection_id",
            "external_id",
            name="uq_message_templates_external",
        ),
        sa.CheckConstraint(
            "approval in ('unverified','pending','approved','rejected','disabled')",
            name="chk_message_templates_approval",
        ),
        sa.CheckConstraint("template_version >= 1", name="chk_message_templates_version"),
    )
    op.create_index(
        "ix_message_templates_tenant_connection_approval",
        "message_templates",
        ["tenant_id", "connection_id", "approval", "created_at", "id"],
        unique=False,
    )

    op.create_table(
        "campaigns",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("connection_id", sa.BINARY(length=16), nullable=False),
        sa.Column("message_template_id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_by", sa.BINARY(length=16), nullable=False),
        sa.Column("authorized_by", sa.BINARY(length=16), nullable=True),
        sa.Column("name", VARCHAR(80), nullable=False),
        sa.Column("locale", VARCHAR(16), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("audience", sa.JSON(), nullable=False),
        sa.Column("variable_bindings", sa.JSON(), nullable=False),
        sa.Column("source_import_id", sa.BINARY(length=16), nullable=True),
        sa.Column("content_preset_id", sa.BINARY(length=16), nullable=True),
        sa.Column(
            "content_preset_version",
            MySQLInteger(unsigned=True),
            nullable=True,
        ),
        sa.Column(
            "config_hash",
            VARCHAR(64, collation="ascii_bin"),
            nullable=False,
        ),
        sa.Column("validation_hash", VARCHAR(64, collation="ascii_bin"), nullable=True),
        sa.Column("validation_expires_at", MySQLDateTime(fsp=6), nullable=True),
        sa.Column("scheduled_at", MySQLDateTime(fsp=6), nullable=True),
        sa.Column("status", sa.String(length=12), nullable=False, server_default="draft"),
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
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_campaigns_connection",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "message_template_id"],
            ["message_templates.tenant_id", "message_templates.id"],
            name="fk_campaigns_template",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_campaigns_created_by",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "authorized_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_campaigns_authorized_by",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "source_import_id"],
            ["contact_imports.tenant_id", "contact_imports.id"],
            name="fk_campaigns_source_import",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_campaigns_tenant"),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_campaigns"),
        sa.CheckConstraint(
            "status in ('draft','validating','scheduled','running','paused',"
            "'completed','cancelled','failed')",
            name="chk_campaigns_status",
        ),
    )
    op.create_index(
        "ix_campaigns_tenant_status_created",
        "campaigns",
        ["tenant_id", "status", "created_at", "id"],
        unique=False,
    )

    op.create_table(
        "campaign_validations",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("campaign_id", sa.BINARY(length=16), nullable=False),
        sa.Column("job_id", sa.BINARY(length=16), nullable=False),
        sa.Column(
            "campaign_version",
            MySQLInteger(unsigned=True),
            nullable=False,
        ),
        sa.Column(
            "config_hash",
            VARCHAR(64, collation="ascii_bin"),
            nullable=False,
        ),
        sa.Column(
            "validation_token_hash",
            VARCHAR(255, collation="ascii_bin"),
            nullable=True,
        ),
        sa.Column("expires_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column(
            "eligible_count",
            MySQLInteger(unsigned=True),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "suppressed_count",
            MySQLInteger(unsigned=True),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("errors", sa.JSON(), nullable=False),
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
            ["tenant_id", "campaign_id"],
            ["campaigns.tenant_id", "campaigns.id"],
            name="fk_campaign_validations_campaign",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_campaign_validations_job",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_campaign_validations_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_campaign_validations"),
    )
    op.create_index(
        "ix_campaign_validations_tenant_campaign_created",
        "campaign_validations",
        ["tenant_id", "campaign_id", "created_at", "id"],
        unique=False,
    )

    op.create_table(
        "campaign_recipients",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("campaign_id", sa.BINARY(length=16), nullable=False),
        sa.Column("contact_id", sa.BINARY(length=16), nullable=False),
        sa.Column(
            "step",
            MySQLInteger(unsigned=True),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column("message_id", sa.BINARY(length=16), nullable=True),
        sa.Column("eligibility", sa.String(length=12), nullable=False),
        sa.Column("reason_code", VARCHAR(80), nullable=True),
        sa.Column("variable_snapshot", sa.JSON(), nullable=False),
        sa.Column("source_row_id", sa.BINARY(length=16), nullable=True),
        sa.Column(
            "rendered_hash",
            VARCHAR(64, collation="ascii_bin"),
            nullable=False,
        ),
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
            ["tenant_id", "campaign_id"],
            ["campaigns.tenant_id", "campaigns.id"],
            name="fk_campaign_recipients_campaign",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            name="fk_campaign_recipients_contact",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_campaign_recipients_message",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "source_row_id"],
            ["contact_import_rows.tenant_id", "contact_import_rows.id"],
            name="fk_campaign_recipients_source_row",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_campaign_recipients_tenant"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_campaign_recipients"),
        sa.UniqueConstraint(
            "tenant_id",
            "campaign_id",
            "contact_id",
            "step",
            name="uq_campaign_recipients_scope",
        ),
        sa.CheckConstraint(
            "eligibility in ('eligible','suppressed','pending')",
            name="chk_campaign_recipients_eligibility",
        ),
    )
    op.create_index(
        "ix_campaign_recipients_tenant_campaign",
        "campaign_recipients",
        ["tenant_id", "campaign_id", "eligibility", "contact_id"],
        unique=False,
    )

    for permission_id, code, description in _permission_rows():
        op.execute(
            "INSERT INTO permissions "
            "(id,created_at,updated_at,version,code,description) VALUES "
            f"(UNHEX(REPLACE('{permission_id}','-','')),UTC_TIMESTAMP(6),"
            f"UTC_TIMESTAMP(6),1,'{code}','{description}')"
        )
    op.execute(
        "INSERT INTO menus "
        "(id,created_at,updated_at,version,code,parent_code,route_name,permission_code,sort) "
        "VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-0000000001a4','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'menu.message-templates',NULL,"
        "'message-templates','message_templates.read',70),"
        "(UNHEX(REPLACE('00000000-0000-4000-8000-0000000001a5','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'menu.campaigns',NULL,"
        "'campaigns','campaigns.read',71)"
    )


def downgrade() -> None:
    """Remove menus, permissions and campaign tables in dependency order."""

    op.execute("DELETE FROM menus WHERE code IN ('menu.message-templates','menu.campaigns')")
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code IN "
        "('message_templates.read','message_templates.sync','campaigns.read','campaigns.edit')"
    )
    op.execute(
        "DELETE FROM permissions WHERE code IN "
        "('message_templates.read','message_templates.sync','campaigns.read','campaigns.edit')"
    )
    op.drop_table("campaign_recipients")
    op.drop_table("campaign_validations")
    op.drop_table("campaigns")
    op.drop_table("message_templates")
