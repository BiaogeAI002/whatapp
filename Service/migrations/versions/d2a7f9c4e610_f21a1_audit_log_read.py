"""f21_01a_audit_log_read

Revision ID: d2a7f9c4e610
Revises: b5e8f0d2c361
Create Date: 2026-10-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = "d2a7f9c4e610"
down_revision: str | None = "b5e8f0d2c361"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the tenant audit permission, menu and filtered-query index."""

    op.create_index(
        "ix_audit_logs_tenant_action_created",
        "audit_logs",
        ["tenant_id", "action", "created_at", "id"],
    )
    op.execute(
        "INSERT INTO permissions "
        "(id,created_at,updated_at,version,code,description) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000191','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
        "'audit.read','M 读取本租户审计日志')"
    )
    op.execute(
        "INSERT INTO menus "
        "(id,created_at,updated_at,version,code,parent_code,route_name,"
        "permission_code,sort) "
        "VALUES ("
        "UNHEX(REPLACE('00000000-0000-4000-8000-000000000192','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'menu.audit-logs',NULL,"
        "'audit-logs','audit.read',70)"
    )


def downgrade() -> None:
    """Remove grants, menu and permission before dropping the query index."""

    op.execute("DELETE FROM menus WHERE code = 'menu.audit-logs'")
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code = 'audit.read'"
    )
    op.execute("DELETE FROM permissions WHERE code = 'audit.read'")
    op.drop_index(
        "ix_audit_logs_tenant_action_created",
        table_name="audit_logs",
    )
