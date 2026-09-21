"""t02 identity base: G/T 身份表 + 平台种子（DATA-MODEL-SPEC §3.1/§3.2）

Revision ID: 8aac98ab750a
Revises: 91fc1cc2c8c1
Create Date: 2026-09-20 15:44:39.441589
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = '8aac98ab750a'
down_revision: Union[str, None] = '91fc1cc2c8c1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PID = mysql.BINARY(16)
TS = mysql.DATETIME(fsp=6)


def upgrade() -> None:
    # ---- G 表（平台域）----
    op.create_table(
        "tenants",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("description", sa.String(500)),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("expires_at", TS),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_tenants_code"),
        sa.CheckConstraint("status in ('active','suspended','expired','archived')", name="chk_tenants_status"),
    )
    op.create_table(
        "users",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("email_normalized", sa.String(254), nullable=False),
        # 口令哈希是字节级精确串：ascii_bin 保证永不发生大小写不敏感比较（D04，与模型一致）
        sa.Column("password_hash", mysql.VARCHAR(255, collation="ascii_bin"), nullable=False),
        sa.Column("mfa_secret_ref", sa.String(255)),
        sa.Column("disabled", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email_normalized", name="uq_users_email"),
    )
    op.create_index("ix_users_disabled", "users", ["disabled"])
    op.create_table(
        "platform_memberships",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("user_id", PID, nullable=False),
        sa.Column("display_name", sa.String(80), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("authz_version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_platform_memberships_user"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_platform_memberships_user"),
        sa.CheckConstraint("status in ('active','disabled')", name="chk_platform_memberships_status"),
    )
    op.create_table(
        "platform_roles",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(80), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_platform_roles_code"),
    )
    op.create_table(
        "platform_role_permissions",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("role_id", PID, nullable=False),
        sa.Column("permission_code", sa.String(100), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("role_id", "permission_code", name="uq_platform_role_permissions_role_perm"),
        sa.ForeignKeyConstraint(["role_id"], ["platform_roles.id"], name="fk_platform_role_permissions_role"),
    )
    op.create_table(
        "platform_member_roles",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("platform_membership_id", PID, nullable=False),
        sa.Column("role_id", PID, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("platform_membership_id", "role_id", name="uq_platform_member_roles_member_role"),
        sa.ForeignKeyConstraint(["platform_membership_id"], ["platform_memberships.id"], name="fk_platform_member_roles_member"),
        sa.ForeignKeyConstraint(["role_id"], ["platform_roles.id"], name="fk_platform_member_roles_role"),
    )
    op.create_table(
        "platform_sessions",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("platform_membership_id", PID, nullable=False),
        sa.Column("token_hash", mysql.VARCHAR(64, collation="ascii_bin"), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("last_seen_at", TS, nullable=False),
        sa.Column("authz_version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_platform_sessions_token"),
        sa.ForeignKeyConstraint(["platform_membership_id"], ["platform_memberships.id"], name="fk_platform_sessions_member"),
        sa.CheckConstraint("status in ('active','revoked','expired')", name="chk_platform_sessions_status"),
    )
    op.create_index("ix_platform_sessions_status_expires", "platform_sessions", ["status", "expires_at"])
    op.create_table(
        "auth_challenges",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("user_id", PID, nullable=False),
        sa.Column("audience", sa.String(12), nullable=False),
        sa.Column("tenant_id", PID),
        sa.Column("subject_id", PID, nullable=False),
        sa.Column("challenge_hash", mysql.VARCHAR(64, collation="ascii_bin"), nullable=False),
        sa.Column("purpose", sa.String(16), nullable=False),
        sa.Column("pending_secret_ref", sa.String(255)),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("consumed_at", TS),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("challenge_hash", name="uq_auth_challenges_hash"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_auth_challenges_user"),
        sa.CheckConstraint("audience in ('platform','tenant')", name="chk_auth_challenges_audience"),
        sa.CheckConstraint("purpose in ('login','mfa_enrollment')", name="chk_auth_challenges_purpose"),
        sa.CheckConstraint("status in ('pending','consumed','expired','locked')", name="chk_auth_challenges_status"),
    )
    op.create_index("ix_auth_challenges_user_status", "auth_challenges", ["user_id", "status"])
    op.create_index("ix_auth_challenges_expires", "auth_challenges", ["expires_at"])
    op.create_table(
        "password_reset_tokens",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("user_id", PID, nullable=False),
        sa.Column("token_hash", mysql.VARCHAR(64, collation="ascii_bin"), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("consumed_at", TS),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_password_reset_tokens_hash"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_password_reset_tokens_user"),
    )
    op.create_table(
        "permissions",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("description", sa.String(255), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_permissions_code"),
    )
    op.create_table(
        "menus",
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(80), nullable=False),
        sa.Column("parent_code", sa.String(80)),
        sa.Column("route_name", sa.String(100), nullable=False),
        sa.Column("permission_code", sa.String(100)),
        sa.Column("sort", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_menus_code"),
        sa.UniqueConstraint("route_name", name="uq_menus_route"),
    )
    # ---- T 表（复合租户主键 (tenant_id, id)，D07）----
    op.create_table(
        "organizations",
        sa.Column("tenant_id", PID, nullable=False),
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("parent_id", PID),
        # root 组织 parent_id 为 NULL：生成列固化为 '_root_'，闭合“多 NULL 不撞唯一”漏洞（O2）
        sa.Column("parent_key", sa.String(32), sa.Computed("COALESCE(HEX(parent_id), '_root_')", persisted=True), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("tenant_id", "parent_key", "name", name="uq_organizations_parent_name"),
        # 父组织必须与本组织同租户，防跨租户挂载
        sa.ForeignKeyConstraint(["tenant_id", "parent_id"], ["organizations.tenant_id", "organizations.id"], name="fk_organizations_parent"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_organizations_tenant"),
        sa.CheckConstraint("kind in ('department','agency')", name="chk_organizations_kind"),
    )
    op.create_table(
        "memberships",
        sa.Column("tenant_id", PID, nullable=False),
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("user_id", PID, nullable=False),
        sa.Column("login_name", sa.String(80), nullable=False),
        sa.Column("organization_id", PID),
        sa.Column("display_name", sa.String(80), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("authz_version", sa.Integer(), nullable=False),
        sa.Column("contact_phone_ciphertext", sa.String(512)),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_memberships_tenant_user"),
        sa.UniqueConstraint("tenant_id", "login_name", name="uq_memberships_tenant_login"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_memberships_tenant"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_memberships_user"),
        sa.ForeignKeyConstraint(["tenant_id", "organization_id"], ["organizations.tenant_id", "organizations.id"], name="fk_memberships_org"),
        sa.CheckConstraint("status in ('invited','active','disabled','removed')", name="chk_memberships_status"),
    )
    op.create_index("ix_memberships_tenant_status", "memberships", ["tenant_id", "status"])
    op.create_table(
        "tenant_domains",
        sa.Column("tenant_id", PID, nullable=False),
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("host", sa.String(253), nullable=False),
        sa.Column("verification_hash", mysql.VARCHAR(64, collation="ascii_bin")),
        sa.Column("verified_at", TS),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("host", name="uq_tenant_domains_host"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_tenant_domains_tenant"),
    )
    op.create_table(
        "member_invitations",
        sa.Column("tenant_id", PID, nullable=False),
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("login_name", sa.String(80), nullable=False),
        sa.Column("organization_id", PID),
        sa.Column("role_ids_json", sa.String(200), nullable=False),
        sa.Column("token_hash", mysql.VARCHAR(64, collation="ascii_bin"), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("consumed_at", TS),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("token_hash", name="uq_member_invitations_hash"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_member_invitations_tenant"),
    )
    op.create_table(
        "roles",
        sa.Column("tenant_id", PID, nullable=False),
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_roles_tenant_name"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_roles_tenant"),
    )
    op.create_table(
        "role_permissions",
        sa.Column("tenant_id", PID, nullable=False),
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("role_id", PID, nullable=False),
        sa.Column("permission_code", sa.String(100), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("tenant_id", "role_id", "permission_code", name="uq_role_permissions_tenant_role_perm"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_role_permissions_tenant"),
        sa.ForeignKeyConstraint(["tenant_id", "role_id"], ["roles.tenant_id", "roles.id"], name="fk_role_permissions_role"),
    )
    op.create_table(
        "member_roles",
        sa.Column("tenant_id", PID, nullable=False),
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("membership_id", PID, nullable=False),
        sa.Column("role_id", PID, nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("tenant_id", "membership_id", "role_id", name="uq_member_roles_tenant_member_role"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_member_roles_tenant"),
        sa.ForeignKeyConstraint(["tenant_id", "membership_id"], ["memberships.tenant_id", "memberships.id"], name="fk_member_roles_membership"),
        sa.ForeignKeyConstraint(["tenant_id", "role_id"], ["roles.tenant_id", "roles.id"], name="fk_member_roles_role"),
    )
    op.create_table(
        "auth_sessions",
        sa.Column("tenant_id", PID, nullable=False),
        sa.Column("id", PID, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("user_id", PID, nullable=False),
        sa.Column("membership_id", PID, nullable=False),
        sa.Column("token_hash", mysql.VARCHAR(64, collation="ascii_bin"), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("last_seen_at", TS, nullable=False),
        sa.Column("authz_version", sa.Integer(), nullable=False),
        sa.Column("access_mode", sa.String(10), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("token_hash", name="uq_auth_sessions_token"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_auth_sessions_tenant"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_auth_sessions_user"),
        sa.ForeignKeyConstraint(["tenant_id", "membership_id"], ["memberships.tenant_id", "memberships.id"], name="fk_auth_sessions_membership"),
        sa.CheckConstraint("status in ('active','revoked','expired')", name="chk_auth_sessions_status"),
        sa.CheckConstraint("access_mode in ('normal','restricted')", name="chk_auth_sessions_access_mode"),
    )
    op.create_index("ix_auth_sessions_tenant_member_status", "auth_sessions", ["tenant_id", "membership_id", "status"])

    # ---- 种子：权限字典 / 平台角色 / 菜单（虚构合成 ID，仅部署初始化）----
    perms = [
        ("00000000-0000-4000-8000-000000000101", "platform.tenant.create", "P 创建租户"),
        ("00000000-0000-4000-8000-000000000102", "platform.tenant.read", "P 读租户元数据"),
        ("00000000-0000-4000-8000-000000000103", "platform.tenant.update", "P 更新租户"),
        ("00000000-0000-4000-8000-000000000104", "platform.support.request", "P 发起支持申请"),
        ("00000000-0000-4000-8000-000000000105", "platform.audit.read", "P 读平台审计"),
        ("00000000-0000-4000-8000-000000000111", "tenant.read", "M 读本租户元数据"),
        ("00000000-0000-4000-8000-000000000112", "tenant.update", "M 更新本租户元数据"),
        ("00000000-0000-4000-8000-000000000113", "members.read", "M 读成员"),
        ("00000000-0000-4000-8000-000000000114", "members.invite", "M 邀请成员"),
        ("00000000-0000-4000-8000-000000000115", "members.update", "M 更新成员"),
        ("00000000-0000-4000-8000-000000000116", "roles.read", "M 读角色"),
        ("00000000-0000-4000-8000-000000000117", "roles.create", "M 创建角色"),
        ("00000000-0000-4000-8000-000000000118", "roles.update", "M 更新角色"),
        ("00000000-0000-4000-8000-000000000119", "permissions.read", "M 读权限字典"),
        ("00000000-0000-4000-8000-00000000011a", "menus.read", "M 读菜单"),
        ("00000000-0000-4000-8000-00000000011b", "organizations.read", "M 读组织"),
        ("00000000-0000-4000-8000-00000000011c", "organizations.create", "M 创建组织"),
        ("00000000-0000-4000-8000-00000000011d", "organizations.update", "M 更新组织"),
        ("00000000-0000-4000-8000-00000000011e", "domains.read", "M 读租户域名"),
        ("00000000-0000-4000-8000-00000000011f", "resource_grants.create", "M 创建资源授权"),
        ("00000000-0000-4000-8000-000000000120", "resource_grants.delete", "M 撤销资源授权"),
        ("00000000-0000-4000-8000-000000000121", "support.approve", "M 批准支持申请"),
        ("00000000-0000-4000-8000-000000000122", "support.requests.read", "M 读支持申请待办"),
    ]
    for pid, code, desc in perms:
        op.execute(
            f"INSERT INTO permissions (id, created_at, updated_at, version, code, description) "
            f"VALUES (UNHEX(REPLACE('{pid}','-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1, '{code}', '{desc}')"
        )
    op.execute(
        "INSERT INTO platform_roles (id, created_at, updated_at, version, code, name, enabled) "
        "VALUES (UNHEX(REPLACE('00000000-0000-4000-8000-000000000201','-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1, 'platform_admin', '平台管理员', 1)"
    )
    for pid in ("00000000-0000-4000-8000-000000000101", "00000000-0000-4000-8000-000000000102",
                "00000000-0000-4000-8000-000000000103", "00000000-0000-4000-8000-000000000104",
                "00000000-0000-4000-8000-000000000105"):
        op.execute(
            f"INSERT INTO platform_role_permissions (id, created_at, updated_at, version, role_id, permission_code) "
            f"SELECT UNHEX(REPLACE(UUID(),'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1, "
            f"UNHEX(REPLACE('00000000-0000-4000-8000-000000000201','-','')), code FROM permissions WHERE id = UNHEX(REPLACE('{pid}','-',''))"
        )
    menus = [
        ("menu.dashboard", None, "dashboard", "00000000-0000-4000-8000-000000000111", 0),
        ("menu.members", None, "members", "00000000-0000-4000-8000-000000000113", 10),
        ("menu.organizations", None, "organizations", "00000000-0000-4000-8000-00000000011b", 20),
        ("menu.roles", None, "roles", "00000000-0000-4000-8000-000000000116", 30),
    ]
    # 菜单.permission_code 存权限 code 字符串（VARCHAR，非二进制 id），按种子权限 UUID 反查 code
    for code, parent, route, perm, sort in menus:
        op.execute(
            f"INSERT INTO menus (id, created_at, updated_at, version, code, parent_code, route_name, permission_code, sort) "
            f"VALUES (UNHEX(REPLACE(UUID(),'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1, '{code}', {parent or 'NULL'}, '{route}', "
            f"(SELECT p.code FROM permissions p WHERE p.id = UNHEX(REPLACE('{perm}','-',''))), {sort})"
        )


def downgrade() -> None:
    # rev2 是首个业务修订：按反向依赖序全删即完整回滚（后续业务修订须写可逆 DDL，不沿用全删）
    # 逆依赖序删表：先删引用方（会话/授权关系），再删被引用方（成员/角色/租户）
    for t in ("auth_sessions", "member_roles", "role_permissions", "roles", "member_invitations",
              "tenant_domains", "memberships", "organizations", "menus", "permissions",
              "password_reset_tokens", "auth_challenges", "platform_sessions", "platform_member_roles",
              "platform_role_permissions", "platform_roles", "platform_memberships", "users", "tenants"):
        op.drop_table(t)
