"""f0703_translations

Revision ID: f0703c1d2e4f
Revises: f6c1d4b8e3a7
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.dialects.mysql import VARCHAR

revision: str = "f0703c1d2e4f"
down_revision: str | None = "f6c1d4b8e3a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """F07.03 翻译任务表与读写权限（DEC07 mock-only）。"""

    op.create_table(
        "translation_jobs",
        sa.Column("tenant_id", sa.BINARY(length=16), nullable=False),
        sa.Column("job_id", sa.BINARY(length=16), nullable=False),
        sa.Column("message_id", sa.BINARY(length=16), nullable=False),
        sa.Column("source_channel", sa.String(length=20), nullable=False),
        sa.Column("target_locale", VARCHAR(16), nullable=False),
        sa.Column("source_text", sa.Text(length=4096), nullable=False),
        sa.Column("translated_text", sa.Text(length=4096), nullable=True),
        sa.Column("provider", sa.String(length=40), nullable=True),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("requested_by", sa.BINARY(length=16), nullable=False),
        sa.Column("confirmed_by", sa.BINARY(length=16), nullable=True),
        sa.Column("confirmed_at", MySQLDateTime(fsp=6), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("id", sa.BINARY(length=16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column(
            "version",
            MySQLInteger(unsigned=True),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.CheckConstraint(
            "CAST(status AS BINARY) IN "
            "(CAST('pending' AS BINARY), CAST('running' AS BINARY), "
            "CAST('succeeded' AS BINARY), CAST('failed' AS BINARY))",
            name="chk_translation_jobs_status",
        ),
        sa.CheckConstraint(
            "CAST(source_channel AS BINARY) IN (CAST('whatsapp' AS BINARY))",
            name="chk_translation_jobs_source_channel",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_translation_jobs_job",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_translation_jobs_message",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "requested_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_translation_jobs_requested_by",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "confirmed_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_translation_jobs_confirmed_by",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_translation_jobs_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_translation_jobs"),
        sa.UniqueConstraint(
            "tenant_id",
            "job_id",
            name="uq_translation_jobs_job",
        ),
    )
    op.create_index(
        "ix_translation_jobs_tenant_created",
        "translation_jobs",
        ["tenant_id", "created_at", "id"],
        unique=False,
    )
    op.create_index(
        "ix_translation_jobs_tenant_status_created",
        "translation_jobs",
        ["tenant_id", "status", "created_at", "id"],
        unique=False,
    )
    op.execute(
        "INSERT INTO permissions "
        "(id,created_at,updated_at,version,code,description) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000154','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
        "'translations.read','M 读取翻译任务'),"
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000155','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
        "'translations.write','M 创建与确认翻译')"
    )


def downgrade() -> None:
    """回滚翻译权限与表。"""

    op.execute(
        "DELETE FROM role_permissions WHERE permission_code IN "
        "('translations.read','translations.write')"
    )
    op.execute(
        "DELETE FROM permissions WHERE code IN "
        "('translations.read','translations.write')"
    )
    op.drop_table("translation_jobs")
