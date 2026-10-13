"""append-only tenant and platform audit logs"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql
import app.core.db_types  # noqa: F401
revision: str = "20261012audit"
down_revision: Union[str, None] = "1d2c12068b6a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    op.create_table("audit_logs",
        sa.Column("tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("actor_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("actor_type", sa.String(length=16), nullable=False),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("resource_type", sa.String(length=40), nullable=False),
        sa.Column("resource_id", app.core.db_types.UUIDBinary(length=16)),
        sa.Column("result", sa.String(length=8), nullable=False),
        sa.Column("trace_id", sa.String(length=64), nullable=False),
        sa.Column("redacted_diff", sa.JSON()),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint("actor_type in ('member','api_key','system')", name="chk_audit_logs_actor_type"),
        sa.CheckConstraint("result in ('success','failure')", name="chk_audit_logs_result"),
        sa.ForeignKeyConstraint(["tenant_id", "actor_id"], ["memberships.tenant_id", "memberships.id"], name="fk_audit_logs_actor"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_audit_logs_tenant"),
        sa.PrimaryKeyConstraint("tenant_id", "id"))
    op.create_index("ix_audit_logs_tenant_created", "audit_logs", ["tenant_id", "created_at", "id"])
    op.create_index("ix_audit_logs_tenant_actor_created", "audit_logs", ["tenant_id", "actor_id", "created_at", "id"])
    op.create_index("ix_audit_logs_tenant_resource_created", "audit_logs", ["tenant_id", "resource_type", "resource_id", "created_at", "id"])
    op.create_table("platform_audit_logs",
        sa.Column("actor_id", app.core.db_types.UUIDBinary(length=16)),
        sa.Column("actor_type", sa.String(length=20), nullable=False),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("target_tenant_id", app.core.db_types.UUIDBinary(length=16)),
        sa.Column("resource_type", sa.String(length=40), nullable=False),
        sa.Column("resource_id", app.core.db_types.UUIDBinary(length=16)),
        sa.Column("result", sa.String(length=8), nullable=False),
        sa.Column("trace_id", sa.String(length=64), nullable=False),
        sa.Column("redacted_metadata", sa.JSON(), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint("actor_type in ('platform_member','system')", name="chk_platform_audit_logs_actor_type"),
        sa.CheckConstraint("result in ('success','failure')", name="chk_platform_audit_logs_result"),
        sa.ForeignKeyConstraint(["actor_id"], ["platform_memberships.id"], name="fk_platform_audit_logs_actor"),
        sa.ForeignKeyConstraint(["target_tenant_id"], ["tenants.id"], name="fk_platform_audit_logs_target_tenant"),
        sa.PrimaryKeyConstraint("id"))
    op.create_index("ix_platform_audit_logs_created", "platform_audit_logs", ["created_at", "id"])
    op.create_index("ix_platform_audit_logs_actor_created", "platform_audit_logs", ["actor_id", "created_at", "id"])
    op.create_index("ix_platform_audit_logs_target_tenant_created", "platform_audit_logs", ["target_tenant_id", "created_at", "id"])

def downgrade() -> None:
    op.drop_index("ix_platform_audit_logs_target_tenant_created", table_name="platform_audit_logs")
    op.drop_index("ix_platform_audit_logs_actor_created", table_name="platform_audit_logs")
    op.drop_index("ix_platform_audit_logs_created", table_name="platform_audit_logs")
    op.drop_table("platform_audit_logs")
    op.drop_index("ix_audit_logs_tenant_resource_created", table_name="audit_logs")
    op.drop_index("ix_audit_logs_tenant_actor_created", table_name="audit_logs")
    op.drop_index("ix_audit_logs_tenant_created", table_name="audit_logs")
    op.drop_table("audit_logs")
