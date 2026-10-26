"""t05a_api_keys

Revision ID: d4f6a8b1c3e5
Revises: c3e5f7a9b2d4
Create Date: 2026-10-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

import app.core.db_types

revision: str = "d4f6a8b1c3e5"
down_revision: str | None = "c3e5f7a9b2d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """T05-A：API key、持久幂等与最小 K 请求记录。"""

    op.create_table(
        "api_keys",
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column(
            "prefix",
            mysql.VARCHAR(length=20, collation="ascii_bin"),
            nullable=False,
        ),
        sa.Column(
            "secret_hash",
            mysql.VARCHAR(length=64, collation="ascii_bin"),
            nullable=False,
        ),
        sa.Column("scopes", sa.JSON(), nullable=False),
        sa.Column("resource_scope", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("created_by", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "status in ('active','revoked','expired')",
            name="chk_api_keys_status",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_api_keys_created_by",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_api_keys_tenant"),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("prefix", name="uq_api_keys_prefix"),
    )
    op.create_index(
        "ix_api_keys_tenant_status",
        "api_keys",
        ["tenant_id", "status"],
        unique=False,
    )

    op.create_table(
        "idempotency_records",
        sa.Column("actor_type", sa.String(length=12), nullable=False),
        sa.Column("actor_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("operation", sa.String(length=100), nullable=False),
        sa.Column("key", sa.String(length=128), nullable=False),
        sa.Column(
            "request_hash",
            mysql.VARCHAR(length=64, collation="ascii_bin"),
            nullable=False,
        ),
        sa.Column("resource_id", app.core.db_types.UUIDBinary(length=16), nullable=True),
        sa.Column("http_status", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "actor_type in ('member','api_key','visitor_tab')",
            name="chk_idempotency_records_actor_type",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_idempotency_records_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "actor_type",
            "actor_id",
            "operation",
            "key",
            name="uq_idempotency_records_scope",
        ),
    )
    op.create_index(
        "ix_idempotency_records_expires",
        "idempotency_records",
        ["tenant_id", "expires_at"],
        unique=False,
    )

    op.create_table(
        "api_requests",
        sa.Column("api_key_id", app.core.db_types.UUIDBinary(length=16), nullable=True),
        sa.Column("actor_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("route", sa.String(length=255), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=False),
        sa.Column("status_code", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("duration_ms", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column(
            "trace_id",
            mysql.VARCHAR(length=64, collation="ascii_bin"),
            nullable=False,
        ),
        sa.Column("tenant_id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("id", app.core.db_types.UUIDBinary(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("version", mysql.INTEGER(unsigned=True), nullable=False),
        sa.CheckConstraint(
            "status_code between 100 and 599",
            name="chk_api_requests_status_code",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "api_key_id"],
            ["api_keys.tenant_id", "api_keys.id"],
            name="fk_api_requests_api_key",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_api_requests_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
    )
    op.create_index(
        "ix_api_requests_tenant_created",
        "api_requests",
        ["tenant_id", "created_at", "id"],
        unique=False,
    )
    op.create_index(
        "ix_api_requests_tenant_key_created",
        "api_requests",
        ["tenant_id", "api_key_id", "created_at"],
        unique=False,
    )

    permission_rows = (
        ("00000000-0000-4000-8000-000000000139", "api_keys.read", "M 读取 API 密钥"),
        ("00000000-0000-4000-8000-00000000013a", "api_keys.create", "M 创建 API 密钥"),
        ("00000000-0000-4000-8000-00000000013b", "api_keys.rotate", "M 轮换 API 密钥"),
        ("00000000-0000-4000-8000-00000000013c", "api_keys.revoke", "M 撤销 API 密钥"),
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
        "VALUES (UNHEX(REPLACE('00000000-0000-4000-8000-00000000013d','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'menu.api-keys',NULL,'api-keys',"
        "'api_keys.read',70)"
    )


def downgrade() -> None:
    op.execute("DELETE FROM menus WHERE code = 'menu.api-keys'")
    # API key 管理能力撤销时一并清理角色授权，避免孤立权限仍参与鉴权。
    op.execute(
        "DELETE FROM role_permissions WHERE permission_code IN "
        "('api_keys.read','api_keys.create','api_keys.rotate','api_keys.revoke')"
    )
    op.execute(
        "DELETE FROM permissions WHERE code IN "
        "('api_keys.read','api_keys.create','api_keys.rotate','api_keys.revoke')"
    )
    op.drop_table("api_requests")
    op.drop_table("idempotency_records")
    op.drop_table("api_keys")
