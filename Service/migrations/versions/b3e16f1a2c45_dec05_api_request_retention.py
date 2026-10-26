"""dec05_api_request_retention

Revision ID: b3e16f1a2c45
Revises: a2f15d0e2f34
Create Date: 2026-10-25
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b3e16f1a2c45"
down_revision: str | None = "a2f15d0e2f34"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # DEC05 cleanup claims the oldest raw telemetry across tenants. A created/id prefix prevents
    # each bounded batch from sorting the full table before it can delete the selected keys.
    op.create_index(
        "ix_api_requests_retention_created",
        "api_requests",
        ["created_at", "id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_api_requests_retention_created", table_name="api_requests")
