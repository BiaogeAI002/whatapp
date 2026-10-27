"""f2001a_private_files

Revision ID: a8d10e3f5b72
Revises: f7ca0b2d4e61
Create Date: 2026-10-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger

revision: str = "a8d10e3f5b72"
down_revision: str | None = "f7ca0b2d4e61"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "files",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column(
            "storage_key",
            sa.VARCHAR(length=255, collation="ascii_bin"),
            nullable=False,
        ),
        sa.Column("filename", sa.VARCHAR(length=255), nullable=False),
        sa.Column("declared_mime", sa.String(length=100), nullable=False),
        sa.Column("detected_mime", sa.String(length=100), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column(
            "sha256",
            sa.VARCHAR(length=64, collation="ascii_bin"),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "upload_token_hash",
            sa.VARCHAR(length=255, collation="ascii_bin"),
            nullable=True,
        ),
        sa.Column("upload_expires_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("uploaded_at", MySQLDateTime(fsp=6), nullable=True),
        sa.Column("expires_at", MySQLDateTime(fsp=6), nullable=True),
        sa.Column("scan_engine", sa.String(length=80), nullable=True),
        sa.Column("scan_checked_at", MySQLDateTime(fsp=6), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("created_by", sa.BINARY(length=16), nullable=False),
        sa.Column("id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("version", MySQLInteger(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "purpose='contact_import'",
            name="chk_files_purpose",
        ),
        sa.CheckConstraint(
            "status in "
            "('pending_upload','quarantined','scanning','ready','rejected',"
            "'retrying','failed','deleted')",
            name="chk_files_status",
        ),
        sa.CheckConstraint(
            "(status='pending_upload' AND sha256 IS NULL "
            "AND upload_token_hash IS NOT NULL) OR "
            "(status<>'pending_upload' AND sha256 IS NOT NULL "
            "AND upload_token_hash IS NULL)",
            name="chk_files_upload_terminal_shape",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_files_created_by",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_files_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("storage_key", name="uq_files_storage_key"),
        sa.UniqueConstraint(
            "upload_token_hash",
            name="uq_files_upload_token_hash",
        ),
    )
    op.create_index(
        "ix_files_tenant_status_created",
        "files",
        ["tenant_id", "status", "created_at"],
    )

    op.execute(
        "INSERT INTO permissions "
        "(id,created_at,updated_at,version,code,description) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000178','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'files.read','M 读取私有文件元数据'),"
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000179','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'files.write','M 上传私有文件')"
    )
    op.execute(
        "INSERT INTO menus "
        "(id,created_at,updated_at,version,code,parent_code,route_name,"
        "permission_code,sort) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000180','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'menu.files',NULL,"
        "'files','files.read',69)"
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code IN "
        "('files.read','files.write')"
    )
    op.execute("DELETE FROM menus WHERE code='menu.files'")
    op.execute(
        "DELETE FROM permissions WHERE code IN ('files.read','files.write')"
    )
    op.drop_table("files")
