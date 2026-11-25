"""merge F06.02B inbound media

Revision ID: 0a863d6da2fb
Revises: b7f11a0c9d21, f0602b1c3d4e
Create Date: 2026-11-24 02:16:54.730978
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0a863d6da2fb'
down_revision: Union[str, None] = ('b7f11a0c9d21', 'f0602b1c3d4e')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
