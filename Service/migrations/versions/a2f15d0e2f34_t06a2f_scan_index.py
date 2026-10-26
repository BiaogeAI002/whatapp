"""t06a2f_scan_index

Revision ID: a2f15d0e2f34
Revises: a2f14c0d1e23
Create Date: 2026-10-25
"""

from collections.abc import Sequence

from alembic import op

revision: str = "a2f15d0e2f34"
down_revision: str | None = "a2f14c0d1e23"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Index the tenant time cursor used by bounded keyword scan batches."""

    op.create_index(
        "ix_messages_tenant_occurred_id",
        "messages",
        ["tenant_id", "occurred_at", "id"],
        unique=False,
    )


def downgrade() -> None:
    """Remove the keyword scan cursor index."""

    op.drop_index("ix_messages_tenant_occurred_id", table_name="messages")
