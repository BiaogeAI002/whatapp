"""resource_grants_job_runs

Revision ID: e8c94ded1db7
Revises: 9a5b6d3019aa
Create Date: 2026-09-22 23:27:33.311474
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

import app.core.db_types  # noqa: F401  使 autogenerate 渲染的 app.core.db_types.UUIDBinary 可解析

revision: str = 'e8c94ded1db7'
down_revision: Union[str, None] = '9a5b6d3019aa'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('job_runs',
    sa.Column('kind', sa.String(length=80), nullable=False),
    sa.Column('resource_type', sa.String(length=40), nullable=False),
    sa.Column('resource_id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('initiator_type', sa.String(length=12), nullable=False),
    sa.Column('initiator_id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('expected_resource_version', mysql.INTEGER(unsigned=True), nullable=False),
    sa.Column('result_resource_type', sa.String(length=40), nullable=True),
    sa.Column('result_resource_id', app.core.db_types.UUIDBinary(length=16), nullable=True),
    sa.Column('processed', mysql.INTEGER(unsigned=True), nullable=False),
    sa.Column('succeeded', mysql.INTEGER(unsigned=True), nullable=False),
    sa.Column('failed', mysql.INTEGER(unsigned=True), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('attempt', mysql.INTEGER(unsigned=True), nullable=False),
    sa.Column('lease_until', mysql.DATETIME(fsp=6), nullable=True),
    sa.Column('lease_generation', mysql.INTEGER(unsigned=True), nullable=False),
    sa.Column('next_retry_at', mysql.DATETIME(fsp=6), nullable=True),
    sa.Column('error_code', sa.String(length=80), nullable=True),
    sa.Column('tenant_id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('updated_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('version', mysql.INTEGER(unsigned=True), nullable=False),
    sa.CheckConstraint("initiator_type in ('member','api_key','system')", name='chk_job_runs_initiator'),
    sa.CheckConstraint("status in ('pending','running','retrying','succeeded','failed','cancelled')", name='chk_job_runs_status'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_job_runs_tenant'),
    sa.PrimaryKeyConstraint('tenant_id', 'id')
    )
    op.create_index('ix_job_runs_tenant_status_retry', 'job_runs', ['tenant_id', 'status', 'next_retry_at'], unique=False)
    op.create_table('resource_grants',
    sa.Column('subject_type', sa.String(length=11), nullable=False),
    sa.Column('subject_id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('resource_type', sa.String(length=40), nullable=False),
    sa.Column('resource_id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('actions', sa.JSON(), nullable=False),
    sa.Column('expires_at', mysql.DATETIME(fsp=6), nullable=True),
    sa.Column('tenant_id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('id', app.core.db_types.UUIDBinary(length=16), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('updated_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('version', mysql.INTEGER(unsigned=True), nullable=False),
    sa.CheckConstraint("subject_type in ('member','organization')", name='chk_resource_grants_subject'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name='fk_resource_grants_tenant'),
    sa.PrimaryKeyConstraint('tenant_id', 'id')
    )
    op.create_index('ix_resource_grants_resource', 'resource_grants', ['tenant_id', 'resource_type', 'resource_id'], unique=False)
    op.create_index('ix_resource_grants_subject', 'resource_grants', ['tenant_id', 'subject_type', 'subject_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_resource_grants_subject', table_name='resource_grants')
    op.drop_index('ix_resource_grants_resource', table_name='resource_grants')
    op.drop_table('resource_grants')
    op.drop_index('ix_job_runs_tenant_status_retry', table_name='job_runs')
    op.drop_table('job_runs')
