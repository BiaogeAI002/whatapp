"""t04b_outbound_text

Revision ID: c3e5f7a9b2d4
Revises: b2d4e6f8a1c3
Create Date: 2026-10-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

import app.core.db_types

revision: str = "c3e5f7a9b2d4"
down_revision: str | None = "b2d4e6f8a1c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """T04-B：持久出站意图、策略检查、投递尝试、回执和最小额度原语。"""

    op.add_column(
        "messages",
        sa.Column(
            "client_message_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=True,
        ),
    )
    op.add_column("messages", sa.Column("purpose", sa.String(length=16), nullable=True))
    op.add_column(
        "messages",
        sa.Column("initiator_type", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column(
            "initiator_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=True,
        ),
    )
    op.add_column(
        "messages",
        sa.Column("business_basis_type", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column(
            "business_basis_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=True,
        ),
    )
    op.add_column(
        "messages",
        sa.Column("policy_version", sa.String(length=40), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column(
            "recipient_snapshot_ciphertext",
            mysql.TEXT(length=2048),
            nullable=True,
        ),
    )
    op.add_column(
        "messages",
        sa.Column(
            "intent_hash",
            mysql.VARCHAR(length=64, collation="ascii_bin"),
            nullable=True,
        ),
    )
    op.add_column(
        "messages",
        sa.Column(
            "dispatch_generation",
            mysql.INTEGER(unsigned=True),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "messages",
        sa.Column("next_attempt_at", mysql.DATETIME(fsp=6), nullable=True),
    )
    op.create_unique_constraint(
        "uq_messages_outbound_client_id",
        "messages",
        [
            "tenant_id",
            "initiator_type",
            "initiator_id",
            "client_message_id",
        ],
    )
    op.create_check_constraint(
        "chk_messages_outbound_intent",
        "messages",
        "("
        "direction = 'inbound' AND purpose IS NULL AND initiator_type IS NULL "
        "AND initiator_id IS NULL AND client_message_id IS NULL"
        ") OR ("
        "direction = 'outbound' AND purpose IS NOT NULL "
        "AND initiator_type IS NOT NULL AND initiator_id IS NOT NULL "
        "AND business_basis_type IS NOT NULL AND business_basis_id IS NOT NULL "
        "AND policy_version IS NOT NULL "
        "AND recipient_snapshot_ciphertext IS NOT NULL "
        "AND intent_hash IS NOT NULL AND client_message_id IS NOT NULL "
        "AND status IS NOT NULL"
        ")",
    )
    op.create_check_constraint(
        "chk_messages_dispatch_generation",
        "messages",
        "dispatch_generation >= 0",
    )
    op.create_index(
        "ix_messages_outbound_queue",
        "messages",
        [
            "tenant_id",
            "direction",
            "status",
            "next_attempt_at",
            "occurred_at",
        ],
        unique=False,
    )

    op.create_table(
        "message_policy_checks",
        sa.Column("message_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("attempt_number", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("checked_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column(
            "initiator_authz_version",
            mysql.INTEGER(unsigned=True),
            nullable=False,
        ),
        sa.Column("policy_version", sa.String(length=40), nullable=False),
        sa.Column(
            "business_basis_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=False,
        ),
        sa.Column(
            "consent_event_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=True,
        ),
        sa.Column("decision", sa.String(length=8), nullable=False),
        sa.Column("reason_code", sa.String(length=80), nullable=False),
        sa.Column("tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "decision in ('allow','deny')",
            name="chk_message_policy_checks_decision",
        ),
        sa.CheckConstraint(
            "attempt_number >= 1",
            name="chk_message_policy_checks_attempt_positive",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_message_policy_checks_message",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_message_policy_checks_tenant"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "message_id",
            "attempt_number",
            name="uq_message_policy_checks_attempt",
        ),
    )

    op.create_table(
        "delivery_attempts",
        sa.Column("message_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("attempt", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column(
            "dispatch_generation",
            mysql.INTEGER(unsigned=True),
            nullable=False,
        ),
        sa.Column("outcome", sa.String(length=16), nullable=True),
        sa.Column("rejection_retryable", sa.Boolean(), nullable=False),
        sa.Column("external_id", sa.String(length=255), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("next_retry_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("started_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("finished_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "attempt >= 1",
            name="chk_delivery_attempts_attempt_positive",
        ),
        sa.CheckConstraint(
            "dispatch_generation >= 1",
            name="chk_delivery_attempts_generation_positive",
        ),
        sa.CheckConstraint(
            "outcome IS NULL OR outcome in ('accepted','rejected','unknown')",
            name="chk_delivery_attempts_outcome",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_delivery_attempts_message",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_delivery_attempts_tenant"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "message_id",
            "attempt",
            name="uq_delivery_attempts_message_attempt",
        ),
    )

    op.create_table(
        "message_receipts",
        sa.Column(
            "connection_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=False,
        ),
        sa.Column(
            "message_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=True,
        ),
        sa.Column("provider_event_id", sa.String(length=64), nullable=False),
        sa.Column("external_message_id", sa.String(length=255), nullable=False),
        sa.Column("correlation_ref", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("occurred_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("matched_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "status in ('accepted','delivered','read','failed')",
            name="chk_message_receipts_status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["business_connections.tenant_id", "business_connections.id"],
            name="fk_message_receipts_connection",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_message_receipts_message",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_message_receipts_tenant"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "connection_id",
            "provider_event_id",
            name="uq_message_receipts_provider_event",
        ),
    )
    op.create_index(
        "ix_message_receipts_external",
        "message_receipts",
        ["tenant_id", "connection_id", "external_message_id"],
        unique=False,
    )

    op.create_table(
        "quota_buckets",
        sa.Column("metric", sa.String(length=40), nullable=False),
        sa.Column("period_start", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("limit", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("reserved", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("consumed", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint("`limit` >= 0", name="chk_quota_buckets_limit_nonnegative"),
        sa.CheckConstraint(
            "reserved >= 0",
            name="chk_quota_buckets_reserved_nonnegative",
        ),
        sa.CheckConstraint(
            "consumed >= 0",
            name="chk_quota_buckets_consumed_nonnegative",
        ),
        sa.CheckConstraint(
            "reserved + consumed <= `limit`",
            name="chk_quota_buckets_not_over_limit",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_quota_buckets_tenant"),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "metric",
            "period_start",
            name="uq_quota_buckets_tenant_metric_period",
        ),
    )

    op.create_table(
        "quota_reservations",
        sa.Column("metric", sa.String(length=40), nullable=False),
        sa.Column("units", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column(
            "operation_id",
            app.core.db_types.UUIDBinary(length=16),
            nullable=False,
        ),
        sa.Column("period_start", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint("units > 0", name="chk_quota_reservations_units_positive"),
        sa.CheckConstraint(
            "status in ('reserved','consumed','released','reconciliation_required')",
            name="chk_quota_reservations_status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "metric", "period_start"],
            [
                "quota_buckets.tenant_id",
                "quota_buckets.metric",
                "quota_buckets.period_start",
            ],
            name="fk_quota_reservations_bucket",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_quota_reservations_tenant"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "metric",
            "operation_id",
            name="uq_quota_reservations_operation",
        ),
    )

    op.execute(
        "INSERT INTO permissions "
        "(id,created_at,updated_at,version,code,description) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000138','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'messages.send','M 发送会话消息')"
    )


def downgrade() -> None:
    """回滚 F06.02A 出站结构与权限；保留 F06.01 入站数据。"""

    # 发送结构撤销后同步撤销角色发送权，避免会话继续暴露无实现的动作。
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code = 'messages.send'"
    )
    op.execute("DELETE FROM permissions WHERE code = 'messages.send'")
    op.drop_table("quota_reservations")
    op.drop_table("quota_buckets")
    op.drop_index("ix_message_receipts_external", table_name="message_receipts")
    op.drop_table("message_receipts")
    op.drop_table("delivery_attempts")
    op.drop_table("message_policy_checks")
    op.drop_index("ix_messages_outbound_queue", table_name="messages")
    op.drop_constraint(
        "chk_messages_dispatch_generation",
        "messages",
        type_="check",
    )
    op.drop_constraint(
        "chk_messages_outbound_intent",
        "messages",
        type_="check",
    )
    op.drop_constraint(
        "uq_messages_outbound_client_id",
        "messages",
        type_="unique",
    )
    for column_name in (
        "next_attempt_at",
        "dispatch_generation",
        "intent_hash",
        "recipient_snapshot_ciphertext",
        "policy_version",
        "business_basis_id",
        "business_basis_type",
        "initiator_id",
        "initiator_type",
        "purpose",
        "client_message_id",
    ):
        op.drop_column("messages", column_name)
