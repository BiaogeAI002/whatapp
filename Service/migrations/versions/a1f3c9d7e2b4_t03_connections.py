"""t03_connections

Revision ID: a1f3c9d7e2b4
Revises: 20261012audit
Create Date: 2026-10-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

import app.core.db_types

revision: str = "a1f3c9d7e2b4"
down_revision: str | None = "20261012audit"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """DEC04/T03：provider 配置、连接、唯一接入意图、分配、事件和耐久 Inbox。"""

    op.create_table(
        "provider_configs",
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("secret_ref", sa.String(length=255), nullable=True),
        sa.Column("capabilities", sa.JSON(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column(
            "tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False
        ),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "provider in ('evolution')", name="chk_provider_configs_provider"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_provider_configs_tenant"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id", "name", name="uq_provider_configs_tenant_name"
        ),
    )
    op.create_index(
        "ix_provider_configs_tenant_enabled",
        "provider_configs",
        ["tenant_id", "enabled"],
        unique=False,
    )

    op.create_table(
        "business_connections",
        sa.Column(
            "provider_config_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("external_business_id", sa.String(length=255), nullable=True),
        sa.Column("external_number_id", sa.String(length=255), nullable=True),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("phone_e164", sa.String(length=16), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("authorized_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("last_checked_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("last_error_code", sa.String(length=80), nullable=True),
        sa.Column(
            "active_external_number_id",
            sa.String(length=255),
            sa.Computed(
                "CASE WHEN status IN ('verifying','active','degraded') "
                "THEN external_number_id ELSE NULL END",
                persisted=True,
            ),
        ),
        sa.Column(
            "tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False
        ),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "provider in ('evolution')", name="chk_business_connections_provider"
        ),
        sa.CheckConstraint(
            "status in ('pending_authorization','verifying','active','degraded',"
            "'disabled','revoked','error','archived')",
            name="chk_business_connections_status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "provider_config_id"],
            ["provider_configs.tenant_id", "provider_configs.id"],
            name="fk_business_connections_provider_config",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_business_connections_tenant"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
    )
    op.create_index(
        "ix_business_connections_tenant_status",
        "business_connections",
        ["tenant_id", "status"],
        unique=False,
    )
    op.create_index(
        "uq_business_connections_active_provider_number",
        "business_connections",
        ["provider", "active_external_number_id"],
        unique=True,
    )

    op.create_table(
        "onboarding_intents",
        sa.Column(
            "connection_id", app.core.db_types.UUIDBinary(length=16), nullable=False
        ),
        sa.Column(
            "provider_config_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=False,
        ),
        sa.Column(
            "initiator_id", app.core.db_types.UUIDBinary(length=16), nullable=False
        ),
        sa.Column("qr_generation", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("last_qr_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("consumed_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column(
            "tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False
        ),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_onboarding_intents_connection",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "initiator_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_onboarding_intents_initiator",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "provider_config_id"],
            ["provider_configs.tenant_id", "provider_configs.id"],
            name="fk_onboarding_intents_provider_config",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_onboarding_intents_tenant"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "connection_id",
            name="uq_onboarding_intents_tenant_connection",
        ),
    )

    op.create_table(
        "connection_assignments",
        sa.Column(
            "connection_id", app.core.db_types.UUIDBinary(length=16), nullable=False
        ),
        sa.Column(
            "organization_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=False,
        ),
        sa.Column("permissions", sa.JSON(), nullable=False),
        sa.Column(
            "tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False
        ),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_connection_assignments_connection",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "organization_id"],
            ["organizations.tenant_id", "organizations.id"],
            name="fk_connection_assignments_organization",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_connection_assignments_tenant"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "connection_id",
            "organization_id",
            name="uq_connection_assignments_tenant_connection_org",
        ),
    )

    op.create_table(
        "connection_events",
        sa.Column(
            "connection_id", app.core.db_types.UUIDBinary(length=16), nullable=False
        ),
        sa.Column("occurred_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("from_state", sa.String(length=40), nullable=True),
        sa.Column("to_state", sa.String(length=40), nullable=False),
        sa.Column("reason_code", sa.String(length=80), nullable=False),
        sa.Column(
            "tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False
        ),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "to_state in ('pending_authorization','verifying','active','degraded',"
            "'disabled','revoked','error','archived')",
            name="chk_connection_events_to_state",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_connection_events_connection",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_connection_events_tenant"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
    )
    op.create_index(
        "ix_connection_events_tenant_connection_time",
        "connection_events",
        ["tenant_id", "connection_id", "occurred_at"],
        unique=False,
    )

    op.create_table(
        "connection_event_inbox",
        sa.Column(
            "connection_id", app.core.db_types.UUIDBinary(length=16), nullable=False
        ),
        sa.Column("provider_event", sa.String(length=80), nullable=False),
        sa.Column("provider_event_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column(
            "dedupe_key", mysql.VARCHAR(64, collation="ascii_bin"), nullable=False
        ),
        sa.Column(
            "payload_hash", mysql.VARCHAR(64, collation="ascii_bin"), nullable=False
        ),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempt", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("last_error_code", sa.String(length=80), nullable=True),
        sa.Column("processed_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column(
            "tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False
        ),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "status in ('pending','processing','processed','failed')",
            name="chk_connection_event_inbox_status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_connection_event_inbox_connection",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_connection_event_inbox_tenant"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id", "dedupe_key", name="uq_connection_event_inbox_tenant_dedupe"
        ),
    )
    op.create_index(
        "ix_connection_event_inbox_status_attempt",
        "connection_event_inbox",
        ["status", "attempt"],
        unique=False,
    )

    permission_rows = (
        ("00000000-0000-4000-8000-000000000123", "connections.read", "M 读企业连接"),
        (
            "00000000-0000-4000-8000-000000000124",
            "connections.create",
            "M 创建企业连接",
        ),
        (
            "00000000-0000-4000-8000-000000000125",
            "connections.update",
            "M 更新企业连接",
        ),
        (
            "00000000-0000-4000-8000-000000000126",
            "connections.revoke",
            "M 撤销或归档企业连接",
        ),
    )
    for permission_id, code, description in permission_rows:
        op.execute(
            "INSERT INTO permissions "
            "(id,created_at,updated_at,version,code,description) VALUES "
            f"(UNHEX(REPLACE('{permission_id}','-','')),UTC_TIMESTAMP(6),"
            f"UTC_TIMESTAMP(6),1,'{code}','{description}')"
        )

    menu_rows = (
        (
            "00000000-0000-4000-8000-000000000131",
            "menu.connections",
            "connections",
            "connections.read",
            40,
        ),
        (
            "00000000-0000-4000-8000-000000000132",
            "menu.provider-configs",
            "provider-configs",
            "connections.read",
            50,
        ),
    )
    for menu_id, code, route_name, permission_code, sort in menu_rows:
        op.execute(
            "INSERT INTO menus "
            "(id,created_at,updated_at,version,code,parent_code,route_name,"
            "permission_code,sort) VALUES "
            f"(UNHEX(REPLACE('{menu_id}','-','')),UTC_TIMESTAMP(6),"
            f"UTC_TIMESTAMP(6),1,'{code}',NULL,'{route_name}',"
            f"'{permission_code}',{sort})"
        )


def downgrade() -> None:
    """回滚 T03 新 seed 和连接域表，保留既有 T01/T02 数据。"""

    op.execute(
        "DELETE FROM menus WHERE code IN "
        "('menu.connections','menu.provider-configs')"
    )
    # 撤销连接能力时同步清掉角色上的动作授权，否则旧角色仍会把已经
    # 从权限目录移除的 connections.* 返回给登录会话。
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code IN "
        "('connections.read','connections.create','connections.update','connections.revoke')"
    )
    op.execute(
        "DELETE FROM permissions WHERE code IN "
        "('connections.read','connections.create','connections.update','connections.revoke')"
    )
    # MySQL DDL 非事务：使用逐表 IF EXISTS，允许从中断的 downgrade 安全重跑。
    for table_name in (
        "connection_event_inbox",
        "connection_events",
        "connection_assignments",
        "onboarding_intents",
        "business_connections",
        "provider_configs",
    ):
        op.execute(f"DROP TABLE IF EXISTS `{table_name}`")
