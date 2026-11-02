"""F21.01-D notification delivery and attempt tables."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "f2101d4c7a91"
down_revision = "e2101c8f4a2b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notification_deliveries",
        sa.Column("tenant_id", mysql.BINARY(16), nullable=False),
        sa.Column("id", mysql.BINARY(16), nullable=False),
        sa.Column(
            "created_at",
            mysql.DATETIME(fsp=6),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            mysql.DATETIME(fsp=6),
            nullable=False,
        ),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column("recipient_masked", sa.String(length=255), nullable=False),
        sa.Column("template_key", sa.String(length=80), nullable=False),
        sa.Column(
            "payload_ciphertext",
            mysql.VARCHAR(collation="ascii_bin", length=8192),
            nullable=True,
        ),
        sa.Column(
            "payload_expires_at",
            mysql.DATETIME(fsp=6),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "attempt_count",
            mysql.INTEGER(unsigned=True),
            nullable=False,
        ),
        sa.Column(
            "next_attempt_at",
            mysql.DATETIME(fsp=6),
            nullable=True,
        ),
        sa.Column(
            "lease_until",
            mysql.DATETIME(fsp=6),
            nullable=True,
        ),
        sa.Column(
            "lease_generation",
            mysql.INTEGER(unsigned=True),
            nullable=False,
        ),
        sa.Column("provider_id", sa.String(length=255), nullable=True),
        sa.Column("last_error_code", sa.String(length=80), nullable=True),
        sa.Column("retryable", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "kind in ('member_invitation','password_reset')",
            name="chk_notification_deliveries_kind",
        ),
        sa.CheckConstraint(
            "channel in ('email')",
            name="chk_notification_deliveries_channel",
        ),
        sa.CheckConstraint(
            "status in "
            "('pending','processing','retrying','accepted','failed','unknown')",
            name="chk_notification_deliveries_status",
        ),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name="chk_notification_deliveries_attempt_count",
        ),
        sa.CheckConstraint(
            "lease_until is null or status='processing'",
            name="chk_notification_deliveries_lease",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_notification_deliveries_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
    )
    op.create_index(
        "ix_notification_deliveries_tenant_created",
        "notification_deliveries",
        ["tenant_id", "created_at", "id"],
    )
    op.create_index(
        "ix_notification_deliveries_claim",
        "notification_deliveries",
        ["status", "next_attempt_at", "id"],
    )
    op.create_index(
        "ix_notification_deliveries_payload_expiry",
        "notification_deliveries",
        ["payload_expires_at", "id"],
    )

    op.create_table(
        "notification_attempts",
        sa.Column("tenant_id", mysql.BINARY(16), nullable=False),
        sa.Column("id", mysql.BINARY(16), nullable=False),
        sa.Column("notification_id", mysql.BINARY(16), nullable=False),
        sa.Column(
            "attempt_no",
            mysql.INTEGER(unsigned=True),
            nullable=False,
        ),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("provider_id", sa.String(length=255), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("trace_id", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            mysql.DATETIME(fsp=6),
            nullable=False,
        ),
        sa.CheckConstraint(
            "outcome in ('accepted','failed','unknown')",
            name="chk_notification_attempts_outcome",
        ),
        sa.CheckConstraint(
            "attempt_no >= 1",
            name="chk_notification_attempts_number",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "notification_id"],
            ["notification_deliveries.tenant_id", "notification_deliveries.id"],
            name="fk_notification_attempts_delivery",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "notification_id",
            "attempt_no",
            name="uq_notification_attempts_number",
        ),
    )
    op.create_index(
        "ix_notification_attempts_tenant_notification",
        "notification_attempts",
        ["tenant_id", "notification_id", "created_at", "id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_notification_attempts_tenant_notification",
        table_name="notification_attempts",
    )
    op.drop_table("notification_attempts")
    op.drop_index(
        "ix_notification_deliveries_payload_expiry",
        table_name="notification_deliveries",
    )
    op.drop_index(
        "ix_notification_deliveries_claim",
        table_name="notification_deliveries",
    )
    op.drop_index(
        "ix_notification_deliveries_tenant_created",
        table_name="notification_deliveries",
    )
    op.drop_table("notification_deliveries")
