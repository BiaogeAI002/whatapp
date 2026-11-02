"""F21.01-D notification permissions and menu."""

from alembic import op

revision = "f2101d5e8b02"
down_revision = "f2101d4c7a91"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "INSERT INTO permissions "
        "(id,created_at,updated_at,version,code,description) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-00000000019a','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
        "'notifications.read','M 读取本租户通知记录'),"
        "(UNHEX(REPLACE('00000000-0000-4000-8000-00000000019b','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
        "'notifications.retry','M 重试明确失败的通知')"
    )
    op.execute(
        "INSERT INTO menus "
        "(id,created_at,updated_at,version,code,parent_code,route_name,"
        "permission_code,sort) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-00000000019c','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'menu.notification-logs',NULL,"
        "'notification-logs','notifications.read',72)"
    )


def downgrade() -> None:
    op.execute("DELETE FROM menus WHERE code='menu.notification-logs'")
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code IN "
        "('notifications.read','notifications.retry')"
    )
    op.execute(
        "DELETE FROM permissions WHERE code IN "
        "('notifications.read','notifications.retry')"
    )
