"""Persistent export requests and short-lived download capabilities."""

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
from sqlalchemy.dialects.mysql import VARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base
from app.modules.identity.models import IDMixin, TenantIDMixin


class ExportJob(Base, TenantIDMixin, IDMixin):
    """One bounded dataset export and its generated private File."""

    __tablename__ = "export_jobs"
    job_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    dataset: Mapped[str] = mapped_column(String(40), nullable=False)
    requested_by: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    filters: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    fields: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    file_id: Mapped[str | None] = mapped_column(UUIDBinary())
    expires_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6),
        nullable=False,
    )
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "job_id",
            name="uq_export_jobs_job",
        ),
        # G6-3b：字节精确，拒绝大小写变体（ai_ci 会放过；NO PAD 下尾空格本来就不等）。
        CheckConstraint(
            "CAST(dataset AS BINARY) IN "
            "(CAST('import_errors' AS BINARY), CAST('contacts' AS BINARY), "
            "CAST('privacy_contact' AS BINARY), "
            "CAST('campaign_report' AS BINARY))",
            name="chk_export_jobs_dataset",
        ),
        Index(
            "ix_export_jobs_tenant_created",
            "tenant_id",
            "created_at",
            "id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_export_jobs_job",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "requested_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_export_jobs_requested_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "file_id"],
            ["files.tenant_id", "files.id"],
            name="fk_export_jobs_file",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_export_jobs_tenant",
        ),
    )


class DownloadTicket(Base, TenantIDMixin, IDMixin):
    """A File URL capability that still requires its bound M session."""

    __tablename__ = "download_tickets"
    file_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    ticket_hash: Mapped[str] = mapped_column(
        VARCHAR(255, collation="ascii_bin"),
        nullable=False,
    )
    subject_type: Mapped[str] = mapped_column(String(12), nullable=False)
    subject_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    auth_session_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6),
        nullable=False,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        MySQLDateTime(fsp=6)
    )
    __table_args__ = (
        UniqueConstraint(
            "ticket_hash",
            name="uq_download_tickets_hash",
        ),
        # G6-3h：字节精确；单值，原式为等号，这里用同形的 IN 单元素。
        CheckConstraint(
            "CAST(subject_type AS BINARY) IN (CAST('member' AS BINARY))",
            name="chk_download_tickets_subject_type",
        ),
        Index(
            "ix_download_tickets_tenant_file_expiry",
            "tenant_id",
            "file_id",
            "expires_at",
        ),
        Index(
            "ix_download_tickets_tenant_session_expiry",
            "tenant_id",
            "auth_session_id",
            "expires_at",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "file_id"],
            ["files.tenant_id", "files.id"],
            name="fk_download_tickets_file",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "subject_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_download_tickets_subject",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "auth_session_id"],
            ["auth_sessions.tenant_id", "auth_sessions.id"],
            name="fk_download_tickets_auth_session",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_download_tickets_tenant",
        ),
    )
