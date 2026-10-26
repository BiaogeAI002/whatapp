"""t04_conversations

Revision ID: b2d4e6f8a1c3
Revises: a1f3c9d7e2b4
Create Date: 2026-10-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

import app.core.db_types

revision: str = "b2d4e6f8a1c3"
down_revision: str | None = "a1f3c9d7e2b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """T04-A：联系人身份、私聊会话、分配、读取水位和消息表。"""

    op.create_table(
        "contacts",
        sa.Column("phone_e164", sa.String(length=16), nullable=True),
        sa.Column("display_name", sa.String(length=80), nullable=True),
        sa.Column("source", sa.String(length=80), nullable=False),
        sa.Column("suppressed", sa.Boolean(), nullable=False),
        sa.Column("erased_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_contacts_tenant"),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("tenant_id", "phone_e164", name="uq_contacts_tenant_phone"),
    )

    op.create_table(
        "contact_identities",
        sa.Column("contact_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("identity_type", sa.String(length=12), nullable=False),
        sa.Column("external_id", sa.String(length=255), nullable=False),
        sa.Column("first_seen_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("last_seen_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "identity_type in ('lid','msisdn')",
            name="chk_contact_identities_type",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            name="fk_contact_identities_contact",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_contact_identities_tenant"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "identity_type",
            "external_id",
            name="uq_contact_identities_tenant_type_external",
        ),
    )

    op.create_table(
        "conversations",
        sa.Column(
            "connection_id", app.core.db_types.UUIDBinary(length=16), nullable=False
        ),
        sa.Column("contact_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("external_chat_id", sa.String(length=255), nullable=True),
        sa.Column("last_message_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("last_inbound_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("last_message_seq", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("starred", sa.Boolean(), nullable=False),
        sa.Column("tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "last_message_seq >= 0", name="chk_conversations_seq_nonnegative"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_conversations_connection",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            name="fk_conversations_contact",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_conversations_tenant"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "connection_id",
            "contact_id",
            name="uq_conversations_tenant_connection_contact",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "connection_id",
            "external_chat_id",
            name="uq_conversations_tenant_connection_chat",
        ),
    )

    op.create_table(
        "conversation_assignments",
        sa.Column(
            "conversation_id", app.core.db_types.UUIDBinary(length=16), nullable=False
        ),
        sa.Column("membership_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("assigned_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            name="fk_conversation_assignments_conversation",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_conversation_assignments_member",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_conversation_assignments_tenant"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "conversation_id",
            name="uq_conversation_assignments_tenant_conversation",
        ),
    )

    op.create_table(
        "conversation_reads",
        sa.Column(
            "conversation_id", app.core.db_types.UUIDBinary(length=16), nullable=False
        ),
        sa.Column("membership_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("last_read_seq", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column("tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "last_read_seq >= 0", name="chk_conversation_reads_nonnegative"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            name="fk_conversation_reads_conversation",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_conversation_reads_member",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_conversation_reads_tenant"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "conversation_id",
            "membership_id",
            name="uq_conversation_reads_tenant_conversation_member",
        ),
    )

    op.create_table(
        "messages",
        sa.Column(
            "conversation_id", app.core.db_types.UUIDBinary(length=16), nullable=False
        ),
        sa.Column("connection_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("seq", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column("direction", sa.String(length=12), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("body", mysql.TEXT(length=4096), nullable=True),
        sa.Column("caption", mysql.TEXT(length=1024), nullable=True),
        sa.Column("file_id", app.core.db_types.UUIDBinary(length=16), nullable=True),
        sa.Column("external_message_id", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=True),
        sa.Column("occurred_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "direction in ('inbound','outbound')", name="chk_messages_direction"
        ),
        sa.CheckConstraint("kind in ('text','media','template')", name="chk_messages_kind"),
        sa.CheckConstraint("seq >= 1", name="chk_messages_seq_positive"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            name="fk_messages_conversation",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_messages_connection",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_messages_tenant"),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "conversation_id",
            "seq",
            name="uq_messages_tenant_conversation_seq",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "connection_id",
            "external_message_id",
            name="uq_messages_tenant_connection_external_id",
        ),
    )
    op.create_index(
        "ix_messages_tenant_conversation_seq",
        "messages",
        ["tenant_id", "conversation_id", "seq"],
        unique=False,
    )

    permission_rows = (
        ("00000000-0000-4000-8000-000000000133", "messages.read", "M 读取会话消息"),
        (
            "00000000-0000-4000-8000-000000000134",
            "conversations.create",
            "M 创建本地会话",
        ),
        (
            "00000000-0000-4000-8000-000000000135",
            "conversations.update",
            "M 更新会话状态",
        ),
        (
            "00000000-0000-4000-8000-000000000136",
            "conversations.assign",
            "M 分配会话负责人",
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
        "VALUES (UNHEX(REPLACE('00000000-0000-4000-8000-000000000137','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'menu.conversations',NULL,'conversations',"
        "'messages.read',60)"
    )


def downgrade() -> None:
    """回滚 T04 会话域，保留 T01-T03 身份与连接数据。"""

    op.execute("DELETE FROM menus WHERE code = 'menu.conversations'")
    # 会话域被移除后，旧角色不能继续获得对应动作权限。
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code IN "
        "('messages.read','conversations.create','conversations.update','conversations.assign')"
    )
    op.execute(
        "DELETE FROM permissions WHERE code IN "
        "('messages.read','conversations.create','conversations.update','conversations.assign')"
    )
    for table_name in (
        "messages",
        "conversation_reads",
        "conversation_assignments",
        "conversations",
        "contact_identities",
        "contacts",
    ):
        op.execute(f"DROP TABLE IF EXISTS `{table_name}`")
