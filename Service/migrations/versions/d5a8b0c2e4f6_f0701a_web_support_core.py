"""f0701a_web_support_core

Revision ID: d5a8b0c2e4f6
Revises: c4f7a9b1d2e3
Create Date: 2026-10-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger

revision: str = "d5a8b0c2e4f6"
down_revision: str | None = "c4f7a9b1d2e3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "visitor_conversations",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("visitor_session_id", sa.BINARY(length=16), nullable=False),
        sa.Column("publication_id", sa.BINARY(length=16), nullable=True),
        sa.Column("previous_conversation_id", sa.BINARY(length=16), nullable=True),
        sa.Column("assignee_id", sa.BINARY(length=16), nullable=True),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("last_message_seq", sa.BigInteger(), nullable=False),
        sa.Column("last_message_at", MySQLDateTime(fsp=6), nullable=True),
        sa.Column("id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("version", MySQLInteger(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "status in ('open','assigned','waiting','resolved','closed')",
            name="chk_visitor_conversations_status",
        ),
        sa.CheckConstraint(
            "last_message_seq >= 0",
            name="chk_visitor_conversations_last_seq",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "previous_conversation_id"],
            ["visitor_conversations.tenant_id", "visitor_conversations.id"],
            name="fk_visitor_conversations_previous",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "assignee_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_visitor_conversations_assignee",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_visitor_conversations_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
    )
    op.create_index(
        "ix_visitor_conversations_tenant_status_created",
        "visitor_conversations",
        ["tenant_id", "status", "created_at"],
    )
    op.create_index(
        "ix_visitor_conversations_tenant_assignee_status",
        "visitor_conversations",
        ["tenant_id", "assignee_id", "status"],
    )
    op.create_index(
        "ix_visitor_conversations_tenant_last_message",
        "visitor_conversations",
        ["tenant_id", "last_message_at", "id"],
    )

    op.create_table(
        "visitor_messages",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("conversation_id", sa.BINARY(length=16), nullable=False),
        sa.Column("sender_type", sa.String(length=12), nullable=False),
        sa.Column("sender_id", sa.BINARY(length=16), nullable=False),
        sa.Column("client_message_id", sa.BINARY(length=16), nullable=False),
        sa.Column("seq", sa.BigInteger(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("occurred_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("version", MySQLInteger(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "sender_type in ('visitor','member')",
            name="chk_visitor_messages_sender_type",
        ),
        sa.CheckConstraint("seq >= 1", name="chk_visitor_messages_seq"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["visitor_conversations.tenant_id", "visitor_conversations.id"],
            name="fk_visitor_messages_conversation",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_visitor_messages_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "conversation_id",
            "sender_type",
            "sender_id",
            "client_message_id",
            name="uq_visitor_messages_client",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "conversation_id",
            "seq",
            name="uq_visitor_messages_seq",
        ),
    )
    op.create_index(
        "ix_visitor_messages_tenant_conversation_occurred",
        "visitor_messages",
        ["tenant_id", "conversation_id", "occurred_at", "id"],
    )

    op.create_table(
        "visitor_conversation_views",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("membership_id", sa.BINARY(length=16), nullable=False),
        sa.Column("conversation_id", sa.BINARY(length=16), nullable=False),
        sa.Column("read_seq", sa.BigInteger(), nullable=False),
        sa.Column("hidden_before_seq", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("version", MySQLInteger(unsigned=True), nullable=False),
        sa.CheckConstraint("read_seq >= 0", name="chk_visitor_views_read_seq"),
        sa.CheckConstraint(
            "hidden_before_seq >= 0",
            name="chk_visitor_views_hidden_seq",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_visitor_views_member",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["visitor_conversations.tenant_id", "visitor_conversations.id"],
            name="fk_visitor_views_conversation",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_visitor_views_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "membership_id",
            "conversation_id",
            name="uq_visitor_views_member_conversation",
        ),
    )

    permission_rows = (
        (
            "00000000-0000-4000-8000-000000000160",
            "visitor_conversations.read",
            "M 读取网站客服会话",
        ),
        (
            "00000000-0000-4000-8000-000000000161",
            "visitor_conversations.write",
            "M 处理网站客服会话",
        ),
        (
            "00000000-0000-4000-8000-000000000162",
            "visitor_conversations.assign",
            "M 转交网站客服会话",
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
        "(id,created_at,updated_at,version,code,parent_code,route_name,"
        "permission_code,sort) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000163','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'menu.customer-service',NULL,"
        "'customer-service','visitor_conversations.read',65)"
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code IN "
        "('visitor_conversations.read','visitor_conversations.write',"
        "'visitor_conversations.assign')"
    )
    op.execute("DELETE FROM menus WHERE code='menu.customer-service'")
    op.execute(
        "DELETE FROM permissions WHERE code IN "
        "('visitor_conversations.read','visitor_conversations.write',"
        "'visitor_conversations.assign')"
    )
    op.drop_table("visitor_conversation_views")
    op.drop_table("visitor_messages")
    op.drop_table("visitor_conversations")
