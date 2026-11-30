"""Web-support conversation, message, and per-member view models."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import VARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.identity.models import IDMixin, TenantIDMixin


class VisitorConversation(Base, TenantIDMixin, IDMixin):
    """A tenant-owned web-support thread; public identity binding arrives in F07.01-B."""

    __tablename__ = "visitor_conversations"
    visitor_session_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    publication_id: Mapped[str | None] = mapped_column(UUIDBinary())
    previous_conversation_id: Mapped[str | None] = mapped_column(UUIDBinary())
    assignee_id: Mapped[str | None] = mapped_column(UUIDBinary())
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="open")
    last_message_seq: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    last_message_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        # G6 下一批：字节精确；访客端/坐席状态机写入，响应 DTO 是 Literal。
        CheckConstraint(
            "CAST(status AS BINARY) IN (CAST('open' AS BINARY), "
            "CAST('assigned' AS BINARY), CAST('waiting' AS BINARY), "
            "CAST('resolved' AS BINARY), CAST('closed' AS BINARY))",
            name="chk_visitor_conversations_status",
        ),
        CheckConstraint(
            "last_message_seq >= 0",
            name="chk_visitor_conversations_last_seq",
        ),
        Index(
            "ix_visitor_conversations_tenant_status_created",
            "tenant_id",
            "status",
            "created_at",
        ),
        Index(
            "ix_visitor_conversations_tenant_assignee_status",
            "tenant_id",
            "assignee_id",
            "status",
        ),
        Index(
            "ix_visitor_conversations_tenant_last_message",
            "tenant_id",
            "last_message_at",
            "id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "visitor_session_id"],
            ["visitor_sessions.tenant_id", "visitor_sessions.id"],
            name="fk_visitor_conversations_session",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "previous_conversation_id"],
            ["visitor_conversations.tenant_id", "visitor_conversations.id"],
            name="fk_visitor_conversations_previous",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "assignee_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_visitor_conversations_assignee",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_visitor_conversations_tenant",
        ),
    )


class VisitorMessage(Base, TenantIDMixin, IDMixin):
    """A durable site message with a server-assigned conversation sequence."""

    __tablename__ = "visitor_messages"
    conversation_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    sender_type: Mapped[str] = mapped_column(String(12), nullable=False)
    # Sender is polymorphic: visitor sessions arrive in B, while member rows reference membership.
    sender_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    client_message_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    seq: Mapped[int] = mapped_column(BigInteger, nullable=False)
    body: Mapped[str] = mapped_column(Text(), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    __table_args__ = (
        # G6 下一批：字节精确；访客端写入，响应 DTO 是 Literal。
        CheckConstraint(
            "CAST(sender_type AS BINARY) IN (CAST('visitor' AS BINARY), "
            "CAST('member' AS BINARY))",
            name="chk_visitor_messages_sender_type",
        ),
        CheckConstraint("seq >= 1", name="chk_visitor_messages_seq"),
        UniqueConstraint(
            "tenant_id",
            "conversation_id",
            "sender_type",
            "sender_id",
            "client_message_id",
            name="uq_visitor_messages_client",
        ),
        UniqueConstraint(
            "tenant_id",
            "conversation_id",
            "seq",
            name="uq_visitor_messages_seq",
        ),
        Index(
            "ix_visitor_messages_tenant_sender_client",
            "tenant_id",
            "sender_type",
            "sender_id",
            "client_message_id",
        ),
        Index(
            "ix_visitor_messages_tenant_conversation_occurred",
            "tenant_id",
            "conversation_id",
            "occurred_at",
            "id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["visitor_conversations.tenant_id", "visitor_conversations.id"],
            name="fk_visitor_messages_conversation",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_visitor_messages_tenant",
        ),
    )


class VisitorConversationView(Base, TenantIDMixin, IDMixin):
    """Per-member read and hidden-history cursors; neither cursor changes another member."""

    __tablename__ = "visitor_conversation_views"
    membership_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    conversation_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    read_seq: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    hidden_before_seq: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    __table_args__ = (
        CheckConstraint("read_seq >= 0", name="chk_visitor_views_read_seq"),
        CheckConstraint(
            "hidden_before_seq >= 0",
            name="chk_visitor_views_hidden_seq",
        ),
        UniqueConstraint(
            "tenant_id",
            "membership_id",
            "conversation_id",
            name="uq_visitor_views_member_conversation",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_visitor_views_member",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["visitor_conversations.tenant_id", "visitor_conversations.id"],
            name="fk_visitor_views_conversation",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_visitor_views_tenant",
        ),
    )


class VisitorSession(Base, TenantIDMixin, IDMixin):
    """F07.01-B 最小访客会话：无 Cookie/分析同意，publication 恒 NULL。"""

    __tablename__ = "visitor_sessions"
    publication_id: Mapped[str | None] = mapped_column(UUIDBinary())
    privacy_version: Mapped[str] = mapped_column(String(40), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_visitor_sessions_tenant",
        ),
    )


class VisitorTab(Base, TenantIDMixin, IDMixin):
    """每个浏览器 tab 一条；只存 V token 的 SHA-256，轮换即换哈希。"""

    __tablename__ = "visitor_tabs"
    visitor_session_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    tab_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    token_hash: Mapped[str] = mapped_column(
        VARCHAR(255, collation="ascii_bin"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "visitor_session_id",
            "tab_id",
            name="uq_visitor_tabs_session_tab",
        ),
        UniqueConstraint("token_hash", name="uq_visitor_tabs_token_hash"),
        ForeignKeyConstraint(
            ["tenant_id", "visitor_session_id"],
            ["visitor_sessions.tenant_id", "visitor_sessions.id"],
            name="fk_visitor_tabs_session",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_visitor_tabs_tenant",
        ),
    )


class VisitorReadCursor(Base, TenantIDMixin, IDMixin):
    """访客侧 read 游标：按 (conversation, visitor_session) 独立、只增不减。"""

    __tablename__ = "visitor_read_cursors"
    conversation_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    visitor_session_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    read_seq: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    __table_args__ = (
        CheckConstraint("read_seq >= 0", name="chk_visitor_read_cursors_seq"),
        UniqueConstraint(
            "tenant_id",
            "conversation_id",
            "visitor_session_id",
            name="uq_visitor_read_cursors_scope",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["visitor_conversations.tenant_id", "visitor_conversations.id"],
            name="fk_visitor_read_cursors_conversation",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "visitor_session_id"],
            ["visitor_sessions.tenant_id", "visitor_sessions.id"],
            name="fk_visitor_read_cursors_session",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_visitor_read_cursors_tenant",
        ),
    )
