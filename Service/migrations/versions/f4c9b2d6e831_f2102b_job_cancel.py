"""f21_02b_job_cancel

Revision ID: f4c9b2d6e831
Revises: e3b8a1c5d720
Create Date: 2026-10-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = "f4c9b2d6e831"
down_revision: str | None = "e3b8a1c5d720"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the permission for cancelling unclaimed pending jobs."""

    op.execute(
        "INSERT INTO permissions "
        "(id,created_at,updated_at,version,code,description) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000195','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
        "'jobs.cancel','M 取消待领取作业')"
    )


def downgrade() -> None:
    """Remove role grants and the pending Job cancel permission."""

    op.execute(
        "DELETE FROM role_permissions WHERE permission_code = 'jobs.cancel'"
    )
    op.execute("DELETE FROM permissions WHERE code = 'jobs.cancel'")
