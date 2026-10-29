"""f21.03b2 contact privacy erase receipts

Revision ID: b7e2c4d6f8a1
Revises: d9e4f1a2b603
Create Date: 2026-10-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger

revision: str = "b7e2c4d6f8a1"
down_revision: str | None = "d9e4f1a2b603"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _id_columns() -> tuple[sa.Column[object], ...]:
    return (
        sa.Column("tenant_id", sa.BINARY(length=16), primary_key=True),
        sa.Column("id", sa.BINARY(length=16), primary_key=True),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("version", MySQLInteger(unsigned=True), nullable=False),
    )


def upgrade() -> None:
    """Add PII-free Contact erase receipts and private File tasks."""

    op.create_table(
        "privacy_erase_receipts",
        *_id_columns(),
        sa.Column("request_id", sa.BINARY(length=16), nullable=False),
        sa.Column("job_id", sa.BINARY(length=16), nullable=False),
        sa.Column("contact_id", sa.BINARY(length=16), nullable=False),
        sa.Column("phase", sa.String(length=16), nullable=False),
        sa.Column("counts", sa.JSON(), nullable=False),
        sa.Column(
            "files_total",
            MySQLInteger(unsigned=True),
            nullable=False,
        ),
        sa.Column(
            "files_deleted",
            MySQLInteger(unsigned=True),
            nullable=False,
        ),
        sa.Column(
            "evidence_sha256",
            sa.String(length=64, collation="ascii_bin"),
        ),
        sa.Column("completed_at", MySQLDateTime(fsp=6)),
        sa.Column("error_code", sa.String(length=80)),
        sa.CheckConstraint(
            "phase in ('preflight','files','database','succeeded','failed')",
            name="chk_privacy_erase_receipts_phase",
        ),
        sa.CheckConstraint(
            "files_deleted <= files_total",
            name="chk_privacy_erase_receipts_file_counts",
        ),
        sa.CheckConstraint(
            "(phase='succeeded' AND evidence_sha256 IS NOT NULL "
            "AND CHAR_LENGTH(evidence_sha256)=64 AND completed_at IS NOT NULL "
            "AND error_code IS NULL) OR "
            "(phase='failed' AND completed_at IS NOT NULL "
            "AND error_code IS NOT NULL) OR "
            "(phase IN ('preflight','files','database') "
            "AND completed_at IS NULL AND error_code IS NULL)",
            name="chk_privacy_erase_receipts_phase_shape",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "request_id",
            name="uq_privacy_erase_receipts_request",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "job_id",
            name="uq_privacy_erase_receipts_job",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "request_id"],
            ["privacy_requests.tenant_id", "privacy_requests.id"],
            name="fk_privacy_erase_receipts_request",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_privacy_erase_receipts_job",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            name="fk_privacy_erase_receipts_contact",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_privacy_erase_receipts_tenant",
        ),
    )
    op.create_index(
        "ix_privacy_erase_receipts_tenant_phase_created",
        "privacy_erase_receipts",
        ["tenant_id", "phase", "created_at"],
    )

    op.create_table(
        "privacy_erase_files",
        *_id_columns(),
        sa.Column("receipt_id", sa.BINARY(length=16), nullable=False),
        sa.Column("file_id", sa.BINARY(length=16), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column(
            "attempt",
            MySQLInteger(unsigned=True),
            nullable=False,
        ),
        sa.Column("error_code", sa.String(length=80)),
        sa.CheckConstraint(
            "reason in ('privacy_export','contact_export','import_source',"
            "'import_errors_export','message_attachment')",
            name="chk_privacy_erase_files_reason",
        ),
        sa.CheckConstraint(
            "status in ('pending','deleted','failed')",
            name="chk_privacy_erase_files_status",
        ),
        sa.CheckConstraint(
            "attempt >= 0",
            name="chk_privacy_erase_files_attempts",
        ),
        sa.CheckConstraint(
            "(status='failed' AND error_code IS NOT NULL) OR "
            "(status IN ('pending','deleted') AND error_code IS NULL)",
            name="chk_privacy_erase_files_status_shape",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "receipt_id",
            "file_id",
            name="uq_privacy_erase_files_receipt_file",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "receipt_id"],
            ["privacy_erase_receipts.tenant_id", "privacy_erase_receipts.id"],
            name="fk_privacy_erase_files_receipt",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "file_id"],
            ["files.tenant_id", "files.id"],
            name="fk_privacy_erase_files_file",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_privacy_erase_files_tenant",
        ),
    )
    op.create_index(
        "ix_privacy_erase_files_tenant_receipt_status",
        "privacy_erase_files",
        ["tenant_id", "receipt_id", "status"],
    )


def downgrade() -> None:
    """Drop erase evidence only after completed receipts have been archived."""

    succeeded = op.get_bind().execute(
        sa.text(
            "SELECT COUNT(*) FROM privacy_erase_receipts "
            "WHERE phase='succeeded'"
        )
    ).scalar_one()
    if succeeded:
        # 迁移无法重建已完成的擦除证据，也不能证明对应私有字节已清理。
        raise RuntimeError("请先归档擦除证据并清理关联文件，再降级 rev35")
    op.drop_index(
        "ix_privacy_erase_files_tenant_receipt_status",
        table_name="privacy_erase_files",
    )
    op.drop_table("privacy_erase_files")
    op.drop_index(
        "ix_privacy_erase_receipts_tenant_phase_created",
        table_name="privacy_erase_receipts",
    )
    op.drop_table("privacy_erase_receipts")
