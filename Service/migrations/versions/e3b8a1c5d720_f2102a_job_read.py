"""f21_02a_job_read

Revision ID: e3b8a1c5d720
Revises: d2a7f9c4e610
Create Date: 2026-10-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e3b8a1c5d720"
down_revision: str | None = "d2a7f9c4e610"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the tenant Job read permission, menu and list indexes."""

    op.create_index(
        "ix_job_runs_tenant_created",
        "job_runs",
        ["tenant_id", "created_at", "id"],
    )
    op.create_index(
        "ix_job_runs_tenant_status_created",
        "job_runs",
        ["tenant_id", "status", "created_at", "id"],
    )
    op.create_index(
        "ix_job_runs_tenant_kind_created",
        "job_runs",
        ["tenant_id", "kind", "created_at", "id"],
    )
    op.execute(
        "INSERT INTO permissions "
        "(id,created_at,updated_at,version,code,description) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000193','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
        "'jobs.read','M 读取本租户作业')"
    )
    op.execute(
        "INSERT INTO menus "
        "(id,created_at,updated_at,version,code,parent_code,route_name,"
        "permission_code,sort) "
        "VALUES ("
        "UNHEX(REPLACE('00000000-0000-4000-8000-000000000194','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'menu.jobs',NULL,"
        "'jobs','jobs.read',72)"
    )


def downgrade() -> None:
    """Remove grants, menu and permission before dropping list indexes."""

    op.execute("DELETE FROM menus WHERE code = 'menu.jobs'")
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code = 'jobs.read'"
    )
    op.execute("DELETE FROM permissions WHERE code = 'jobs.read'")
    op.drop_index("ix_job_runs_tenant_kind_created", table_name="job_runs")
    op.drop_index("ix_job_runs_tenant_status_created", table_name="job_runs")
    op.drop_index("ix_job_runs_tenant_created", table_name="job_runs")
