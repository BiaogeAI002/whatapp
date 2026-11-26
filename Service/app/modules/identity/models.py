"""身份与租户表模型（P1）：结构以 DATA-MODEL-SPEC §3.1/§3.2/§3.4 为准。G=平台域，T=租户域。"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Computed,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.dialects.mysql import TINYINT as MySQLTinyInteger
from sqlalchemy.dialects.mysql import VARCHAR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import UUIDBinary
from app.db import Base


def _utcnow() -> datetime:
    """库内统一存 UTC 无时区时间（DATA-MODEL-SPEC D02）。"""
    return datetime.now(UTC).replace(tzinfo=None)


def _new_id() -> str:
    return str(uuid.uuid4())


# 可变实体公共列：id/created_at/updated_at/version
class IDMixin:
    id: Mapped[str] = mapped_column(UUIDBinary(), primary_key=True, default=_new_id)
    created_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6), nullable=False, default=_utcnow, onupdate=_utcnow
    )
    version: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False, default=1)


# 租户业务表公共列：tenant_id 进复合主键（D07），tenant_id 永不入公开 DTO。
# 声明表类时本 Mixin 必须排在 IDMixin 之前，复合主键列序才会是 (tenant_id, id)
# 编译 DDL 里 Mixin 列统一追加在本表业务列之后（id 靠后），属预期行为，迁移核对列勿假设模型书写序
class TenantIDMixin:
    tenant_id: Mapped[str] = mapped_column(UUIDBinary(), primary_key=True)


class Tenant(Base, IDMixin):
    """租户（G）：企业租户主体；归档不级联删业务。"""

    __tablename__ = "tenants"
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="active")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        UniqueConstraint("code", name="uq_tenants_code"),
        # G6-T1：字节精确，拒绝大小写/空白/NUL 变体。
        CheckConstraint(
            "CAST(status AS BINARY) IN (CAST('active' AS BINARY), "
            "CAST('suspended' AS BINARY), CAST('expired' AS BINARY), "
            "CAST('archived' AS BINARY))",
            name="chk_tenants_status",
        ),
    )


class User(Base, IDMixin):
    """用户（G）：仅身份凭据；email 规范化后小写存储，无隐式平台/租户权限。"""

    __tablename__ = "users"
    email_normalized: Mapped[str] = mapped_column(String(254), nullable=False)
    # 口令哈希是字节级精确串，只在应用侧校验；ascii_bin 保证永不发生大小写不敏感比较
    password_hash: Mapped[str] = mapped_column(VARCHAR(255, collation="ascii_bin"), nullable=False)
    mfa_secret_ref: Mapped[str | None] = mapped_column(
        VARCHAR(255, collation="ascii_bin")
    )
    disabled: Mapped[bool] = mapped_column(nullable=False, default=False)
    __table_args__ = (
        UniqueConstraint("email_normalized", name="uq_users_email"),
        Index("ix_users_disabled", "disabled"),
    )


class PlatformMembership(Base, IDMixin):
    """平台成员（G）：只有显式平台角色才能调 P 接口；停用撤销其 P 与 S 会话。"""

    __tablename__ = "platform_memberships"
    user_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("users.id", name="fk_platform_memberships_user"), nullable=False
    )
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="active")
    authz_version: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True), nullable=False, default=1
    )
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_platform_memberships_user"),
        # G6-3c：字节精确，拒绝大小写变体（ai_ci 会放过；NO PAD 下尾空格本来就不等）。
        CheckConstraint(
            "CAST(status AS BINARY) IN "
            "(CAST('active' AS BINARY), CAST('disabled' AS BINARY))",
            name="chk_platform_memberships_status",
        ),
    )


class PlatformRole(Base, IDMixin):
    """平台角色（G）：部署初始化批准集合，运行时不开放自建。"""

    __tablename__ = "platform_roles"
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    enabled: Mapped[bool] = mapped_column(nullable=False, default=True)
    __table_args__ = (UniqueConstraint("code", name="uq_platform_roles_code"),)


class PlatformRolePermission(Base, IDMixin):
    """平台角色-权限（G）：不得授予 tenant.message.read 等租户正文权限。"""

    __tablename__ = "platform_role_permissions"
    role_id: Mapped[str] = mapped_column(
        UUIDBinary(),
        ForeignKey("platform_roles.id", name="fk_platform_role_permissions_role"),
        nullable=False,
    )
    permission_code: Mapped[str] = mapped_column(String(100), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "role_id",
            "permission_code",
            name="uq_platform_role_permissions_role_perm",
        ),
    )


class PlatformMemberRole(Base, IDMixin):
    """平台成员-角色（G）。"""

    __tablename__ = "platform_member_roles"
    platform_membership_id: Mapped[str] = mapped_column(
        UUIDBinary(),
        ForeignKey("platform_memberships.id", name="fk_platform_member_roles_member"),
        nullable=False,
    )
    role_id: Mapped[str] = mapped_column(
        UUIDBinary(),
        ForeignKey("platform_roles.id", name="fk_platform_member_roles_role"),
        nullable=False,
    )
    __table_args__ = (
        UniqueConstraint(
            "platform_membership_id",
            "role_id",
            name="uq_platform_member_roles_member_role",
        ),
    )


class PlatformSession(Base, IDMixin):
    """平台会话（G）：独立 platform Cookie/audience；M Cookie 不能换 P。"""

    __tablename__ = "platform_sessions"
    platform_membership_id: Mapped[str] = mapped_column(
        UUIDBinary(),
        ForeignKey("platform_memberships.id", name="fk_platform_sessions_member"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(VARCHAR(64, collation="ascii_bin"), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="active")
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6), nullable=False, default=_utcnow
    )
    authz_version: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True), nullable=False, default=1
    )
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_platform_sessions_token"),
        Index("ix_platform_sessions_status_expires", "status", "expires_at"),
        # DEC05 清理分别按自然过期和撤销终态时间领取；带 id 的前缀让每批稳定且可索引。
        Index("ix_platform_sessions_retention_expiry", "expires_at", "id"),
        Index("ix_platform_sessions_retention_status", "status", "updated_at", "id"),
        # G6-3a：字节精确，拒绝大小写/空白/NUL 变体（默认 collation 会放过）。
        CheckConstraint(
            "CAST(status AS BINARY) IN "
            "(CAST('active' AS BINARY), CAST('revoked' AS BINARY), "
            "CAST('expired' AS BINARY))",
            name="chk_platform_sessions_status",
        ),
    )


class AuthChallenge(Base, IDMixin):
    """登录/MFA 挑战（G）：audience 区分租户/平台；challenge 不是有权限的会话。"""

    __tablename__ = "auth_challenges"
    user_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("users.id", name="fk_auth_challenges_user"), nullable=False
    )
    audience: Mapped[str] = mapped_column(String(12), nullable=False)
    tenant_id: Mapped[str | None] = mapped_column(UUIDBinary())  # platform 受众必须 NULL（服务层）
    subject_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    challenge_hash: Mapped[str] = mapped_column(VARCHAR(64, collation="ascii_bin"), nullable=False)
    purpose: Mapped[str] = mapped_column(String(16), nullable=False)
    pending_secret_ref: Mapped[str | None] = mapped_column(
        VARCHAR(255, collation="ascii_bin")
    )
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False, default=0)
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        UniqueConstraint("challenge_hash", name="uq_auth_challenges_hash"),
        Index("ix_auth_challenges_user_status", "user_id", "status"),
        Index("ix_auth_challenges_expires", "expires_at"),
        # 已消费、自然过期和锁定挑战使用不同终态时间，DEC05 不按 created_at 猜测。
        Index("ix_auth_challenges_retention_expiry", "expires_at", "id"),
        Index("ix_auth_challenges_retention_status", "status", "updated_at", "id"),
        Index("ix_auth_challenges_retention_consumed", "consumed_at", "id"),
        # G6-3c：字节精确，拒绝大小写变体（ai_ci 会放过）。
        CheckConstraint(
            "CAST(audience AS BINARY) IN "
            "(CAST('platform' AS BINARY), CAST('tenant' AS BINARY))",
            name="chk_auth_challenges_audience",
        ),
        # G6-3e：字节精确，拒绝大小写变体（ai_ci 会放过；NO PAD 下尾空格本来就不等）。
        CheckConstraint(
            "CAST(purpose AS BINARY) IN "
            "(CAST('login' AS BINARY), CAST('mfa_enrollment' AS BINARY))",
            name="chk_auth_challenges_purpose",
        ),
        CheckConstraint(
            "CAST(status AS BINARY) IN "
            "(CAST('pending' AS BINARY), CAST('consumed' AS BINARY), "
            "CAST('expired' AS BINARY), CAST('locked' AS BINARY))",
            name="chk_auth_challenges_status",
        ),
    )


class AuthFailureCounter(Base):
    """登录失败计数（G）：按 scope+identity_hash 计数锁定。identity 是所提交凭据的
    sha256，账号不存在同样计数——防止用锁定行为探测账号存在性。"""

    __tablename__ = "auth_failure_counters"
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    identity_hash: Mapped[str] = mapped_column(
        VARCHAR(64, collation="ascii_bin"), nullable=False
    )
    failures: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    updated_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6), nullable=False, default=_utcnow
    )
    __table_args__ = (
        PrimaryKeyConstraint("scope", "identity_hash", name="pk_auth_failure_counters"),
    )


class PasswordResetToken(Base, IDMixin):
    """重置令牌（G）：token 只存哈希；原子消费（L3）防重放。"""

    __tablename__ = "password_reset_tokens"
    user_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("users.id", name="fk_password_reset_tokens_user"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(VARCHAR(64, collation="ascii_bin"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (UniqueConstraint("token_hash", name="uq_password_reset_tokens_hash"),)


class Permission(Base, IDMixin):
    """权限字典（G）：code 唯一，受部署版本控制；仅种子可增。"""

    __tablename__ = "permissions"
    code: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    __table_args__ = (UniqueConstraint("code", name="uq_permissions_code"),)


class Menu(Base, IDMixin):
    """菜单字典（G）：菜单不替代授权；parent_code 空为根。"""

    __tablename__ = "menus"
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    parent_code: Mapped[str | None] = mapped_column(String(80))
    route_name: Mapped[str] = mapped_column(String(100), nullable=False)
    permission_code: Mapped[str | None] = mapped_column(String(100))
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    __table_args__ = (
        UniqueConstraint("code", name="uq_menus_code"),
        UniqueConstraint("route_name", name="uq_menus_route"),
    )


class Membership(Base, TenantIDMixin, IDMixin):
    """成员（T）：同租户内 login_name/email 登录都解析到同一成员；停用传播失权。"""

    __tablename__ = "memberships"
    user_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("users.id", name="fk_memberships_user"), nullable=False
    )
    login_name: Mapped[str] = mapped_column(String(80), nullable=False)
    organization_id: Mapped[str | None] = mapped_column(UUIDBinary())
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="invited")
    authz_version: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True), nullable=False, default=1
    )
    contact_phone_ciphertext: Mapped[str | None] = mapped_column(String(512))
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", name="uq_memberships_tenant_user"),
        UniqueConstraint("tenant_id", "login_name", name="uq_memberships_tenant_login"),
        Index("ix_memberships_tenant_status", "tenant_id", "status"),
        ForeignKeyConstraint(
            ["tenant_id", "organization_id"],
            ["organizations.tenant_id", "organizations.id"],
            name="fk_memberships_org",
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_memberships_tenant"),
        # G6-T1：字节精确；成员状态直接进 Literal 出参且被服务层比较。
        CheckConstraint(
            "CAST(status AS BINARY) IN (CAST('invited' AS BINARY), "
            "CAST('active' AS BINARY), CAST('disabled' AS BINARY), "
            "CAST('removed' AS BINARY))",
            name="chk_memberships_status",
        ),
    )


class Organization(Base, TenantIDMixin, IDMixin):
    """组织（T）：部门/代理；root 每租户至多一个（生成列闭合多 NULL 漏洞，O2）。"""

    __tablename__ = "organizations"
    parent_id: Mapped[str | None] = mapped_column(UUIDBinary())
    parent_key: Mapped[str] = mapped_column(
        String(32), Computed("COALESCE(HEX(parent_id), '_root_')", persisted=True), nullable=False
    )
    root_key: Mapped[int | None] = mapped_column(
        MySQLTinyInteger(unsigned=True),
        Computed("IF(parent_id IS NULL, 1, NULL)", persisted=True),
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    enabled: Mapped[bool] = mapped_column(nullable=False, default=True)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "parent_key",
            "name",
            name="uq_organizations_parent_name",
        ),
        UniqueConstraint("tenant_id", "root_key", name="uq_organizations_single_root"),
        ForeignKeyConstraint(
            ["tenant_id", "parent_id"],
            ["organizations.tenant_id", "organizations.id"],
            name="fk_organizations_parent",
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_organizations_tenant"),
        # G6-3c：字节精确，拒绝大小写变体（ai_ci 会放过）。
        CheckConstraint(
            "CAST(kind AS BINARY) IN "
            "(CAST('department' AS BINARY), CAST('agency' AS BINARY))",
            name="chk_organizations_kind",
        ),
    )


class TenantDomain(Base, TenantIDMixin, IDMixin):
    """租户域名（T）：host 全局唯一；未验证不得承载公开内容。"""

    __tablename__ = "tenant_domains"
    host: Mapped[str] = mapped_column(String(253), nullable=False)
    verification_hash: Mapped[str | None] = mapped_column(VARCHAR(64, collation="ascii_bin"))
    verified_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    enabled: Mapped[bool] = mapped_column(nullable=False, default=False)
    __table_args__ = (
        UniqueConstraint("host", name="uq_tenant_domains_host"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_tenant_domains_tenant"),
    )


class MemberInvitation(Base, TenantIDMixin, IDMixin):
    """成员邀请（T）：token 只存哈希；接受事务内才授予仍有效角色。"""

    __tablename__ = "member_invitations"
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    login_name: Mapped[str] = mapped_column(String(80), nullable=False)
    organization_id: Mapped[str | None] = mapped_column(UUIDBinary())
    role_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    token_hash: Mapped[str] = mapped_column(VARCHAR(64, collation="ascii_bin"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_member_invitations_hash"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_member_invitations_tenant"),
        ForeignKeyConstraint(
            ["tenant_id", "organization_id"],
            ["organizations.tenant_id", "organizations.id"],
            name="fk_member_invitations_org",
        ),
    )


class AuthSession(Base, TenantIDMixin, IDMixin):
    """M 会话（T）：restricted 只给悬挂/过期租户的允许清单；token 只存哈希。"""

    __tablename__ = "auth_sessions"
    user_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("users.id", name="fk_auth_sessions_user"), nullable=False
    )
    membership_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    token_hash: Mapped[str] = mapped_column(VARCHAR(64, collation="ascii_bin"), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="active")
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6), nullable=False, default=_utcnow
    )
    authz_version: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True), nullable=False, default=1
    )
    access_mode: Mapped[str] = mapped_column(String(10), nullable=False, default="normal")
    # MFA step-up 标记（DEC11 ②）：签发时由服务层显式赋值（登录 MFA 路径 1、
    # 非管理员直登 0、switch 继承源会话），无隐式默认——隐式默认会掩盖赋值缺失
    mfa_verified: Mapped[bool] = mapped_column(nullable=False)
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_auth_sessions_token"),
        Index("ix_auth_sessions_tenant_member_status", "tenant_id", "membership_id", "status"),
        # 自然过期与撤销分别按 expires_at、updated_at 计算 30 天保留边界。
        Index("ix_auth_sessions_retention_expiry", "expires_at", "id"),
        Index("ix_auth_sessions_retention_status", "status", "updated_at", "id"),
        # M 会话归属某租户某成员：复合外键保证 membership 与 tenant 同源，防跨租户悬挂会话
        ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_auth_sessions_membership",
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_auth_sessions_tenant"),
        # G6-3a：字节精确，拒绝大小写/空白/NUL 变体（默认 collation 会放过）。
        CheckConstraint(
            "CAST(status AS BINARY) IN "
            "(CAST('active' AS BINARY), CAST('revoked' AS BINARY), "
            "CAST('expired' AS BINARY))",
            name="chk_auth_sessions_status",
        ),
        # G6-3e：字节精确，拒绝大小写变体（ai_ci 会放过）。
        CheckConstraint(
            "CAST(access_mode AS BINARY) IN "
            "(CAST('normal' AS BINARY), CAST('restricted' AS BINARY))",
            name="chk_auth_sessions_access_mode",
        ),
    )


class Role(Base, TenantIDMixin, IDMixin):
    """角色（T）：系统保留角色禁止普通删除（服务层）。"""

    __tablename__ = "roles"
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    enabled: Mapped[bool] = mapped_column(nullable=False, default=True)
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_roles_tenant_name"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_roles_tenant"),
    )


class RolePermission(Base, TenantIDMixin, IDMixin):
    """角色-权限（T）。"""

    __tablename__ = "role_permissions"
    role_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    permission_code: Mapped[str] = mapped_column(String(100), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "role_id",
            "permission_code",
            name="uq_role_permissions_tenant_role_perm",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "role_id"],
            ["roles.tenant_id", "roles.id"],
            name="fk_role_permissions_role",
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_role_permissions_tenant"),
    )


class MemberRole(Base, TenantIDMixin, IDMixin):
    """成员-角色（T）。"""

    __tablename__ = "member_roles"
    membership_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    role_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "membership_id",
            "role_id",
            name="uq_member_roles_tenant_member_role",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_member_roles_membership",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "role_id"],
            ["roles.tenant_id", "roles.id"],
            name="fk_member_roles_role",
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_member_roles_tenant"),
    )


class ResourceGrant(Base, TenantIDMixin, IDMixin):
    """资源授权（T）：subject 多态引用无原生 FK（O9），服务层强制同租户校验。"""

    __tablename__ = "resource_grants"
    subject_type: Mapped[str] = mapped_column(String(16), nullable=False)
    subject_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    # actions 存授权动作名数组：JSON 数组列，与 member_invitations.role_ids 同口径
    actions: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        # G6-3c：字节精确，拒绝大小写变体（ai_ci 会放过）。
        CheckConstraint(
            "CAST(subject_type AS BINARY) IN "
            "(CAST('member' AS BINARY), CAST('organization' AS BINARY))",
            name="chk_resource_grants_subject",
        ),
        Index("ix_resource_grants_subject", "tenant_id", "subject_type", "subject_id"),
        Index("ix_resource_grants_resource", "tenant_id", "resource_type", "resource_id"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_resource_grants_tenant"),
    )


class JobRun(Base, TenantIDMixin, IDMixin):
    """作业运行行（T，SM12.job 状态机）：L5 租约 CAS 领取，结果行不许被重试覆盖。"""

    __tablename__ = "job_runs"
    kind: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    initiator_type: Mapped[str] = mapped_column(String(12), nullable=False)
    initiator_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    expected_resource_version: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True), nullable=False
    )
    result_resource_type: Mapped[str | None] = mapped_column(String(40))
    result_resource_id: Mapped[str | None] = mapped_column(UUIDBinary())
    processed: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False, default=0)
    succeeded: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False, default=0)
    failed: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False, default=0)
    # 同步完成的作业（如邀请发放）不走假 worker：未显式指定状态即落 succeeded 终态
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="succeeded")
    # 已尝试次数：DB 列无 server_default（裸 SQL 插入必须显式赋值），调用点显式赋值
    # ——pending 意图行=0、同步完成行=1；本 ORM default=1 只是客户端兜底（三方口径 2026-09-23 对齐）
    attempt: Mapped[int] = mapped_column(MySQLInteger(unsigned=True), nullable=False, default=1)
    lease_until: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    retry_of_job_id: Mapped[str | None] = mapped_column(UUIDBinary())
    # running 本地作业只记录取消意图，由 worker 在下一次检查点完成 cancelled；
    # 两列同事务写入且绑定同租户请求成员，调度器据此区分执行完成与取消竞态。
    cancel_requested_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    cancel_requested_by: Mapped[str | None] = mapped_column(UUIDBinary())
    lease_generation: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True), nullable=False, default=0
    )
    next_retry_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    error_code: Mapped[str | None] = mapped_column(String(80))
    __table_args__ = (
        # G6-3a：字节精确，拒绝大小写/空白/NUL 变体（默认 collation 会放过）。
        CheckConstraint(
            "CAST(status AS BINARY) IN "
            "(CAST('pending' AS BINARY), CAST('running' AS BINARY), "
            "CAST('retrying' AS BINARY), CAST('succeeded' AS BINARY), "
            "CAST('failed' AS BINARY), CAST('cancelled' AS BINARY))",
            name="chk_job_runs_status",
        ),
        CheckConstraint(
            "CAST(initiator_type AS BINARY) IN "
            "(CAST('member' AS BINARY), CAST('api_key' AS BINARY), "
            "CAST('system' AS BINARY))",
            name="chk_job_runs_initiator",
        ),
        Index("ix_job_runs_tenant_created", "tenant_id", "created_at", "id"),
        Index(
            "ix_job_runs_tenant_status_created",
            "tenant_id",
            "status",
            "created_at",
            "id",
        ),
        Index(
            "ix_job_runs_tenant_kind_created",
            "tenant_id",
            "kind",
            "created_at",
            "id",
        ),
        Index("ix_job_runs_tenant_status_retry", "tenant_id", "status", "next_retry_at"),
        UniqueConstraint(
            "tenant_id",
            "retry_of_job_id",
            name="uq_job_runs_tenant_retry_of",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "retry_of_job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_job_runs_retry_of",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "cancel_requested_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_job_runs_cancel_requested_by",
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_job_runs_tenant"),
    )


class SupportAccessGrant(Base, TenantIDMixin, IDMixin):
    """支持访问授权（T）：只读范围到资源，申请者不可代批准（L6 服务层）。"""

    __tablename__ = "support_access_grants"
    support_user_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    approved_by: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    allowed_actions: Mapped[list[str]] = mapped_column(JSON(), nullable=False)
    # 契约为对象（OPENAPI resource_scope object）：注解如实标对象，防止未来 ORM 读方
    # 按数组迭代踩坑；历史数组行的兼容是子集校验层的宽容，不进本列类型
    resource_scope: Mapped[dict[str, Any]] = mapped_column(JSON(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(MySQLDateTime(fsp=6))
    __table_args__ = (
        Index("ix_support_grants_user_expires", "tenant_id", "support_user_id", "expires_at"),
        # 未撤销 grant 按 expires_at、撤销 grant 按 revoked_at 进入 90 天清理窗口。
        Index("ix_support_grants_retention_expiry", "expires_at", "id"),
        Index("ix_support_grants_retention_revoked", "revoked_at", "id"),
        # 被支持的平台成员：单列外键指向平台成员主键（DMS 三表列注 support_user_id FK）
        ForeignKeyConstraint(
            ["support_user_id"],
            ["platform_memberships.id"],
            name="fk_support_access_grants_support_user",
        ),
        # 批准人是本租户 M 成员：复合 (tenant_id, approved_by) 指向 memberships 复合主键，
        # 防跨租户代批引用（DMS 列注 approved_by FK）
        ForeignKeyConstraint(
            ["tenant_id", "approved_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_support_access_grants_approved_by",
        ),
        # 租户业务表挂靠租户主体：与既有 T 表同惯例
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_support_access_grants_tenant"
        ),
    )


class SupportAccessRequest(Base, TenantIDMixin, IDMixin):
    """支持访问申请（T）：未批准前 grant_id NULL，批准后指向 grant（O10 可空 FK）。"""

    __tablename__ = "support_access_requests"
    support_user_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    requested_actions: Mapped[list[str]] = mapped_column(JSON(), nullable=False)
    # 契约为对象（OPENAPI requested_resource_scope object）：注解如实标对象，防止未来
    # ORM 读方按数组迭代踩坑；历史数组行的兼容是子集校验层的宽容，不进本列类型
    requested_resource_scope: Mapped[dict[str, Any]] = mapped_column(JSON(), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    decision: Mapped[str] = mapped_column(String(10), nullable=False)
    decided_by: Mapped[str | None] = mapped_column(UUIDBinary())
    grant_id: Mapped[str | None] = mapped_column(UUIDBinary())
    __table_args__ = (
        # decision 状态机（pending/approved/rejected）由服务层显式赋值，库层不设默认值
        # G6-3d：字节精确，拒绝大小写变体（ai_ci 会放过）。
        CheckConstraint(
            "CAST(decision AS BINARY) IN "
            "(CAST('pending' AS BINARY), CAST('approved' AS BINARY), "
            "CAST('rejected' AS BINARY))",
            name="chk_support_access_requests_decision",
        ),
        # O10：未批准 grant_id NULL（多 NULL 合法），批准后指向 grant；
        # 复合 (tenant_id, grant_id) 与 grants 复合主键对齐——单列引用 id 无唯一键可依，
        # MySQL 建表即以 6125（Missing unique key）拒绝
        ForeignKeyConstraint(
            ["tenant_id", "grant_id"],
            ["support_access_grants.tenant_id", "support_access_grants.id"],
            name="fk_support_access_requests_grant",
        ),
        # 被支持的平台成员：单列外键指向平台成员主键（DMS 三表列注 support_user_id FK）
        ForeignKeyConstraint(
            ["support_user_id"],
            ["platform_memberships.id"],
            name="fk_support_access_requests_support_user",
        ),
        # 决定人是本租户 M 成员：可空复合 FK——未决时 decided_by NULL（多 NULL 合法），
        # 已决时必须指向同租户成员（DMS 列注 decided_by FK?）
        ForeignKeyConstraint(
            ["tenant_id", "decided_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_support_access_requests_decided_by",
        ),
        # 租户业务表挂靠租户主体：与既有 T 表同惯例
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_support_access_requests_tenant"
        ),
        Index("ix_support_requests_tenant_decision", "tenant_id", "decision"),
        # 只有已决申请可从决定更新时间起保留 90 天；pending 无论多旧都不能进入清理。
        Index("ix_support_requests_retention_decision", "decision", "updated_at", "id"),
    )


class SupportSession(Base, TenantIDMixin, IDMixin):
    """S 会话（T，事件）：grant+platform_session 双外键绑定，token 只存 hash；不冒充成员。"""

    __tablename__ = "support_sessions"
    grant_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    platform_session_id: Mapped[str] = mapped_column(
        UUIDBinary(), ForeignKey("platform_sessions.id", name="fk_support_sessions_platform"),
        nullable=False,
    )
    # token 只存 64 位哈希：ascii_bin 保证大小写敏感比较，唯一约束防哈希碰撞复用
    token_hash: Mapped[str] = mapped_column(VARCHAR(64, collation="ascii_bin"), nullable=False)
    # status 状态机（active/revoked/expired）由服务层显式赋值，库层不设默认值
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_support_sessions_token"),
        # G6-3a：字节精确，拒绝大小写/空白/NUL 变体（默认 collation 会放过）。
        CheckConstraint(
            "CAST(status AS BINARY) IN "
            "(CAST('active' AS BINARY), CAST('revoked' AS BINARY), "
            "CAST('expired' AS BINARY))",
            name="chk_support_sessions_status",
        ),
        Index("ix_support_sessions_grant_status", "grant_id", "status"),
        # S 会话自然过期按 expires_at，撤销则从 updated_at 起计算 90 天。
        Index("ix_support_sessions_retention_expiry", "expires_at", "id"),
        Index("ix_support_sessions_retention_status", "status", "updated_at", "id"),
        # S 会话挂靠 grant 且同租户：DMS 明注复合 FK；单列引用 grants.id 无唯一键可依
        ForeignKeyConstraint(
            ["tenant_id", "grant_id"],
            ["support_access_grants.tenant_id", "support_access_grants.id"],
            name="fk_support_sessions_grant",
        ),
        # 租户业务表挂靠租户主体：与既有 T 表同惯例
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_support_sessions_tenant"
        ),
    )


class AuditLog(Base, TenantIDMixin):
    """租户业务审计（T）：只追加，由业务事务写入，不提供修改/删除服务。"""

    __tablename__ = "audit_logs"
    id: Mapped[str] = mapped_column(UUIDBinary(), primary_key=True, default=_new_id)
    created_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6), nullable=False, default=_utcnow
    )
    actor_id: Mapped[str] = mapped_column(UUIDBinary(), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(UUIDBinary())
    result: Mapped[str] = mapped_column(String(8), nullable=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    redacted_diff: Mapped[dict[str, Any] | None] = mapped_column(JSON())
    __table_args__ = (
        # G6-3c：字节精确，拒绝大小写变体（ai_ci 会放过）。
        CheckConstraint(
            "CAST(actor_type AS BINARY) IN "
            "(CAST('member' AS BINARY), CAST('api_key' AS BINARY), "
            "CAST('system' AS BINARY))",
            name="chk_audit_logs_actor_type",
        ),
        CheckConstraint(
            "CAST(result AS BINARY) IN "
            "(CAST('success' AS BINARY), CAST('failure' AS BINARY))",
            name="chk_audit_logs_result",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "actor_id"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_audit_logs_actor",
        ),
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_audit_logs_tenant"
        ),
        Index("ix_audit_logs_tenant_created", "tenant_id", "created_at", "id"),
        Index(
            "ix_audit_logs_tenant_actor_created",
            "tenant_id",
            "actor_id",
            "created_at",
            "id",
        ),
        Index(
            "ix_audit_logs_tenant_resource_created",
            "tenant_id",
            "resource_type",
            "resource_id",
            "created_at",
            "id",
        ),
        Index(
            "ix_audit_logs_tenant_action_created",
            "tenant_id",
            "action",
            "created_at",
            "id",
        ),
        # 运维清理按绝对创建时间跨租户领取；业务查询索引仍保留租户前缀。
        Index("ix_audit_logs_retention_created", "created_at", "id"),
    )


class PlatformAuditLog(Base):
    """平台 P 面审计（G）：独立于租户审计，避免 NULL tenant 权限混淆。"""

    __tablename__ = "platform_audit_logs"
    id: Mapped[str] = mapped_column(UUIDBinary(), primary_key=True, default=_new_id)
    created_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6), nullable=False, default=_utcnow
    )
    actor_id: Mapped[str | None] = mapped_column(UUIDBinary())
    actor_type: Mapped[str] = mapped_column(String(20), nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    target_tenant_id: Mapped[str | None] = mapped_column(UUIDBinary())
    resource_type: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(UUIDBinary())
    result: Mapped[str] = mapped_column(String(8), nullable=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    redacted_metadata: Mapped[dict[str, Any]] = mapped_column(JSON(), nullable=False)
    __table_args__ = (
        # G6-3c：字节精确，拒绝大小写变体（ai_ci 会放过）。
        CheckConstraint(
            "CAST(actor_type AS BINARY) IN "
            "(CAST('platform_member' AS BINARY), CAST('system' AS BINARY))",
            name="chk_platform_audit_logs_actor_type",
        ),
        CheckConstraint(
            "CAST(result AS BINARY) IN "
            "(CAST('success' AS BINARY), CAST('failure' AS BINARY))",
            name="chk_platform_audit_logs_result",
        ),
        ForeignKeyConstraint(
            ["actor_id"],
            ["platform_memberships.id"],
            name="fk_platform_audit_logs_actor",
        ),
        ForeignKeyConstraint(
            ["target_tenant_id"],
            ["tenants.id"],
            name="fk_platform_audit_logs_target_tenant",
        ),
        Index(
            "ix_platform_audit_logs_created",
            "created_at",
            "id",
        ),
        Index(
            "ix_platform_audit_logs_actor_created",
            "actor_id",
            "created_at",
            "id",
        ),
        Index(
            "ix_platform_audit_logs_target_tenant_created",
            "target_tenant_id",
            "created_at",
            "id",
        ),
        # 平台审计页按事件类型筛选全局身份失败，需避免与 P 管理动作混淆。
        Index(
            "ix_platform_audit_logs_action_created",
            "action",
            "created_at",
            "id",
        ),
    )
