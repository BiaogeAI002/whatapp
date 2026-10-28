"""f21_02c_safe_internal_job_retry

Revision ID: a6f1c8d2e947
Revises: f4c9b2d6e831
Create Date: 2026-10-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.db_types import UUIDBinary

revision: str = "a6f1c8d2e947"
down_revision: str | None = "f4c9b2d6e831"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add safe retry permission and immutable one-child Job lineage."""

    op.add_column(
        "job_runs",
        sa.Column("retry_of_job_id", UUIDBinary(), nullable=True),
    )
    op.create_unique_constraint(
        "uq_job_runs_tenant_retry_of",
        "job_runs",
        ["tenant_id", "retry_of_job_id"],
    )
    op.create_foreign_key(
        "fk_job_runs_retry_of",
        "job_runs",
        "job_runs",
        ["tenant_id", "retry_of_job_id"],
        ["tenant_id", "id"],
    )
    op.execute(
        "INSERT INTO permissions "
        "(id,created_at,updated_at,version,code,description) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000196','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
        "'jobs.retry','M 重试安全的失败内部作业')"
    )


def downgrade() -> None:
    """Remove retry grants, lineage and the permission."""

    op.execute(
        "DELETE FROM role_permissions WHERE permission_code = 'jobs.retry'"
    )
    op.execute("DELETE FROM permissions WHERE code = 'jobs.retry'")
    op.drop_constraint("fk_job_runs_retry_of", "job_runs", type_="foreignkey")
    op.drop_constraint(
        "uq_job_runs_tenant_retry_of",
        "job_runs",
        type_="unique",
    )
    op.drop_column("job_runs", "retry_of_job_id")
