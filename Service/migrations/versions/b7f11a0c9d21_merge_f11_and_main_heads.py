"""Merge F11 Wave-1 and current main migration heads.

Revision ID: b7f11a0c9d21
Revises: ca7036ede654, d4a1b7c9e2f0, f1101c7d4e2a
Create Date: 2026-11-23
"""

from collections.abc import Sequence

revision: str = "b7f11a0c9d21"
down_revision: str | Sequence[str] | None = (
    "ca7036ede654",
    "d4a1b7c9e2f0",
    "f1101c7d4e2a",
)
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
