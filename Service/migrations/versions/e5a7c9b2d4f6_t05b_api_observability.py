"""t05b_api_observability

Revision ID: e5a7c9b2d4f6
Revises: d4f6a8b1c3e5
Create Date: 2026-10-23
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e5a7c9b2d4f6"
down_revision: str | None = "d4f6a8b1c3e5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """T05-B：API 请求观测权限、菜单和租户时间索引。"""

    op.create_index(
        "ix_api_requests_tenant_actor_created",
        "api_requests",
        ["tenant_id", "actor_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_api_requests_tenant_route_created",
        "api_requests",
        ["tenant_id", "route", "created_at"],
        unique=False,
    )

    permission_rows = (
        (
            "00000000-0000-4000-8000-00000000013e",
            "api_requests.read",
            "M 读取 API 调用记录",
        ),
        (
            "00000000-0000-4000-8000-00000000013f",
            "api_usage.read",
            "M 读取 API 请求观测指标",
        ),
    )
    for permission_id, code, description in permission_rows:
        op.execute(
            "INSERT INTO permissions "
            "(id,created_at,updated_at,version,code,description) VALUES "
            f"(UNHEX(REPLACE('{permission_id}','-','')),UTC_TIMESTAMP(6),"
            f"UTC_TIMESTAMP(6),1,'{code}','{description}')"
        )
    op.execute(
        "INSERT INTO menus "
        "(id,created_at,updated_at,version,code,parent_code,route_name,permission_code,sort) "
        "VALUES (UNHEX(REPLACE('00000000-0000-4000-8000-000000000140','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'menu.api-requests',NULL,'api-requests',"
        "'api_requests.read',71)"
    )


def downgrade() -> None:
    op.execute("DELETE FROM menus WHERE code = 'menu.api-requests'")
    # 请求观测能力撤销时一并清理角色授权，避免目录与有效权限不一致。
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code IN "
        "('api_requests.read','api_usage.read')"
    )
    op.execute(
        "DELETE FROM permissions WHERE code IN "
        "('api_requests.read','api_usage.read')"
    )
    op.drop_index(
        "ix_api_requests_tenant_route_created",
        table_name="api_requests",
    )
    op.drop_index(
        "ix_api_requests_tenant_actor_created",
        table_name="api_requests",
    )
