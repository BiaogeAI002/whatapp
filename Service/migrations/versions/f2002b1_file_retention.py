"""f20.02b1 file retention

Revision ID: f2002b1a
Revises: e14b8c7d925a
Create Date: 2026-10-26
"""

from collections.abc import Sequence

from alembic import op

revision: str = "f2002b1a"
down_revision: str | None = "e14b8c7d925a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_files_retention_expiry",
        "files",
        ["purpose", "status", "expires_at", "id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_files_retention_expiry", table_name="files")
