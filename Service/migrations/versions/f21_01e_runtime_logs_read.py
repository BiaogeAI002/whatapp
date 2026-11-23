"""F21.01-E runtime log read permission."""

from collections.abc import Sequence

from alembic import op

revision: str = "f21_01e_runtime_logs_read"
down_revision: str | None = "b8f3d1a6c942"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "INSERT INTO permissions "
        "(id,created_at,updated_at,version,code,description) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-0000000001f0','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
        "'platform.runtime_logs.read','P 读取运行日志安全摘要')"
    )
    op.execute(
        "INSERT INTO platform_role_permissions "
        "(id,created_at,updated_at,version,role_id,permission_code) "
        "SELECT UNHEX(REPLACE(UUID(),'-','')),UTC_TIMESTAMP(6),"
        "UTC_TIMESTAMP(6),1,pr.id,'platform.runtime_logs.read' "
        "FROM platform_roles pr WHERE pr.code='platform_admin'"
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM platform_role_permissions "
        "WHERE permission_code='platform.runtime_logs.read'"
    )
    op.execute("DELETE FROM permissions WHERE code='platform.runtime_logs.read'")
