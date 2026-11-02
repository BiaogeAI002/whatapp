"""F21.02-H1C platform Job command state and idempotency."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

import app.core.db_types

revision: str = "d4a1b7c9e2f0"
down_revision: str | Sequence[str] | None = "b8f3d1a6c942"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "platform_job_runs",
        sa.Column("retry_of_job_id", app.core.db_types.UUIDBinary(length=16)),
    )
    op.add_column(
        "platform_job_runs",
        sa.Column("cancel_requested_at", mysql.DATETIME(fsp=6), nullable=True),
    )
    op.add_column(
        "platform_job_runs",
        sa.Column(
            "cancel_requested_by",
            app.core.db_types.UUIDBinary(length=16),
            nullable=True,
        ),
    )
    op.create_check_constraint(
        "chk_platform_job_runs_cancel_request_pair",
        "platform_job_runs",
        "(cancel_requested_at IS NULL AND cancel_requested_by IS NULL) OR "
        "(cancel_requested_at IS NOT NULL AND cancel_requested_by IS NOT NULL)",
    )
    op.create_unique_constraint(
        "uq_platform_job_runs_retry_of",
        "platform_job_runs",
        ["retry_of_job_id"],
    )
    op.create_foreign_key(
        "fk_platform_job_runs_retry_of",
        "platform_job_runs",
        "platform_job_runs",
        ["retry_of_job_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_platform_job_runs_cancel_requested_by",
        "platform_job_runs",
        "platform_memberships",
        ["cancel_requested_by"],
        ["id"],
    )
    op.create_table(
        "platform_idempotency_records",
        sa.Column(
            "platform_membership_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=False,
        ),
        sa.Column("operation", sa.String(length=100), nullable=False),
        sa.Column("key", sa.String(length=128), nullable=False),
        sa.Column(
            "request_hash",
            mysql.VARCHAR(length=64, collation="ascii_bin"),
            nullable=False,
        ),
        sa.Column("resource_id", app.core.db_types.UUIDBinary(length=16)),
        sa.Column("http_status", mysql.INTEGER(unsigned=True)),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["platform_membership_id"],
            ["platform_memberships.id"],
            name="fk_platform_idempotency_records_membership",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "platform_membership_id",
            "operation",
            "key",
            name="uq_platform_idempotency_records_scope",
        ),
    )
    op.create_index(
        "ix_platform_idempotency_records_expires",
        "platform_idempotency_records",
        ["expires_at", "id"],
    )
    op.execute(
        "INSERT INTO permissions "
        "(id,created_at,updated_at,version,code,description) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000107','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
        "'platform.jobs.cancel','P 取消平台作业'),"
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000108','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
        "'platform.jobs.retry','P 重试平台作业')"
    )
    op.execute(
        "INSERT INTO platform_role_permissions "
        "(id,created_at,updated_at,version,role_id,permission_code) "
        "SELECT UNHEX(REPLACE(UUID(),'-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,pr.id,p.code "
        "FROM platform_roles pr "
        "JOIN permissions p "
        "ON p.code IN ('platform.jobs.cancel','platform.jobs.retry') "
        "WHERE pr.code='platform_admin'"
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM platform_role_permissions "
        "WHERE permission_code IN ('platform.jobs.cancel','platform.jobs.retry')"
    )
    op.execute(
        "DELETE FROM permissions "
        "WHERE code IN ('platform.jobs.cancel','platform.jobs.retry')"
    )
    op.drop_index(
        "ix_platform_idempotency_records_expires",
        table_name="platform_idempotency_records",
    )
    op.drop_table("platform_idempotency_records")
    op.drop_constraint(
        "fk_platform_job_runs_cancel_requested_by",
        "platform_job_runs",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_platform_job_runs_retry_of",
        "platform_job_runs",
        type_="foreignkey",
    )
    op.drop_constraint(
        "uq_platform_job_runs_retry_of",
        "platform_job_runs",
        type_="unique",
    )
    op.drop_constraint(
        "chk_platform_job_runs_cancel_request_pair",
        "platform_job_runs",
        type_="check",
    )
    op.drop_column("platform_job_runs", "cancel_requested_by")
    op.drop_column("platform_job_runs", "cancel_requested_at")
    op.drop_column("platform_job_runs", "retry_of_job_id")
