"""F21.02 manual unknown message reconciliation records and permission."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

import app.core.db_types

revision: str = "c9e2f4a7b615"
down_revision: str | Sequence[str] | None = "f21_01e_runtime_logs_read"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "message_reconciliation_records",
        sa.Column("tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("message_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column(
            "actor_membership_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=False,
        ),
        sa.Column("target_status", sa.String(length=16), nullable=False),
        sa.Column("evidence_kind", sa.String(length=32), nullable=False),
        sa.Column("evidence_ref", sa.String(length=255), nullable=False),
        sa.Column("observed_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column(
            "request_hash",
            mysql.VARCHAR(length=64, charset="ascii", collation="ascii_bin"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "target_status in ('accepted','delivered','read','failed')",
            name="chk_message_reconciliation_records_target",
        ),
        sa.CheckConstraint(
            "evidence_kind in ('provider_export','support_ticket')",
            name="chk_message_reconciliation_records_evidence",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "actor_membership_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_message_reconciliation_records_actor",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_message_reconciliation_records_message",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_message_reconciliation_records_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "message_id",
            name="uq_message_reconciliation_records_message",
        ),
    )
    op.execute(
        "INSERT INTO permissions "
        "(id,created_at,updated_at,version,code,description) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000260','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
        "'messages.reconcile','M 使用可信人工证据对账 unknown 消息')"
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM role_permissions "
        "WHERE permission_code = 'messages.reconcile'"
    )
    op.execute("DELETE FROM permissions WHERE code = 'messages.reconcile'")
    op.drop_table("message_reconciliation_records")
