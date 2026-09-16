"""baseline

Revision ID: 91fc1cc2c8c1
Revises: 
Create Date: 2026-09-15 21:40:01.364997
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '91fc1cc2c8c1'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
