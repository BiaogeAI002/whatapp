"""T03/F05 企业连接与 provider 事件表（DEC04 内核首发）。

业务状态由本服务持有，Evolution 仅提供实例会话和事件。二维码、provider
session 与全局 apikey 不进入本领域表的明文列。
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Computed,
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

_CONNECTION_STATES = (
    "pending_authorization",
    "verifying",
    "active",
    "degraded",
    "disabled",
    "revoked",
    "error",
    "archived",
)
# G6-T1/3h：business_connections.status 与 connection_events.to_state 都用字节精确比较，
# 值集同源于 _CONNECTION_STATES；legacy 的 `in (...)` 文本常量已随 to_state 收紧移除。
_STATE_BINARY_SQL = ",".join(f"CAST('{state}' AS BINARY)" for state in _CONNECTION_STATES)


class ProviderConfig(Base, TenantIDMixin, IDMixin):
    """租户可见的 provider 逻辑配置；部署环境持有实际 URL/apikey。"""

    __tablename__ = "provider_configs"
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    secret_ref: Mapped[str | None] = mapped_column(String(255))
    capabilities: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_provider_configs_tenant_name"),
        # G6-3b：字节精确，拒绝大小写变体（ai_ci 会放过；NO PAD 下尾空格本来就不等）。
        CheckConstraint(
            "CAST(provider AS BINARY) IN (CAST('evolution' AS BINARY))",
            name="chk_provider_configs_provider",
        ),
        Index("ix_provider_configs_tenant_enabled", "tenant_id", "enabled"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_provider_configs_tenant"),
    )


class BusinessConnection(Base, TenantIDMixin, IDMixin):
    """企业连接；活跃 provider 与外部号码组合全局唯一。"""

    __tablename__ = "business_connections"
    provider_config_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    external_business_id: Mapped[str | None] = mapped_column(String(255))
    external_number_id: Mapped[str | None] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    phone_e164: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    authorized_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    last_checked_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    last_error_code: Mapped[str | None] = mapped_column(String(80))
    active_external_number_id: Mapped[str | None] = mapped_column(
        String(255),
        Computed(
            "CASE WHEN status IN ('verifying','active','degraded') "
            "THEN external_number_id ELSE NULL END",
            persisted=True,
        ),
    )
    __table_args__ = (
        CheckConstraint(
            f"CAST(status AS BINARY) IN ({_STATE_BINARY_SQL})",
            name="chk_business_connections_status",
        ),
        # G6-3b：字节精确，拒绝大小写变体（ai_ci 会放过；NO PAD 下尾空格本来就不等）。
        CheckConstraint(
            "CAST(provider AS BINARY) IN (CAST('evolution' AS BINARY))",
            name="chk_business_connections_provider",
        ),
        Index("ix_business_connections_tenant_status", "tenant_id", "status"),
        Index(
            "uq_business_connections_active_provider_number",
            "provider",
            "active_external_number_id",
            unique=True,
        ),
        ForeignKeyConstraint(
            ["tenant_id", "provider_config_id"],
            ["provider_configs.tenant_id", "provider_configs.id"],
            name="fk_business_connections_provider_config",
        ),
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_business_connections_tenant"
        ),
    )


class OnboardingIntent(Base, TenantIDMixin, IDMixin):
    """每个连接唯一的当前接入意图；重复 onboarding 复用并刷新二维码代数。"""

    __tablename__ = "onboarding_intents"
    connection_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    provider_config_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    initiator_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    qr_generation: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True), nullable=False, default=0
    )
    last_qr_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "connection_id",
            name="uq_onboarding_intents_tenant_connection",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_onboarding_intents_connection",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "provider_config_id"],
            ["provider_configs.tenant_id", "provider_configs.id"],
            name="fk_onboarding_intents_provider_config",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "initiator_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_onboarding_intents_initiator",
        ),
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_onboarding_intents_tenant"
        ),
    )


class ConnectionAssignment(Base, TenantIDMixin, IDMixin):
    """把连接的允许动作授予租户内组织，不改变连接所有权。"""

    __tablename__ = "connection_assignments"
    connection_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    organization_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    permissions: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "connection_id",
            "organization_id",
            name="uq_connection_assignments_tenant_connection_org",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_connection_assignments_connection",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "organization_id"],
            ["organizations.tenant_id", "organizations.id"],
            name="fk_connection_assignments_organization",
        ),
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_connection_assignments_tenant"
        ),
    )


class ConnectionEvent(Base, TenantIDMixin, IDMixin):
    """只增的连接状态事件，供审计与页面历史读取。"""

    __tablename__ = "connection_events"
    connection_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    from_state: Mapped[str | None] = mapped_column(String(40))
    to_state: Mapped[str] = mapped_column(String(40), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(80), nullable=False)
    __table_args__ = (
        # G6-3h：复用同源值集的字节精确形式，不新造常量。
        CheckConstraint(
            f"CAST(to_state AS BINARY) IN ({_STATE_BINARY_SQL})",
            name="chk_connection_events_to_state",
        ),
        Index(
            "ix_connection_events_tenant_connection_time",
            "tenant_id",
            "connection_id",
            "occurred_at",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_connection_events_connection",
        ),
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_connection_events_tenant"
        ),
    )


class ConnectionEventInbox(Base, TenantIDMixin, IDMixin):
    """provider webhook 的耐久 Inbox；payload 在写入前已脱敏。"""

    __tablename__ = "connection_event_inbox"
    connection_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    provider_event: Mapped[str] = mapped_column(String(80), nullable=False)
    provider_event_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(
        VARCHAR(64, collation="ascii_bin"), nullable=False
    )
    payload_hash: Mapped[str] = mapped_column(
        VARCHAR(64, collation="ascii_bin"), nullable=False
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempt: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True), nullable=False, default=0
    )
    last_error_code: Mapped[str | None] = mapped_column(String(80))
    processed_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "dedupe_key", name="uq_connection_event_inbox_tenant_dedupe"
        ),
        # G6-3e：字节精确，拒绝大小写变体（ai_ci 会放过；NO PAD 下尾空格本来就不等）。
        CheckConstraint(
            "CAST(status AS BINARY) IN "
            "(CAST('pending' AS BINARY), CAST('processing' AS BINARY), "
            "CAST('processed' AS BINARY), CAST('failed' AS BINARY))",
            name="chk_connection_event_inbox_status",
        ),
        Index(
            "ix_connection_event_inbox_status_attempt",
            "status",
            "attempt",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_connection_event_inbox_connection",
        ),
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_connection_event_inbox_tenant"
        ),
    )
