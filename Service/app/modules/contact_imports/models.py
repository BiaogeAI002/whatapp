"""Persistent manual contact import snapshots and normalized rows."""

from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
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


class ContactImport(Base, TenantIDMixin, IDMixin):
    """Versioned import snapshot; manual rows are validated before contacts exist."""

    __tablename__ = "contact_imports"
    source_kind: Mapped[str] = mapped_column(String(12), nullable=False)
    file_id: Mapped[str | None] = mapped_column(UUIDBinary())
    mapping: Mapped[dict[str, Any] | None] = mapped_column(
        JSON(none_as_null=True)
    )
    source_hash: Mapped[str] = mapped_column(
        VARCHAR(64, collation="ascii_bin"),
        nullable=False,
    )
    config_hash: Mapped[str] = mapped_column(
        VARCHAR(64, collation="ascii_bin"),
        nullable=False,
    )
    default_region: Mapped[str | None] = mapped_column(String(2))
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    counts: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    validation_job_id: Mapped[str | None] = mapped_column(UUIDBinary())
    processing_job_id: Mapped[str | None] = mapped_column(UUIDBinary())
    initiator_member_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    confirmed_by: Mapped[str | None] = mapped_column(UUIDBinary())
    __table_args__ = (
        # G6-3b：字节精确，拒绝大小写变体（ai_ci 会放过；NO PAD 下尾空格本来就不等）；
        # 复合 source_shape 仍用 IN 被本列值域守门，结构不动。
        CheckConstraint(
            "CAST(source_kind AS BINARY) IN "
            "(CAST('manual' AS BINARY), CAST('csv' AS BINARY), "
            "CAST('xls' AS BINARY), CAST('xlsx' AS BINARY))",
            name="chk_contact_imports_source_kind",
        ),
        CheckConstraint(
            "(source_kind='manual' AND file_id IS NULL AND mapping IS NULL) OR "
            "(source_kind IN ('csv','xls','xlsx') "
            "AND file_id IS NOT NULL AND mapping IS NOT NULL)",
            name="chk_contact_imports_source_shape",
        ),
        # G6-P0：字节精确，拒绝大小写/空白/NUL 变体（默认 collation 会放过）。
        CheckConstraint(
            "CAST(status AS BINARY) IN "
            "(CAST('validating' AS BINARY), CAST('ready' AS BINARY), "
            "CAST('processing' AS BINARY), CAST('completed' AS BINARY), "
            "CAST('failed' AS BINARY), CAST('cancelled' AS BINARY))",
            name="chk_contact_imports_status",
        ),
        Index(
            "ix_contact_imports_tenant_status_created",
            "tenant_id",
            "status",
            "created_at",
        ),
        Index(
            "ix_contact_imports_tenant_file",
            "tenant_id",
            "file_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "file_id"],
            ["files.tenant_id", "files.id"],
            name="fk_contact_imports_file",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "initiator_member_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_contact_imports_initiator",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "validation_job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_contact_imports_validation_job",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "processing_job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_contact_imports_processing_job",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "confirmed_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_contact_imports_confirmed_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_contact_imports_tenant",
        ),
    )


class ContactImportRow(Base, TenantIDMixin, IDMixin):
    """Encrypted normalized input row and validation/apply result."""

    __tablename__ = "contact_import_rows"
    import_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    row_number: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True),
        nullable=False,
    )
    normalized_contact_ref: Mapped[str | None] = mapped_column(
        VARCHAR(64, collation="ascii_bin")
    )
    phone_ciphertext: Mapped[str | None] = mapped_column(VARCHAR(512))
    display_name: Mapped[str | None] = mapped_column(VARCHAR(80))
    variables: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False)
    disposition: Mapped[str] = mapped_column(String(12), nullable=False)
    selected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    error_codes: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    contact_id: Mapped[str | None] = mapped_column(UUIDBinary())
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "import_id",
            "row_number",
            name="uq_contact_import_rows_number",
        ),
        # G6 下一批：字节精确，拒绝 'VALID' 一类大小写变体；响应 DTO 是 Literal。
        CheckConstraint(
            "CAST(disposition AS BINARY) IN (CAST('valid' AS BINARY), "
            "CAST('error' AS BINARY), CAST('duplicate' AS BINARY), "
            "CAST('conflict' AS BINARY))",
            name="chk_contact_import_rows_disposition",
        ),
        Index(
            "ix_contact_import_rows_tenant_import_disposition",
            "tenant_id",
            "import_id",
            "disposition",
            "row_number",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "import_id"],
            ["contact_imports.tenant_id", "contact_imports.id"],
            name="fk_contact_import_rows_import",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            name="fk_contact_import_rows_contact",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_contact_import_rows_tenant",
        ),
    )
