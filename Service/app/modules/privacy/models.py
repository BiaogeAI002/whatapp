"""Privacy request state for approved export/erase Job creation."""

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


class PrivacyRequest(Base, TenantIDMixin, IDMixin):
    """Versioned request whose approval is the only path to a privacy Job."""

    __tablename__ = "privacy_requests"
    subject_type: Mapped[str] = mapped_column(String(16), nullable=False)
    subject_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    action: Mapped[str] = mapped_column(String(8), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    decision: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")
    requested_by: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    job_id: Mapped[str | None] = mapped_column(UUIDBinary())
    decided_by: Mapped[str | None] = mapped_column(UUIDBinary())
    decided_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    decision_reason: Mapped[str | None] = mapped_column(String(500))
    __table_args__ = (
        # G6-3d：字节精确，拒绝大小写变体（ai_ci 会放过；NO PAD 下尾空格本来就不等）。
        CheckConstraint(
            "CAST(subject_type AS BINARY) IN "
            "(CAST('contact' AS BINARY), CAST('visitor' AS BINARY), "
            "CAST('site_identity' AS BINARY))",
            name="chk_privacy_requests_subject_type",
        ),
        CheckConstraint(
            "CAST(action AS BINARY) IN "
            "(CAST('export' AS BINARY), CAST('erase' AS BINARY))",
            name="chk_privacy_requests_action",
        ),
        # decision_shape 仍用等号形态的结构判定，本列值域收紧后由它守门，结构不动。
        CheckConstraint(
            "CAST(decision AS BINARY) IN "
            "(CAST('pending' AS BINARY), CAST('approved' AS BINARY), "
            "CAST('rejected' AS BINARY))",
            name="chk_privacy_requests_decision",
        ),
        CheckConstraint(
            "(decision='pending' AND decided_by IS NULL AND decided_at IS NULL "
            "AND job_id IS NULL) OR "
            "(decision='approved' AND decided_by IS NOT NULL AND decided_at IS NOT NULL "
            "AND job_id IS NOT NULL AND decision_reason IS NULL) OR "
            "(decision='rejected' AND decided_by IS NOT NULL AND decided_at IS NOT NULL "
            "AND job_id IS NULL AND decision_reason IS NOT NULL)",
            name="chk_privacy_requests_decision_shape",
        ),
        Index(
            "ix_privacy_requests_tenant_created",
            "tenant_id",
            "created_at",
            "id",
        ),
        Index(
            "ix_privacy_requests_tenant_decision_created",
            "tenant_id",
            "decision",
            "created_at",
            "id",
        ),
        UniqueConstraint(
            "tenant_id",
            "job_id",
            name="uq_privacy_requests_tenant_job",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "requested_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_privacy_requests_requested_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "decided_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_privacy_requests_decided_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_privacy_requests_job",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_privacy_requests_tenant",
        ),
    )


class PrivacyEraseReceipt(Base, TenantIDMixin, IDMixin):
    """PII-free execution evidence for one approved Contact erase Job."""

    __tablename__ = "privacy_erase_receipts"
    request_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    job_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    contact_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    phase: Mapped[str] = mapped_column(String(16), nullable=False)
    counts: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    files_total: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True),
        nullable=False,
        default=0,
    )
    files_deleted: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True),
        nullable=False,
        default=0,
    )
    evidence_sha256: Mapped[str | None] = mapped_column(
        VARCHAR(64, collation="ascii_bin")
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        MySQLDateTime(fsp=6)
    )
    error_code: Mapped[str | None] = mapped_column(String(80))
    __table_args__ = (
        # G6-3f：字节精确，拒绝大小写变体（ai_ci 会放过；NO PAD 下尾空格本来就不等）。
        # phase_shape 仍做字段组合判定，本列值域收紧后由它守门，结构不动。
        CheckConstraint(
            "CAST(phase AS BINARY) IN "
            "(CAST('preflight' AS BINARY), CAST('files' AS BINARY), "
            "CAST('database' AS BINARY), CAST('succeeded' AS BINARY), "
            "CAST('failed' AS BINARY))",
            name="chk_privacy_erase_receipts_phase",
        ),
        CheckConstraint(
            "files_deleted <= files_total",
            name="chk_privacy_erase_receipts_file_counts",
        ),
        CheckConstraint(
            "(phase='succeeded' AND evidence_sha256 IS NOT NULL "
            "AND CHAR_LENGTH(evidence_sha256)=64 AND completed_at IS NOT NULL "
            "AND error_code IS NULL) OR "
            "(phase='failed' AND completed_at IS NOT NULL "
            "AND error_code IS NOT NULL) OR "
            "(phase IN ('preflight','files','database') "
            "AND completed_at IS NULL AND error_code IS NULL)",
            name="chk_privacy_erase_receipts_phase_shape",
        ),
        UniqueConstraint(
            "tenant_id",
            "request_id",
            name="uq_privacy_erase_receipts_request",
        ),
        UniqueConstraint(
            "tenant_id",
            "job_id",
            name="uq_privacy_erase_receipts_job",
        ),
        Index(
            "ix_privacy_erase_receipts_tenant_phase_created",
            "tenant_id",
            "phase",
            "created_at",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "request_id"],
            ["privacy_requests.tenant_id", "privacy_requests.id"],
            name="fk_privacy_erase_receipts_request",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_privacy_erase_receipts_job",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            name="fk_privacy_erase_receipts_contact",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_privacy_erase_receipts_tenant",
        ),
    )


class PrivacyEraseFile(Base, TenantIDMixin, IDMixin):
    """One private File byte-deletion task owned by an erase receipt."""

    __tablename__ = "privacy_erase_files"
    receipt_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    file_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    reason: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")
    attempt: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True),
        nullable=False,
        default=0,
    )
    error_code: Mapped[str | None] = mapped_column(String(80))
    __table_args__ = (
        # G6-3f：字节精确，拒绝大小写变体（ai_ci 会放过；NO PAD 下尾空格本来就不等）。
        CheckConstraint(
            "CAST(reason AS BINARY) IN "
            "(CAST('privacy_export' AS BINARY), CAST('contact_export' AS BINARY), "
            "CAST('import_source' AS BINARY), "
            "CAST('import_errors_export' AS BINARY), "
            "CAST('message_attachment' AS BINARY))",
            name="chk_privacy_erase_files_reason",
        ),
        # status_shape 仍做 error_code 组合判定，本列值域收紧后由它守门，结构不动。
        CheckConstraint(
            "CAST(status AS BINARY) IN "
            "(CAST('pending' AS BINARY), CAST('deleted' AS BINARY), "
            "CAST('failed' AS BINARY))",
            name="chk_privacy_erase_files_status",
        ),
        CheckConstraint(
            "attempt >= 0",
            name="chk_privacy_erase_files_attempts",
        ),
        CheckConstraint(
            "(status='failed' AND error_code IS NOT NULL) OR "
            "(status IN ('pending','deleted') AND error_code IS NULL)",
            name="chk_privacy_erase_files_status_shape",
        ),
        UniqueConstraint(
            "tenant_id",
            "receipt_id",
            "file_id",
            name="uq_privacy_erase_files_receipt_file",
        ),
        Index(
            "ix_privacy_erase_files_tenant_receipt_status",
            "tenant_id",
            "receipt_id",
            "status",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "receipt_id"],
            ["privacy_erase_receipts.tenant_id", "privacy_erase_receipts.id"],
            name="fk_privacy_erase_files_receipt",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "file_id"],
            ["files.tenant_id", "files.id"],
            name="fk_privacy_erase_files_file",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_privacy_erase_files_tenant",
        ),
    )
