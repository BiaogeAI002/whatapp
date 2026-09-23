"""平台管理员一次性初始化（契约 API01：经授权运维执行，无公开 bootstrap API）。
先查重再单事务创建 user+platform_membership+platform_member_role，随后发 platform
enrollment 挑战；重复邮箱整体拒绝、零部分写入。"""

from typing import Any
from uuid import uuid4

from sqlalchemy import select, text

from app import db
from app.core.errors import STATE_CONFLICT
from app.modules.identity import security as sec
from app.modules.identity.models import PlatformRole, User
from app.modules.identity.services.authentication import create_challenge
from app.modules.identity.services.common import ServiceError, iso, now

DEFAULT_ROLE_CODE = "platform_admin"


def create_platform_admin(
    email: str,
    display_name: str,
    password: str,
    *,
    role_code: str = DEFAULT_ROLE_CODE,
) -> dict[str, Any]:
    """初始化唯一的平台管理员入口：返回主体标识与 enrollment 挑战能力凭据。

    不经手 otpauth_uri——绑定 URI 只经 enrollments 端点一次展示（契约一次展示原则）。
    """
    normalized = email.strip().lower()
    with db.session() as session:
        # users 是租户/平台共享表：邮箱已被任何身份占用都拒绝，避免半初始化出第二个入口
        exists = session.execute(
            select(User.id).where(User.email_normalized == normalized)
        ).scalar_one_or_none()
        if exists is not None:
            raise ServiceError(STATE_CONFLICT, "该邮箱已是用户，禁止重复初始化", status_code=409)

        # 授权目标必须是已启用的平台角色：不存在或已停用都拒绝，否则成员挂空权限
        role = session.execute(
            select(PlatformRole).where(
                PlatformRole.code == role_code, PlatformRole.enabled.is_(True)
            )
        ).scalar_one_or_none()
        if role is None:
            raise ServiceError(
                STATE_CONFLICT, f"平台角色不存在或未启用: {role_code}", status_code=409
            )

        # 三行主体一并落库：凭据、平台成员身份、角色授予，任一失败整体回滚不留孤儿
        current = now()
        user_id = str(uuid4())
        membership_id = str(uuid4())
        session.execute(
            text(
                "INSERT INTO users (id, created_at, updated_at, version, email_normalized,"
                " password_hash, mfa_secret_ref, disabled) VALUES"
                " (UNHEX(REPLACE(:i,'-','')), :t, :t, 1, :e, :p, NULL, 0)"
            ),
            {"i": user_id, "t": current, "e": normalized, "p": sec.hash_password(password)},
        )
        session.execute(
            text(
                "INSERT INTO platform_memberships (id, created_at, updated_at, version,"
                " user_id, display_name, status, authz_version) VALUES"
                " (UNHEX(REPLACE(:m,'-','')), :t, :t, 1, UNHEX(REPLACE(:u,'-','')),"
                " :n, 'active', 1)"
            ),
            {"m": membership_id, "t": current, "u": user_id, "n": display_name},
        )
        session.execute(
            text(
                "INSERT INTO platform_member_roles (id, created_at, updated_at, version,"
                " platform_membership_id, role_id) VALUES"
                " (UNHEX(REPLACE(UUID(),'-','')), :t, :t, 1,"
                " UNHEX(REPLACE(:m,'-','')), UNHEX(REPLACE(:r,'-','')))"
            ),
            {"t": current, "m": membership_id, "r": role.id},
        )
        # 主体原子落库；挑战独立事务——签发失败不回滚主体，运维改走 platform 登录重取绑定挑战
        session.commit()

        # platform 受众的 enrollment 挑战：tenant_id 恒 NULL，5 分钟单次有效
        capability, expires_at = create_challenge(
            session,
            user_id=user_id,
            subject_id=membership_id,
            purpose="mfa_enrollment",
            audience="platform",
            tenant_id=None,
        )
        # 返回能力凭据 id 而非 otpauth_uri：URI 留到绑定端点首次展示
        return {
            "email": normalized,
            "platform_member_id": membership_id,
            "enrollment_challenge_id": capability,
            "expires_at": iso(expires_at),
        }
