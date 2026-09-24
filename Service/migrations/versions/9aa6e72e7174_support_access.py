"""support_access

Revision ID: 9aa6e72e7174
Revises: e8c94ded1db7
Create Date: 2026-09-23 16:22:03.540697
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

import app.core.db_types  # noqa: F401  使 autogenerate 渲染的 app.core.db_types.UUIDBinary 可解析

revision: str = '9aa6e72e7174'
down_revision: Union[str, None] = 'e8c94ded1db7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('support_access_grants',
    sa.Column('support_user_id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('approved_by', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('reason', sa.String(length=500), nullable=False),
    sa.Column('allowed_actions', sa.JSON(), nullable=False),
    sa.Column('resource_scope', sa.JSON(), nullable=False),
    sa.Column('expires_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('revoked_at', mysql.DATETIME(fsp=6), nullable=True),
    sa.Column('tenant_id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('updated_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('version', mysql.INTEGER(unsigned=True), nullable=False),
    sa.ForeignKeyConstraint(['support_user_id'], ['platform_memberships.id'], name='fk_support_access_grants_support_user'),
    sa.ForeignKeyConstraint(['tenant_id', 'approved_by'], ['memberships.tenant_id', 'memberships.id'], name='fk_support_access_grants_approved_by'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_support_access_grants_tenant'),
    sa.PrimaryKeyConstraint('tenant_id', 'id')
    )
    op.create_index('ix_support_grants_user_expires', 'support_access_grants', ['tenant_id', 'support_user_id', 'expires_at'], unique=False)
    op.create_table('support_access_requests',
    sa.Column('support_user_id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('requested_actions', sa.JSON(), nullable=False),
    sa.Column('requested_resource_scope', sa.JSON(), nullable=False),
    sa.Column('reason', sa.String(length=500), nullable=False),
    sa.Column('expires_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('decision', sa.String(length=10), nullable=False),
    sa.Column('decided_by', app.core.db_types.UUIDBinary(length=16), nullable=True),
    sa.Column('grant_id', app.core.db_types.UUIDBinary(length=16), nullable=True),
    sa.Column('tenant_id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('updated_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('version', mysql.INTEGER(unsigned=True), nullable=False),
    sa.CheckConstraint("decision in ('pending','approved','rejected')", name='chk_support_access_requests_decision'),
    sa.ForeignKeyConstraint(['support_user_id'], ['platform_memberships.id'], name='fk_support_access_requests_support_user'),
    sa.ForeignKeyConstraint(['tenant_id', 'grant_id'], ['support_access_grants.tenant_id', 'support_access_grants.id'], name='fk_support_access_requests_grant'),
    sa.ForeignKeyConstraint(['tenant_id', 'decided_by'], ['memberships.tenant_id', 'memberships.id'], name='fk_support_access_requests_decided_by'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_support_access_requests_tenant'),
    sa.PrimaryKeyConstraint('tenant_id', 'id')
    )
    op.create_index('ix_support_requests_tenant_decision', 'support_access_requests', ['tenant_id', 'decision'], unique=False)
    op.create_table('support_sessions',
    sa.Column('grant_id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('platform_session_id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('token_hash', mysql.VARCHAR(collation='ascii_bin', length=64), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('expires_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('tenant_id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('updated_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('version', mysql.INTEGER(unsigned=True), nullable=False),
    sa.CheckConstraint("status in ('active','revoked','expired')", name='chk_support_sessions_status'),
    sa.ForeignKeyConstraint(['platform_session_id'], ['platform_sessions.id'], name='fk_support_sessions_platform'),
    sa.ForeignKeyConstraint(['tenant_id', 'grant_id'], ['support_access_grants.tenant_id', 'support_access_grants.id'], name='fk_support_sessions_grant'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_support_sessions_tenant'),
    sa.PrimaryKeyConstraint('tenant_id', 'id'),
    sa.UniqueConstraint('token_hash', name='uq_support_sessions_token')
    )
    op.create_index('ix_support_sessions_grant_status', 'support_sessions', ['grant_id', 'status'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_support_sessions_grant_status', table_name='support_sessions')
    op.drop_table('support_sessions')
    op.drop_index('ix_support_requests_tenant_decision', table_name='support_access_requests')
    op.drop_table('support_access_requests')
    op.drop_index('ix_support_grants_user_expires', table_name='support_access_grants')
    op.drop_table('support_access_grants')
