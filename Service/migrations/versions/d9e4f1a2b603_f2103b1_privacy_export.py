"""f21.03b1 contact privacy export dataset

Revision ID: d9e4f1a2b603
Revises: c8d3e0f2a501
Create Date: 2026-10-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "d9e4f1a2b603"
down_revision: str | None = "c8d3e0f2a501"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Allow approved Contact privacy requests to own export artifacts."""

    op.drop_constraint(
        "chk_export_jobs_dataset",
        "export_jobs",
        type_="check",
    )
    op.create_check_constraint(
        "chk_export_jobs_dataset",
        "export_jobs",
        "dataset IN ('import_errors','contacts','privacy_contact')",
    )


def downgrade() -> None:
    """Remove privacy export artifacts before narrowing the dataset enum."""

    op.execute("DELETE FROM export_jobs WHERE dataset='privacy_contact'")
    op.drop_constraint(
        "chk_export_jobs_dataset",
        "export_jobs",
        type_="check",
    )
    op.create_check_constraint(
        "chk_export_jobs_dataset",
        "export_jobs",
        "dataset IN ('import_errors','contacts')",
    )
