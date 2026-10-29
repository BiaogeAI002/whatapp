"""f21_02d_local_inflight_cancel

Revision ID: b7c2d9e3f104
Revises: a6f1c8d2e947
Create Date: 2026-10-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

from app.core.db_types import UUIDBinary

revision: str = "b7c2d9e3f104"
down_revision: str | None = "a6f1c8d2e947"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Persist a member's request to stop a cancellable running local Job."""

    op.add_column(
        "job_runs",
        sa.Column("cancel_requested_at", mysql.DATETIME(fsp=6), nullable=True),
    )
    op.add_column(
        "job_runs",
        sa.Column("cancel_requested_by", UUIDBinary(), nullable=True),
    )
    op.create_foreign_key(
        "fk_job_runs_cancel_requested_by",
        "job_runs",
        "memberships",
        ["tenant_id", "cancel_requested_by"],
        ["tenant_id", "id"],
    )


def downgrade() -> None:
    """Remove the in-flight cancellation request state."""

    op.drop_constraint(
        "fk_job_runs_cancel_requested_by",
        "job_runs",
        type_="foreignkey",
    )
    op.drop_column("job_runs", "cancel_requested_by")
    op.drop_column("job_runs", "cancel_requested_at")
