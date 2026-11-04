"""Tenant content preset model for F11.01 BC035-BC037."""

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import VARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.identity.models import IDMixin, TenantIDMixin


class ContentPreset(Base, TenantIDMixin, IDMixin):
    """Tenant-local content; never represents provider template approval."""

    __tablename__ = "content_presets"
    name: Mapped[str] = mapped_column(VARCHAR(80), nullable=False)
    body: Mapped[str] = mapped_column(Text(), nullable=False)
    locale: Mapped[str] = mapped_column(VARCHAR(16), nullable=False)
    variable_keys: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    media_file_id: Mapped[str | None] = mapped_column(UUIDBinary())
    enabled: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=True)
    archived_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    created_by: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_content_presets_name"),
        CheckConstraint("version >= 1", name="chk_content_presets_version"),
        CheckConstraint(
            "char_length(body) between 1 and 4096",
            name="chk_content_presets_body",
        ),
        Index(
            "ix_content_presets_tenant_enabled_created",
            "tenant_id",
            "enabled",
            "created_at",
            "id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_content_presets_created_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_content_presets_tenant",
        ),
    )
