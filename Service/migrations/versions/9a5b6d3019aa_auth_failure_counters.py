"""auth_failure_counters

Revision ID: 9a5b6d3019aa
Revises: 4f3a2c91d6e8
Create Date: 2026-09-22 17:36:09.710546
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = '9a5b6d3019aa'
down_revision: Union[str, None] = '4f3a2c91d6e8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('auth_failure_counters',
    sa.Column('scope', sa.String(length=16), nullable=False),
    sa.Column('identity_hash', mysql.VARCHAR(collation='ascii_bin', length=64), nullable=False),
    sa.Column('failures', mysql.INTEGER(unsigned=True), nullable=False),
    sa.Column('locked_until', mysql.DATETIME(fsp=6), nullable=True),
    sa.Column('updated_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.PrimaryKeyConstraint('scope', 'identity_hash', name='pk_auth_failure_counters')
    )


def downgrade() -> None:
    op.drop_table('auth_failure_counters')
