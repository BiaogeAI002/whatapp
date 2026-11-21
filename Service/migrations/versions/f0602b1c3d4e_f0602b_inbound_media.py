"""F06.02B inbound message attachment lifecycle."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger

import app.core.db_types

revision: str = "f0602b1c3d4e"
down_revision: str | Sequence[str] | None = "b8f3d1a6c942"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "message_attachments",
        sa.Column("tenant_id", sa.BINARY(16), nullable=False),
        sa.Column("message_id", app.core.db_types.UUIDBinary(16), nullable=False),
        sa.Column("media_type", sa.String(16), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("file_id", app.core.db_types.UUIDBinary(16), nullable=True),
        sa.Column("fetch_attempt", MySQLInteger(unsigned=True), nullable=False),
        sa.Column("scan_attempt", MySQLInteger(unsigned=True), nullable=False),
        sa.Column("next_retry_at", MySQLDateTime(fsp=6), nullable=True),
        sa.Column("lease_until", MySQLDateTime(fsp=6), nullable=True),
        sa.Column("lease_generation", MySQLInteger(unsigned=True), nullable=False),
        sa.Column("error_code", sa.String(80), nullable=True),
        sa.Column("id", app.core.db_types.UUIDBinary(16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("version", MySQLInteger(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "media_type in ('image','document')",
            name="chk_message_attachments_media_type",
        ),
        sa.CheckConstraint(
            "status in "
            "('pending_fetch','fetching','retrying','scanning','ready','rejected','failed')",
            name="chk_message_attachments_status",
        ),
        sa.CheckConstraint(
            "fetch_attempt between 0 and 5",
            name="chk_message_attachments_fetch_attempt",
        ),
        sa.CheckConstraint(
            "scan_attempt between 0 and 5",
            name="chk_message_attachments_scan_attempt",
        ),
        sa.CheckConstraint(
            "lease_generation >= 0",
            name="chk_message_attachments_generation",
        ),
        sa.CheckConstraint(
            "status not in ('ready','rejected') OR file_id IS NOT NULL",
            name="chk_message_attachments_file_shape",
        ),
        sa.CheckConstraint(
            "status <> 'failed' OR error_code IS NOT NULL",
            name="chk_message_attachments_failed_error",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_message_attachments_message",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "file_id"],
            ["files.tenant_id", "files.id"],
            name="fk_message_attachments_file",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_message_attachments_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "message_id",
            name="uq_message_attachments_tenant_message",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "file_id",
            name="uq_message_attachments_tenant_file",
        ),
    )
    op.create_index(
        "ix_message_attachments_claim",
        "message_attachments",
        ["tenant_id", "status", "next_retry_at", "created_at", "id"],
    )

    op.drop_constraint("chk_files_purpose", "files", type_="check")
    op.drop_constraint("chk_files_upload_terminal_shape", "files", type_="check")
    op.alter_column(
        "files",
        "created_by",
        existing_type=sa.BINARY(16),
        nullable=True,
    )
    op.create_check_constraint(
        "chk_files_purpose",
        "files",
        "purpose IN ('contact_import','export','message_attachment')",
    )
    op.create_check_constraint(
        "chk_files_creator_shape",
        "files",
        "(purpose IN ('contact_import','export') AND created_by IS NOT NULL) "
        "OR (purpose='message_attachment' AND created_by IS NULL)",
    )
    op.create_check_constraint(
        "chk_files_upload_terminal_shape",
        "files",
        "(status='pending_upload' AND purpose='contact_import' "
        "AND sha256 IS NULL AND upload_token_hash IS NOT NULL "
        "AND upload_expires_at IS NOT NULL AND created_by IS NOT NULL) OR "
        "(status<>'pending_upload' AND sha256 IS NOT NULL "
        "AND upload_token_hash IS NULL AND created_by IS NOT NULL AND "
        "((purpose='contact_import' AND upload_expires_at IS NOT NULL) "
        "OR (purpose='export' AND upload_expires_at IS NULL))) OR "
        "(status<>'pending_upload' AND purpose='message_attachment' "
        "AND sha256 IS NOT NULL AND upload_token_hash IS NULL "
        "AND upload_expires_at IS NULL AND created_by IS NULL)",
    )


def downgrade() -> None:
    connection = op.get_bind()
    media_rows = connection.execute(
        sa.text(
            "SELECT "
            "(SELECT COUNT(*) FROM message_attachments) + "
            "(SELECT COUNT(*) FROM files WHERE purpose='message_attachment')"
        )
    ).scalar_one()
    if media_rows:
        raise RuntimeError(
            "refusing to downgrade while message_attachment metadata or bytes exist"
        )
    op.drop_constraint("chk_files_upload_terminal_shape", "files", type_="check")
    op.drop_constraint("chk_files_creator_shape", "files", type_="check")
    op.drop_constraint("chk_files_purpose", "files", type_="check")
    op.alter_column(
        "files",
        "created_by",
        existing_type=sa.BINARY(16),
        nullable=False,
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
    op.drop_table("message_attachments")
