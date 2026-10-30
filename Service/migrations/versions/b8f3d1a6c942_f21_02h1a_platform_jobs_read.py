"""F21.02-H1A platform Job read foundation."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

import app.core.db_types

revision: str = "b8f3d1a6c942"
down_revision: str | Sequence[str] | None = "f2101d5e8b02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "platform_job_runs",
        sa.Column(
            "kind",
            sa.String(length=80),
            nullable=False,
        ),
        sa.Column(
            "resource_type",
            sa.String(length=40),
            nullable=False,
        ),
        sa.Column(
            "resource_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=False,
        ),
        sa.Column(
            "initiator_type",
            sa.String(length=12),
            nullable=False,
        ),
        sa.Column(
            "initiator_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=False,
        ),
        sa.Column(
            "expected_resource_version",
            mysql.INTEGER(unsigned=True),
            nullable=False,
        ),
        sa.Column(
            "result_resource_type",
            sa.String(length=40),
            nullable=True,
        ),
        sa.Column(
            "result_resource_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=True,
        ),
        sa.Column(
            "processed",
            mysql.INTEGER(unsigned=True),
            nullable=False,
        ),
        sa.Column(
            "succeeded",
            mysql.INTEGER(unsigned=True),
            nullable=False,
        ),
        sa.Column(
            "failed",
            mysql.INTEGER(unsigned=True),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column(
            "attempt",
            mysql.INTEGER(unsigned=True),
            nullable=False,
        ),
        sa.Column("lease_until", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column(
            "lease_generation",
            mysql.INTEGER(unsigned=True),
            nullable=False,
        ),
        sa.Column("next_retry_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column(
            "id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=False,
        ),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column(
            "version",
            mysql.INTEGER(unsigned=True),
            nullable=False,
        ),
        sa.CheckConstraint(
            "initiator_type in ('platform_member','system')",
            name="chk_platform_job_runs_initiator",
        ),
        sa.CheckConstraint(
            "status in "
            "('pending','running','retrying','succeeded','failed','cancelled')",
            name="chk_platform_job_runs_status",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_platform_job_runs_created",
        "platform_job_runs",
        ["created_at", "id"],
    )
    op.create_index(
        "ix_platform_job_runs_status_created",
        "platform_job_runs",
        ["status", "created_at", "id"],
    )
    op.create_index(
        "ix_platform_job_runs_kind_created",
        "platform_job_runs",
        ["kind", "created_at", "id"],
    )
    op.execute(
        "INSERT INTO permissions "
        "(id,created_at,updated_at,version,code,description) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000106','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
        "'platform.jobs.read','P 读取平台作业')"
    )
    op.execute(
        "INSERT INTO platform_role_permissions "
        "(id,created_at,updated_at,version,role_id,permission_code) "
        "SELECT UNHEX(REPLACE(UUID(),'-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,pr.id,"
        "'platform.jobs.read' "
        "FROM platform_roles pr WHERE pr.code='platform_admin'"
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM platform_role_permissions "
        "WHERE permission_code='platform.jobs.read'"
    )
    op.execute(
        "DELETE FROM permissions WHERE code='platform.jobs.read'"
    )
    op.drop_index(
        "ix_platform_job_runs_kind_created",
        table_name="platform_job_runs",
    )
    op.drop_index(
        "ix_platform_job_runs_status_created",
        table_name="platform_job_runs",
    )
    op.drop_index(
        "ix_platform_job_runs_created",
        table_name="platform_job_runs",
    )
    op.drop_table("platform_job_runs")
