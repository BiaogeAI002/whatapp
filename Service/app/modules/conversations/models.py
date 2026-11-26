"""T04-A/F06.01 conversation domain tables.

联系人、会话、分配、读取游标和消息共同构成一个租户内的私聊闭环。
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.dialects.mysql import VARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.files import models as _file_models  # noqa: F401
from app.modules.identity.models import IDMixin, TenantIDMixin
from app.modules.message_templates import models as _template_models  # noqa: F401


class Contact(Base, TenantIDMixin, IDMixin):
    """租户联系人；手机号可空，稳定身份由 contact_identities 承载。"""

    __tablename__ = "contacts"
    phone_e164: Mapped[str | None] = mapped_column(String(16))
    display_name: Mapped[str | None] = mapped_column(String(80))
    tags: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        server_default=text("(JSON_ARRAY())"),
    )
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
        # G6-3f：字节精确，拒绝大小写变体（ai_ci 会放过；NO PAD 下尾空格本来就不等）。
        CheckConstraint(
            "CAST(identity_type AS BINARY) IN "
            "(CAST('lid' AS BINARY), CAST('msisdn' AS BINARY))",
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
    client_message_id: Mapped[str | None] = mapped_column(UUIDBinary())
    purpose: Mapped[str | None] = mapped_column(String(16))
    # F06.02C 模板快照：模板 ID/版本/locale 可安全外露，变量与发送快照只存 AEAD 密文，
    # variables_hash 仅覆盖变量 map，供重放与对账复算（P0 冻结稿 §4）。
    message_template_id: Mapped[str | None] = mapped_column(UUIDBinary())
    template_version: Mapped[int | None] = mapped_column(MySQLInteger(unsigned=True))
    locale: Mapped[str | None] = mapped_column(VARCHAR(16))
    variables_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    variables_hash: Mapped[str | None] = mapped_column(
        VARCHAR(64, collation="ascii_bin")
    )
    initiator_type: Mapped[str | None] = mapped_column(String(16))
    initiator_id: Mapped[str | None] = mapped_column(UUIDBinary())
    business_basis_type: Mapped[str | None] = mapped_column(String(32))
    business_basis_id: Mapped[str | None] = mapped_column(UUIDBinary())
    policy_version: Mapped[str | None] = mapped_column(String(40))
    recipient_snapshot_ciphertext: Mapped[str | None] = mapped_column(Text(2048))
    intent_hash: Mapped[str | None] = mapped_column(
        VARCHAR(64, collation="ascii_bin")
    )
    dispatch_generation: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    next_attempt_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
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
        UniqueConstraint(
            "tenant_id",
            "initiator_type",
            "initiator_id",
            "client_message_id",
            name="uq_messages_outbound_client_id",
        ),
        # 模板快照引用同租户模板行；不级联删除/更新消息，历史消息保留自身快照。
        ForeignKeyConstraint(
            ["tenant_id", "message_template_id"],
            ["message_templates.tenant_id", "message_templates.id"],
            name="fk_messages_template",
        ),
        # G6-T1：字节精确比较；默认 collation utf8mb4_0900_ai_ci 是 NO PAD 但大小写
        # 不敏感，raw 写 'INBOUND' 会落库并在读接口 Literal 反序列化时 500。
        CheckConstraint(
            "CAST(direction AS BINARY) IN "
            "(CAST('inbound' AS BINARY), CAST('outbound' AS BINARY))",
            name="chk_messages_direction",
        ),
        CheckConstraint(
            "CAST(kind AS BINARY) IN (CAST('text' AS BINARY), "
            "CAST('media' AS BINARY), CAST('template' AS BINARY))",
            name="chk_messages_kind",
        ),
        CheckConstraint("seq >= 1", name="chk_messages_seq_positive"),
        CheckConstraint(
            "("
            "direction = 'inbound' AND purpose IS NULL AND initiator_type IS NULL "
            "AND initiator_id IS NULL AND client_message_id IS NULL"
            ") OR ("
            "direction = 'outbound' AND purpose IS NOT NULL "
            "AND initiator_type IS NOT NULL AND initiator_id IS NOT NULL "
            "AND business_basis_type IS NOT NULL AND business_basis_id IS NOT NULL "
            "AND policy_version IS NOT NULL "
            "AND recipient_snapshot_ciphertext IS NOT NULL "
            "AND intent_hash IS NOT NULL AND client_message_id IS NOT NULL "
            "AND status IS NOT NULL"
            ")",
            name="chk_messages_outbound_intent",
        ),
        CheckConstraint(
            "dispatch_generation >= 0",
            name="chk_messages_dispatch_generation",
        ),
        Index(
            "ix_messages_tenant_conversation_seq",
            "tenant_id",
            "conversation_id",
            "seq",
        ),
        Index(
            "ix_messages_tenant_occurred_id",
            "tenant_id",
            "occurred_at",
            "id",
        ),
        Index(
            "ix_messages_outbound_queue",
            "tenant_id",
            "direction",
            "status",
            "next_attempt_at",
            "occurred_at",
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


class MessageAttachment(Base, TenantIDMixin, IDMixin):
    """Provider media fetch lifecycle linked to one scanned private File."""

    __tablename__ = "message_attachments"
    message_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    media_type: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    file_id: Mapped[str | None] = mapped_column(UUIDBinary())
    fetch_attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    scan_attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_retry_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    lease_until: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    lease_generation: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_code: Mapped[str | None] = mapped_column(String(80))
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "message_id",
            name="uq_message_attachments_tenant_message",
        ),
        UniqueConstraint(
            "tenant_id",
            "file_id",
            name="uq_message_attachments_tenant_file",
        ),
        # G6-T1：字节精确，拒绝大小写/空白/NUL 变体（默认 collation 会放过）。
        CheckConstraint(
            "CAST(media_type AS BINARY) IN "
            "(CAST('image' AS BINARY), CAST('document' AS BINARY))",
            name="chk_message_attachments_media_type",
        ),
        # G6-P0：字节精确，拒绝大小写/空白/NUL 变体（默认 collation 会放过）。
        CheckConstraint(
            "CAST(status AS BINARY) IN "
            "(CAST('pending_fetch' AS BINARY), CAST('fetching' AS BINARY), "
            "CAST('retrying' AS BINARY), CAST('scanning' AS BINARY), "
            "CAST('ready' AS BINARY), CAST('rejected' AS BINARY), "
            "CAST('failed' AS BINARY))",
            name="chk_message_attachments_status",
        ),
        CheckConstraint(
            "fetch_attempt between 0 and 5",
            name="chk_message_attachments_fetch_attempt",
        ),
        CheckConstraint(
            "scan_attempt between 0 and 5",
            name="chk_message_attachments_scan_attempt",
        ),
        CheckConstraint(
            "lease_generation >= 0",
            name="chk_message_attachments_generation",
        ),
        CheckConstraint(
            "status not in ('ready','rejected') OR file_id IS NOT NULL",
            name="chk_message_attachments_file_shape",
        ),
        CheckConstraint(
            "status <> 'failed' OR error_code IS NOT NULL",
            name="chk_message_attachments_failed_error",
        ),
        Index(
            "ix_message_attachments_claim",
            "tenant_id",
            "status",
            "next_retry_at",
            "created_at",
            "id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_message_attachments_message",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "file_id"],
            ["files.tenant_id", "files.id"],
            name="fk_message_attachments_file",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_message_attachments_tenant",
        ),
    )


class MessagePolicyCheck(Base, TenantIDMixin, IDMixin):
    """每次派发前的当前权限、依据和连接状态复核结果。"""

    __tablename__ = "message_policy_checks"
    message_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    checked_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    initiator_authz_version: Mapped[int] = mapped_column(Integer, nullable=False)
    policy_version: Mapped[str] = mapped_column(String(40), nullable=False)
    business_basis_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    consent_event_id: Mapped[str | None] = mapped_column(UUIDBinary())
    decision: Mapped[str] = mapped_column(String(8), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(80), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "message_id",
            "attempt_number",
            name="uq_message_policy_checks_attempt",
        ),
        # G6-3f：字节精确，拒绝大小写变体（ai_ci 会放过）。
        CheckConstraint(
            "CAST(decision AS BINARY) IN "
            "(CAST('allow' AS BINARY), CAST('deny' AS BINARY))",
            name="chk_message_policy_checks_decision",
        ),
        CheckConstraint(
            "attempt_number >= 1",
            name="chk_message_policy_checks_attempt_positive",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_message_policy_checks_message",
        ),
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_message_policy_checks_tenant"
        ),
    )


class DeliveryAttempt(Base, TenantIDMixin, IDMixin):
    """一次性 provider I/O 尝试；调用前落空结果，结束后条件更新。"""

    __tablename__ = "delivery_attempts"
    message_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    dispatch_generation: Mapped[int] = mapped_column(Integer, nullable=False)
    outcome: Mapped[str | None] = mapped_column(String(16))
    rejection_retryable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    external_id: Mapped[str | None] = mapped_column(String(255))
    error_code: Mapped[str | None] = mapped_column(String(80))
    next_retry_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    started_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "message_id",
            "attempt",
            name="uq_delivery_attempts_message_attempt",
        ),
        CheckConstraint(
            "attempt >= 1",
            name="chk_delivery_attempts_attempt_positive",
        ),
        CheckConstraint(
            "dispatch_generation >= 1",
            name="chk_delivery_attempts_generation_positive",
        ),
        # G6-3h：字节精确，保留 NULL（调用前落空结果）；不加 NOT NULL、不绑 finished_at。
        CheckConstraint(
            "outcome IS NULL OR CAST(outcome AS BINARY) IN "
            "(CAST('accepted' AS BINARY), CAST('rejected' AS BINARY), "
            "CAST('unknown' AS BINARY))",
            name="chk_delivery_attempts_outcome",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_delivery_attempts_message",
        ),
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_delivery_attempts_tenant"
        ),
    )


class MessageReceipt(Base, TenantIDMixin, IDMixin):
    """provider 发送回执；允许早于发送响应到达并暂不绑定消息。"""

    __tablename__ = "message_receipts"
    connection_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    message_id: Mapped[str | None] = mapped_column(UUIDBinary())
    provider_event_id: Mapped[str] = mapped_column(String(64), nullable=False)
    external_message_id: Mapped[str] = mapped_column(String(255), nullable=False)
    correlation_ref: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    matched_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "connection_id",
            "provider_event_id",
            name="uq_message_receipts_provider_event",
        ),
        # G6-T1：字节精确；回执状态直接进 Literal 出参，变体落库会 500。
        CheckConstraint(
            "CAST(status AS BINARY) IN (CAST('accepted' AS BINARY), "
            "CAST('delivered' AS BINARY), CAST('read' AS BINARY), CAST('failed' AS BINARY))",
            name="chk_message_receipts_status",
        ),
        Index(
            "ix_message_receipts_external",
            "tenant_id",
            "connection_id",
            "external_message_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_message_receipts_connection",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_message_receipts_message",
        ),
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_message_receipts_tenant"
        ),
    )


class MessageReconciliationRecord(Base, TenantIDMixin, IDMixin):
    """人工 unknown 补账的不可变证据；不保存正文、联系方式或 provider payload。"""

    __tablename__ = "message_reconciliation_records"
    message_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    actor_membership_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    target_status: Mapped[str] = mapped_column(String(16), nullable=False)
    evidence_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence_ref: Mapped[str] = mapped_column(String(255), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    request_hash: Mapped[str] = mapped_column(
        VARCHAR(64, collation="ascii_bin"),
        nullable=False,
    )
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "message_id",
            name="uq_message_reconciliation_records_message",
        ),
        # G6-3b：字节精确，拒绝大小写变体（ai_ci 会放过；NO PAD 下尾空格本来就不等）。
        CheckConstraint(
            "CAST(target_status AS BINARY) IN "
            "(CAST('accepted' AS BINARY), CAST('delivered' AS BINARY), "
            "CAST('read' AS BINARY), CAST('failed' AS BINARY))",
            name="chk_message_reconciliation_records_target",
        ),
        CheckConstraint(
            "CAST(evidence_kind AS BINARY) IN "
            "(CAST('provider_export' AS BINARY), CAST('support_ticket' AS BINARY))",
            name="chk_message_reconciliation_records_evidence",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_message_reconciliation_records_message",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "actor_membership_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_message_reconciliation_records_actor",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_message_reconciliation_records_tenant",
        ),
    )


class QuotaBucket(Base, TenantIDMixin, IDMixin):
    """发送所需的最小额度桶；产品侧配额管理仍由 T05/T11 负责。"""

    __tablename__ = "quota_buckets"
    metric: Mapped[str] = mapped_column(String(40), nullable=False)
    period_start: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    limit: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    consumed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "metric",
            "period_start",
            name="uq_quota_buckets_tenant_metric_period",
        ),
        CheckConstraint("limit >= 0", name="chk_quota_buckets_limit_nonnegative"),
        CheckConstraint("reserved >= 0", name="chk_quota_buckets_reserved_nonnegative"),
        CheckConstraint("consumed >= 0", name="chk_quota_buckets_consumed_nonnegative"),
        CheckConstraint(
            "reserved + consumed <= `limit`",
            name="chk_quota_buckets_not_over_limit",
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_quota_buckets_tenant"),
    )


class QuotaReservation(Base, TenantIDMixin, IDMixin):
    """同一发送意图的一次额度预留；unknown 保留待对账。"""

    __tablename__ = "quota_reservations"
    metric: Mapped[str] = mapped_column(String(40), nullable=False)
    units: Mapped[int] = mapped_column(Integer, nullable=False)
    operation_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    period_start: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="reserved")
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "metric",
            "operation_id",
            name="uq_quota_reservations_operation",
        ),
        CheckConstraint("units > 0", name="chk_quota_reservations_units_positive"),
        # G6-3d：字节精确，拒绝大小写变体（ai_ci 会放过）。
        CheckConstraint(
            "CAST(status AS BINARY) IN "
            "(CAST('reserved' AS BINARY), CAST('consumed' AS BINARY), "
            "CAST('released' AS BINARY), "
            "CAST('reconciliation_required' AS BINARY))",
            name="chk_quota_reservations_status",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "metric", "period_start"],
            ["quota_buckets.tenant_id", "quota_buckets.metric", "quota_buckets.period_start"],
            name="fk_quota_reservations_bucket",
        ),
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_quota_reservations_tenant"
        ),
    )
