"""t02_p5b auth_sessions.mfa_verified

Revision ID: 1d2c12068b6a
Revises: 9aa6e72e7174
Create Date: 2026-09-26 22:49:42.218406
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '1d2c12068b6a'
down_revision: Union[str, None] = '9aa6e72e7174'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # MFA step-up 标记（DEC11 ②）：NOT NULL 且不设默认——写入只来自服务层显式赋值。
    # 既有行由 MySQL 隐式补 0（未验证）：存量会话切管理员上下文前须补做一次
    # step-up，属"未知即未验证"的收敛方向，不给历史会话开免验通道
    op.add_column('auth_sessions', sa.Column('mfa_verified', sa.Boolean(), nullable=False))


def downgrade() -> None:
    op.drop_column('auth_sessions', 'mfa_verified')
