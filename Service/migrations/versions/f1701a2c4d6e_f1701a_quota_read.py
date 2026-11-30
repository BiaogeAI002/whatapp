"""F17.01-A quota read permission seed.

只新增租户权限 `usage.read`：不建菜单、不写角色授权、不改配额表结构；
首次授予走 REV-014 受控部署 bootstrap。
"""

from collections.abc import Sequence

from alembic import op

revision: str = "f1701a2c4d6e"
down_revision: str | None = "b8e1f2a3c4d5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "INSERT INTO permissions "
        "(id,created_at,updated_at,version,code,description) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000261','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
        "'usage.read','M 读取本租户配额快照')"
    )


def downgrade() -> None:
    op.execute("DELETE FROM role_permissions WHERE permission_code='usage.read'")
    op.execute("DELETE FROM permissions WHERE code='usage.read'")
