"""f21.03a privacy request review core

Revision ID: c8d3e0f2a501
Revises: b7c2d9e3f104
Create Date: 2026-10-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

from app.core.db_types import UUIDBinary

revision: str = "c8d3e0f2a501"
down_revision: str | None = "b7c2d9e3f104"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create reviewed privacy requests and seed their permissions."""

    op.create_table(
        "privacy_requests",
        sa.Column("subject_type", sa.String(length=16), nullable=False),
        sa.Column("subject_id", UUIDBinary(), nullable=False),
        sa.Column("action", sa.String(length=8), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column(
            "decision",
            sa.String(length=12),
            nullable=False,
        ),
        sa.Column("requested_by", UUIDBinary(), nullable=False),
        sa.Column("job_id", UUIDBinary()),
        sa.Column("decided_by", UUIDBinary()),
        sa.Column("decided_at", mysql.DATETIME(fsp=6)),
        sa.Column("decision_reason", sa.String(length=500)),
        sa.Column("tenant_id", UUIDBinary(), primary_key=True),
        sa.Column("id", UUIDBinary(), primary_key=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "subject_type in ('contact','visitor','site_identity')",
            name="chk_privacy_requests_subject_type",
        ),
        sa.CheckConstraint(
            "action in ('export','erase')",
            name="chk_privacy_requests_action",
        ),
        sa.CheckConstraint(
            "decision in ('pending','approved','rejected')",
            name="chk_privacy_requests_decision",
        ),
        sa.CheckConstraint(
            "(decision='pending' AND decided_by IS NULL AND decided_at IS NULL "
            "AND job_id IS NULL) OR "
            "(decision='approved' AND decided_by IS NOT NULL AND decided_at IS NOT NULL "
            "AND job_id IS NOT NULL AND decision_reason IS NULL) OR "
            "(decision='rejected' AND decided_by IS NOT NULL AND decided_at IS NOT NULL "
            "AND job_id IS NULL AND decision_reason IS NOT NULL)",
            name="chk_privacy_requests_decision_shape",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "requested_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_privacy_requests_requested_by",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "decided_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_privacy_requests_decided_by",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_privacy_requests_job",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_privacy_requests_tenant",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "job_id",
            name="uq_privacy_requests_tenant_job",
        ),
    )
    op.create_index(
        "ix_privacy_requests_tenant_created",
        "privacy_requests",
        ["tenant_id", "created_at", "id"],
    )
    op.create_index(
        "ix_privacy_requests_tenant_decision_created",
        "privacy_requests",
        ["tenant_id", "decision", "created_at", "id"],
    )
    op.execute(
        "INSERT INTO permissions "
        "(id,created_at,updated_at,version,code,description) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000197','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
        "'privacy.review','M 读取隐私请求'),"
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000198','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
        "'privacy.approve','M 批准或驳回隐私请求')"
    )
    op.execute(
        "INSERT INTO menus "
        "(id,created_at,updated_at,version,code,parent_code,route_name,"
        "permission_code,sort) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000199','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'menu.privacy',NULL,"
        "'privacy','privacy.review',93)"
    )


def downgrade() -> None:
    """Remove privacy menu, permissions and request rows."""

    op.execute("DELETE FROM role_permissions WHERE permission_code LIKE 'privacy.%'")
    op.execute("DELETE FROM menus WHERE code='menu.privacy'")
    op.execute("DELETE FROM permissions WHERE code LIKE 'privacy.%'")
    op.drop_table("privacy_requests")
