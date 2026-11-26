"""F19 tenant configuration heads, immutable revisions and active entries."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Computed,
    ForeignKeyConstraint,
    Index,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.dialects.mysql import VARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.identity.models import IDMixin, TenantIDMixin


class ConfigurationRevision(Base, TenantIDMixin, IDMixin):
    """Immutable namespace snapshot; only validation and active metadata change."""

    __tablename__ = "configuration_revisions"
    namespace: Mapped[str] = mapped_column(VARCHAR(40), nullable=False)
    revision: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False)
    base_version: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False)
    config_values: Mapped[dict[str, Any]] = mapped_column("values", JSON, nullable=False)
    validation: Mapped[str] = mapped_column(VARCHAR(10), nullable=False, default="pending")
    validation_errors: Mapped[list[dict[str, str]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    origin: Mapped[str] = mapped_column(VARCHAR(12), nullable=False)
    active: Mapped[bool] = mapped_column(nullable=False, default=False)
    active_key: Mapped[str | None] = mapped_column(
        VARCHAR(40),
        Computed(
            "CASE WHEN active THEN namespace ELSE NULL END",
            persisted=True,
        ),
        nullable=True,
    )
    created_by: Mapped[str | None] = mapped_column(UUIDBinary())
    validated_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    validation_job_id: Mapped[str | None] = mapped_column(UUIDBinary())
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "namespace",
            "revision",
            name="uq_configuration_revisions_number",
        ),
        UniqueConstraint(
            "tenant_id",
            "namespace",
            "active_key",
            name="uq_configuration_revisions_namespace_active",
        ),
        UniqueConstraint(
            "tenant_id",
            "validation_job_id",
            name="uq_configuration_revisions_validation_job",
        ),
        CheckConstraint(
            "revision >= 1 AND base_version >= 0",
            name="chk_configuration_revisions_numbers",
        ),
        # G6-3e：字节精确，拒绝大小写变体（ai_ci 会放过）。
        # validation_shape / initial_shape / active_passed 仍做组合与生效判定，结构不动。
        CheckConstraint(
            "CAST(validation AS BINARY) IN "
            "(CAST('pending' AS BINARY), CAST('passed' AS BINARY), "
            "CAST('failed' AS BINARY))",
            name="chk_configuration_revisions_validation",
        ),
        CheckConstraint(
            "CAST(origin AS BINARY) IN "
            "(CAST('initial' AS BINARY), CAST('candidate' AS BINARY), "
            "CAST('defaults' AS BINARY), CAST('rollback' AS BINARY))",
            name="chk_configuration_revisions_origin",
        ),
        CheckConstraint(
            "NOT active OR validation='passed'",
            name="chk_configuration_revisions_active_passed",
        ),
        CheckConstraint(
            "(origin='initial' AND created_by IS NULL AND validation='passed') "
            "OR (origin<>'initial' AND created_by IS NOT NULL)",
            name="chk_configuration_revisions_initial_shape",
        ),
        CheckConstraint(
            "(validation='failed' AND JSON_LENGTH(validation_errors)>0) "
            "OR (validation IN ('pending','passed') "
            "AND JSON_LENGTH(validation_errors)=0)",
            name="chk_configuration_revisions_validation_shape",
        ),
        Index(
            "ix_configuration_revisions_tenant_namespace_created",
            "tenant_id",
            "namespace",
            "created_at",
            "id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_configuration_revisions_created_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "validation_job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_configuration_revisions_validation_job",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_configuration_revisions_tenant",
        ),
    )


class ConfigurationHead(Base, TenantIDMixin, IDMixin):
    """One mutable CAS head per tenant namespace."""

    __tablename__ = "configuration_heads"
    namespace: Mapped[str] = mapped_column(VARCHAR(40), nullable=False)
    active_revision: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "namespace",
            name="uq_configuration_heads_tenant_namespace",
        ),
        CheckConstraint(
            "active_revision >= 1",
            name="chk_configuration_heads_active_revision",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "namespace", "active_revision"],
            [
                "configuration_revisions.tenant_id",
                "configuration_revisions.namespace",
                "configuration_revisions.revision",
            ],
            name="fk_configuration_heads_active_revision",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_configuration_heads_tenant",
        ),
    )


class SettingEntry(Base, TenantIDMixin, IDMixin):
    """Materialized active namespace values."""

    __tablename__ = "settings"
    namespace: Mapped[str] = mapped_column(VARCHAR(40), nullable=False)
    key: Mapped[str] = mapped_column(VARCHAR(80), nullable=False)
    value: Mapped[Any] = mapped_column(JSON, nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "namespace",
            "key",
            name="uq_settings_tenant_namespace_key",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "namespace"],
            [
                "configuration_heads.tenant_id",
                "configuration_heads.namespace",
            ],
            name="fk_settings_configuration_head",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_settings_tenant",
        ),
    )
