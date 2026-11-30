"""f0701b_visitor_public

Revision ID: b8e1f2a3c4d5
Revises: f0703d2e5f6a
Create Date: 2026-12-01

F07.01-B 公开访客最小闭环：新增 visitor_sessions/visitor_tabs/
visitor_read_cursors；先为 A 阶段遗留的 visitor_conversations 补 session 行，
再收紧 (tenant_id, visitor_session_id) 复合外键；只加消息跨会话幂等索引。
手写迁移，不改 A 阶段其它列。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.dialects.mysql import VARCHAR

revision: str = "b8e1f2a3c4d5"
down_revision: str | None = "f0703d2e5f6a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "visitor_sessions",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("publication_id", sa.BINARY(length=16), nullable=True),
        sa.Column("privacy_version", VARCHAR(40), nullable=False),
        sa.Column("expires_at", MySQLDateTime(fsp=6), nullable=False),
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
            name="fk_visitor_sessions_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_visitor_sessions"),
    )
    op.create_table(
        "visitor_tabs",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("visitor_session_id", sa.BINARY(length=16), nullable=False),
        sa.Column("tab_id", sa.BINARY(length=16), nullable=False),
        sa.Column(
            "token_hash",
            VARCHAR(255, collation="ascii_bin"),
            nullable=False,
        ),
        sa.Column("expires_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("revoked_at", MySQLDateTime(fsp=6), nullable=True),
        sa.Column("id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column(
            "version",
            MySQLInteger(unsigned=True),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "visitor_session_id",
            "tab_id",
            name="uq_visitor_tabs_session_tab",
        ),
        sa.UniqueConstraint("token_hash", name="uq_visitor_tabs_token_hash"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "visitor_session_id"],
            ["visitor_sessions.tenant_id", "visitor_sessions.id"],
            name="fk_visitor_tabs_session",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_visitor_tabs_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_visitor_tabs"),
    )
    op.create_table(
        "visitor_read_cursors",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("conversation_id", sa.BINARY(length=16), nullable=False),
        sa.Column("visitor_session_id", sa.BINARY(length=16), nullable=False),
        sa.Column(
            "read_seq",
            sa.BigInteger(),
            nullable=False,
            server_default=sa.text("0"),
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
        sa.CheckConstraint("read_seq >= 0", name="chk_visitor_read_cursors_seq"),
        sa.UniqueConstraint(
            "tenant_id",
            "conversation_id",
            "visitor_session_id",
            name="uq_visitor_read_cursors_scope",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["visitor_conversations.tenant_id", "visitor_conversations.id"],
            name="fk_visitor_read_cursors_conversation",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "visitor_session_id"],
            ["visitor_sessions.tenant_id", "visitor_sessions.id"],
            name="fk_visitor_read_cursors_session",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_visitor_read_cursors_tenant",
        ),
        sa.PrimaryKeyConstraint(
            "tenant_id", "id", name="pk_visitor_read_cursors"
        ),
    )
    # A 阶段只有内部会话、没有 session 行：先补行再收紧复合外键。
    op.execute(
        "INSERT INTO visitor_sessions "
        "(tenant_id,id,publication_id,privacy_version,expires_at,"
        "created_at,updated_at,version) "
        "SELECT DISTINCT vc.tenant_id, vc.visitor_session_id, NULL, "
        "'legacy-f0701a', '9999-12-31 00:00:00', UTC_TIMESTAMP(6), "
        "UTC_TIMESTAMP(6), 1 "
        "FROM visitor_conversations vc "
        "WHERE NOT EXISTS (SELECT 1 FROM visitor_sessions vs "
        "WHERE vs.tenant_id = vc.tenant_id AND vs.id = vc.visitor_session_id)"
    )
    op.create_foreign_key(
        "fk_visitor_conversations_session",
        "visitor_conversations",
        "visitor_sessions",
        ["tenant_id", "visitor_session_id"],
        ["tenant_id", "id"],
    )
    op.create_index(
        "ix_visitor_messages_tenant_sender_client",
        "visitor_messages",
        ["tenant_id", "sender_type", "sender_id", "client_message_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_visitor_messages_tenant_sender_client",
        table_name="visitor_messages",
    )
    op.drop_constraint(
        "fk_visitor_conversations_session",
        "visitor_conversations",
        type_="foreignkey",
    )
    op.drop_table("visitor_read_cursors")
    op.drop_table("visitor_tabs")
    op.drop_table("visitor_sessions")
