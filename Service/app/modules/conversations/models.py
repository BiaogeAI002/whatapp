"""T04-A/F06.01 conversation domain tables.

联系人、会话、分配、读取游标和消息共同构成一个租户内的私聊闭环。
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.identity.models import IDMixin, TenantIDMixin


class Contact(Base, TenantIDMixin, IDMixin):
    """租户联系人；手机号可空，稳定身份由 contact_identities 承载。"""

    __tablename__ = "contacts"
    phone_e164: Mapped[str | None] = mapped_column(String(16))
    display_name: Mapped[str | None] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(String(80), nullable=False)
    suppressed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    erased_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        UniqueConstraint("tenant_id", "phone_e164", name="uq_contacts_tenant_phone"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_contacts_tenant"),
    )


class ContactIdentity(Base, TenantIDMixin, IDMixin):
    """联系人的 provider 身份；@lid 与手机号并存，不把 LID 反推成手机号。"""

    __tablename__ = "contact_identities"
    contact_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    identity_type: Mapped[str] = mapped_column(String(12), nullable=False)
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "identity_type",
            "external_id",
            name="uq_contact_identities_tenant_type_external",
        ),
        CheckConstraint(
            "identity_type in ('lid','msisdn')",
            name="chk_contact_identities_type",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            name="fk_contact_identities_contact",
        ),
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_contact_identities_tenant"
        ),
    )


class Conversation(Base, TenantIDMixin, IDMixin):
    """租户私聊会话；外部 chat ID 允许为空，消息序号由本行水位递增。"""

    __tablename__ = "conversations"
    connection_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    contact_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    external_chat_id: Mapped[str | None] = mapped_column(String(255))
    last_message_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    last_inbound_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    last_message_seq: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0
    )
    archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    starred: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "connection_id",
            "contact_id",
            name="uq_conversations_tenant_connection_contact",
        ),
        UniqueConstraint(
            "tenant_id",
            "connection_id",
            "external_chat_id",
            name="uq_conversations_tenant_connection_chat",
        ),
        CheckConstraint("last_message_seq >= 0", name="chk_conversations_seq_nonnegative"),
        ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_conversations_connection",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            name="fk_conversations_contact",
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_conversations_tenant"),
    )


class ConversationAssignment(Base, TenantIDMixin, IDMixin):
    """会话当前负责人；历史转派写审计，本表保持一对话一负责人。"""

    __tablename__ = "conversation_assignments"
    conversation_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    membership_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "conversation_id",
            name="uq_conversation_assignments_tenant_conversation",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            name="fk_conversation_assignments_conversation",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_conversation_assignments_member",
        ),
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_conversation_assignments_tenant"
        ),
    )


class ConversationRead(Base, TenantIDMixin, IDMixin):
    """成员本人已读水位；读取游标只允许单调递增，不标他人已读。"""

    __tablename__ = "conversation_reads"
    conversation_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    membership_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    last_read_seq: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "conversation_id",
            "membership_id",
            name="uq_conversation_reads_tenant_conversation_member",
        ),
        CheckConstraint("last_read_seq >= 0", name="chk_conversation_reads_nonnegative"),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            name="fk_conversation_reads_conversation",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_conversation_reads_member",
        ),
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_conversation_reads_tenant"
        ),
    )


class Message(Base, TenantIDMixin, IDMixin):
    """租户消息；seq 是会话内严格递增的排序与未读基准。"""

    __tablename__ = "messages"
    conversation_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    connection_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    seq: Mapped[int] = mapped_column(BigInteger, nullable=False)
    direction: Mapped[str] = mapped_column(String(12), nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    body: Mapped[str | None] = mapped_column(Text(4096))
    caption: Mapped[str | None] = mapped_column(Text(1024))
    file_id: Mapped[str | None] = mapped_column(UUIDBinary())
    external_message_id: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str | None] = mapped_column(String(40))
    occurred_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(80))
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "conversation_id", "seq", name="uq_messages_tenant_conversation_seq"
        ),
        UniqueConstraint(
            "tenant_id",
            "connection_id",
            "external_message_id",
            name="uq_messages_tenant_connection_external_id",
        ),
        CheckConstraint("direction in ('inbound','outbound')", name="chk_messages_direction"),
        CheckConstraint("kind in ('text','media','template')", name="chk_messages_kind"),
        CheckConstraint("seq >= 1", name="chk_messages_seq_positive"),
        Index(
            "ix_messages_tenant_conversation_seq",
            "tenant_id",
            "conversation_id",
            "seq",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            name="fk_messages_conversation",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_messages_connection",
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_messages_tenant"),
    )
