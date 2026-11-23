"""merge F19 and F21 heads

Revision ID: ca7036ede654
Revises: f1901a2b3c4d, f21_01e_runtime_logs_read
Create Date: 2026-11-22 23:39:26.007923
"""
from collections.abc import Sequence


revision: str = 'ca7036ede654'
down_revision: str | Sequence[str] | None = ('f1901a2b3c4d', 'f21_01e_runtime_logs_read')
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
