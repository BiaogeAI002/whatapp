"""F21.01-C platform audit action query index."""

from alembic import op

revision = "e2101c8f4a2b"
down_revision = "b7e2c4d6f8a1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_platform_audit_logs_action_created",
        "platform_audit_logs",
        ["action", "created_at", "id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_platform_audit_logs_action_created",
        table_name="platform_audit_logs",
    )
