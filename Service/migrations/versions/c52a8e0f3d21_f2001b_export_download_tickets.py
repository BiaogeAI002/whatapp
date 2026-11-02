"""f2001b_export_download_tickets

Revision ID: c52a8e0f3d21
Revises: b41f7c9d2e10
Create Date: 2026-10-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger

revision: str = "c52a8e0f3d21"
down_revision: str | None = "b41f7c9d2e10"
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
    op.drop_constraint("chk_files_purpose", "files", type_="check")
    op.drop_constraint(
        "chk_files_upload_terminal_shape",
        "files",
        type_="check",
    )
    op.alter_column(
        "files",
        "upload_expires_at",
        existing_type=MySQLDateTime(fsp=6),
        nullable=True,
    )
    op.create_check_constraint(
        "chk_files_purpose",
        "files",
        "purpose IN ('contact_import','export')",
    )
    op.create_check_constraint(
        "chk_files_upload_terminal_shape",
        "files",
        "(status='pending_upload' AND purpose='contact_import' "
        "AND sha256 IS NULL AND upload_token_hash IS NOT NULL "
        "AND upload_expires_at IS NOT NULL) OR "
        "(status<>'pending_upload' AND sha256 IS NOT NULL "
        "AND upload_token_hash IS NULL AND "
        "((purpose='contact_import' AND upload_expires_at IS NOT NULL) "
        "OR (purpose='export' AND upload_expires_at IS NULL)))",
    )

    op.create_table(
        "export_jobs",
        *_id_columns(),
        sa.Column("job_id", sa.BINARY(length=16), nullable=False),
        sa.Column("dataset", sa.String(length=40), nullable=False),
        sa.Column("requested_by", sa.BINARY(length=16), nullable=False),
        sa.Column("filters", sa.JSON(), nullable=False),
        sa.Column("fields", sa.JSON(), nullable=False),
        sa.Column("file_id", sa.BINARY(length=16)),
        sa.Column("expires_at", MySQLDateTime(fsp=6), nullable=False),
        sa.CheckConstraint(
            "dataset='import_errors'",
            name="chk_export_jobs_dataset",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "job_id",
            name="uq_export_jobs_job",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_export_jobs_job",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "requested_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_export_jobs_requested_by",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "file_id"],
            ["files.tenant_id", "files.id"],
            name="fk_export_jobs_file",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_export_jobs_tenant",
        ),
    )
    op.create_index(
        "ix_export_jobs_tenant_created",
        "export_jobs",
        ["tenant_id", "created_at", "id"],
    )

    op.create_table(
        "download_tickets",
        *_id_columns(),
        sa.Column("file_id", sa.BINARY(length=16), nullable=False),
        sa.Column(
            "ticket_hash",
            sa.String(length=255, collation="ascii_bin"),
            nullable=False,
        ),
        sa.Column("subject_type", sa.String(length=12), nullable=False),
        sa.Column("subject_id", sa.BINARY(length=16), nullable=False),
        sa.Column("auth_session_id", sa.BINARY(length=16), nullable=False),
        sa.Column("expires_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("revoked_at", MySQLDateTime(fsp=6)),
        sa.CheckConstraint(
            "subject_type='member'",
            name="chk_download_tickets_subject_type",
        ),
        sa.UniqueConstraint(
            "ticket_hash",
            name="uq_download_tickets_hash",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "file_id"],
            ["files.tenant_id", "files.id"],
            name="fk_download_tickets_file",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "subject_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_download_tickets_subject",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "auth_session_id"],
            ["auth_sessions.tenant_id", "auth_sessions.id"],
            name="fk_download_tickets_auth_session",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_download_tickets_tenant",
        ),
    )
    op.create_index(
        "ix_download_tickets_tenant_file_expiry",
        "download_tickets",
        ["tenant_id", "file_id", "expires_at"],
    )
    op.create_index(
        "ix_download_tickets_tenant_session_expiry",
        "download_tickets",
        ["tenant_id", "auth_session_id", "expires_at"],
    )


def downgrade() -> None:
    op.drop_table("download_tickets")
    op.drop_table("export_jobs")

    # Export files are disposable generated artifacts; remove their metadata
    # before restoring the contact-import-only rev22 file shape.
    op.execute("DELETE FROM files WHERE purpose='export'")
    op.drop_constraint(
        "chk_files_upload_terminal_shape",
        "files",
        type_="check",
    )
    op.drop_constraint("chk_files_purpose", "files", type_="check")
    op.alter_column(
        "files",
        "upload_expires_at",
        existing_type=MySQLDateTime(fsp=6),
        nullable=False,
    )
    op.create_check_constraint(
        "chk_files_purpose",
        "files",
        "purpose='contact_import'",
    )
    op.create_check_constraint(
        "chk_files_upload_terminal_shape",
        "files",
        "(status='pending_upload' AND sha256 IS NULL "
        "AND upload_token_hash IS NOT NULL) OR "
        "(status<>'pending_upload' AND sha256 IS NOT NULL "
        "AND upload_token_hash IS NULL)",
    )
