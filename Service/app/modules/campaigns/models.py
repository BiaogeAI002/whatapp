"""Tenant campaign draft, validation and recipient facts."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.dialects.mysql import VARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.identity.models import IDMixin, TenantIDMixin


class Campaign(Base, TenantIDMixin, IDMixin):
    """活动草稿；F11.01-A 只允许 draft/validating，不开放排期状态。"""

    __tablename__ = "campaigns"
    connection_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    message_template_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    created_by: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    authorized_by: Mapped[str | None] = mapped_column(UUIDBinary())
    name: Mapped[str] = mapped_column(VARCHAR(80), nullable=False)
    locale: Mapped[str] = mapped_column(VARCHAR(16), nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    audience: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    variable_bindings: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    source_import_id: Mapped[str | None] = mapped_column(UUIDBinary())
    content_preset_id: Mapped[str | None] = mapped_column(UUIDBinary())
    content_preset_version: Mapped[int | None] = mapped_column(MySQLInteger(unsigned=True))
    config_hash: Mapped[str] = mapped_column(VARCHAR(64, collation="ascii_bin"), nullable=False)
    validation_hash: Mapped[str | None] = mapped_column(VARCHAR(64, collation="ascii_bin"))
    validation_expires_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    scheduled_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    # G1：状态列必须字节比较（ascii_bin），否则 utf8mb4_0900_ai_ci 下 'DRAFT'
    # 也能通过 CHECK，随后读接口枚举校验 500。
    status: Mapped[str] = mapped_column(
        VARCHAR(12, collation="ascii_bin"), nullable=False, default="draft"
    )
    __table_args__ = (
        CheckConstraint(
            # G1：ascii_bin 仍是 PAD SPACE，`status IN (...)` 会忽略尾随空格；
            # 用字节比较把八个合法值钉死，尾随空格/大小写/NUL/非 ASCII 一律拒绝。
            "CAST(status AS BINARY) IN ("
            "CAST('draft' AS BINARY), CAST('validating' AS BINARY), "
            "CAST('scheduled' AS BINARY), CAST('running' AS BINARY), "
            "CAST('paused' AS BINARY), CAST('completed' AS BINARY), "
            "CAST('cancelled' AS BINARY), CAST('failed' AS BINARY))",
            name="chk_campaigns_status",
        ),
        Index(
            "ix_campaigns_tenant_status_created",
            "tenant_id",
            "status",
            "created_at",
            "id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_campaigns_connection",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "message_template_id"],
            ["message_templates.tenant_id", "message_templates.id"],
            name="fk_campaigns_template",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_campaigns_created_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "authorized_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_campaigns_authorized_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "source_import_id"],
            ["contact_imports.tenant_id", "contact_imports.id"],
            name="fk_campaigns_source_import",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "content_preset_id"],
            ["content_presets.tenant_id", "content_presets.id"],
            name="fk_campaigns_content_preset",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_campaigns_tenant",
        ),
    )


class CampaignValidation(Base, TenantIDMixin, IDMixin):
    """一次性 validation 结果；token 只存哈希。"""

    __tablename__ = "campaign_validations"
    campaign_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    job_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    campaign_version: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False)
    config_hash: Mapped[str] = mapped_column(VARCHAR(64, collation="ascii_bin"), nullable=False)
    validation_token_hash: Mapped[str] = mapped_column(
        VARCHAR(255, collation="ascii_bin"), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    eligible_count: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True), nullable=False, default=0
    )
    suppressed_count: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True), nullable=False, default=0
    )
    errors: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    __table_args__ = (
        Index(
            "ix_campaign_validations_tenant_campaign_created",
            "tenant_id",
            "campaign_id",
            "created_at",
            "id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "campaign_id"],
            ["campaigns.tenant_id", "campaigns.id"],
            name="fk_campaign_validations_campaign",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_campaign_validations_job",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_campaign_validations_tenant",
        ),
    )


class CampaignRecipient(Base, TenantIDMixin, IDMixin):
    """验证阶段物化的收件人事实；不可重发或恢复。"""

    __tablename__ = "campaign_recipients"
    campaign_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    contact_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    step: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False, default=1)
    message_id: Mapped[str | None] = mapped_column(UUIDBinary())
    eligibility: Mapped[str] = mapped_column(String(12), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(VARCHAR(80))
    variable_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    source_row_id: Mapped[str | None] = mapped_column(UUIDBinary())
    rendered_hash: Mapped[str] = mapped_column(VARCHAR(64, collation="ascii_bin"), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "campaign_id",
            "contact_id",
            "step",
            name="uq_campaign_recipients_scope",
        ),
        # G6-T1：字节精确；名单资格直接进 Literal 出参。
        CheckConstraint(
            "CAST(eligibility AS BINARY) IN (CAST('eligible' AS BINARY), "
            "CAST('suppressed' AS BINARY), CAST('pending' AS BINARY))",
            name="chk_campaign_recipients_eligibility",
        ),
        Index(
            "ix_campaign_recipients_tenant_campaign",
            "tenant_id",
            "campaign_id",
            "eligibility",
            "contact_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "campaign_id"],
            ["campaigns.tenant_id", "campaigns.id"],
            name="fk_campaign_recipients_campaign",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            name="fk_campaign_recipients_contact",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_campaign_recipients_message",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "source_row_id"],
            ["contact_import_rows.tenant_id", "contact_import_rows.id"],
            name="fk_campaign_recipients_source_row",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_campaign_recipients_tenant",
        ),
    )
