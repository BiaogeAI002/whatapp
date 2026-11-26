"""Tenant-scoped provider message template snapshots for F11.01-A."""

from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.dialects.mysql import VARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.identity.models import IDMixin, TenantIDMixin


class MessageTemplate(Base, TenantIDMixin, IDMixin):
    """上游审批模板快照；不因为本地写入就宣称 approved。"""

    __tablename__ = "message_templates"
    connection_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    external_id: Mapped[str | None] = mapped_column(VARCHAR(255))
    name: Mapped[str] = mapped_column(VARCHAR(80), nullable=False)
    locale: Mapped[str] = mapped_column(VARCHAR(16), nullable=False)
    template_version: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True), nullable=False, default=1
    )
    approval: Mapped[str] = mapped_column(String(16), nullable=False)
    body_schema: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    __table_args__ = (
        # G6 下一批：字节精确；approval 来自模板同步结果，响应 DTO 是 Literal。
        CheckConstraint(
            "CAST(approval AS BINARY) IN (CAST('unverified' AS BINARY), "
            "CAST('pending' AS BINARY), CAST('approved' AS BINARY), "
            "CAST('rejected' AS BINARY), CAST('disabled' AS BINARY))",
            name="chk_message_templates_approval",
        ),
        CheckConstraint(
            "template_version >= 1",
            name="chk_message_templates_version",
        ),
        UniqueConstraint(
            "tenant_id",
            "connection_id",
            "external_id",
            name="uq_message_templates_external",
        ),
        Index(
            "ix_message_templates_tenant_connection_approval",
            "tenant_id",
            "connection_id",
            "approval",
            "created_at",
            "id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_message_templates_connection",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_message_templates_tenant",
        ),
    )
