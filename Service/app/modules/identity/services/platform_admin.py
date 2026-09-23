"""平台管理员一次性初始化（契约 API01：经授权运维执行，无公开 bootstrap API）。
入参校验、查重（含唯一键并发兜底）、角色校验分支拒绝时零部分写入；通过后单事务创建
user+platform_membership+platform_member_role，随后签发 platform enrollment 挑战——
主体提交后挑战失败不回滚主体，转为附恢复指引的业务错误（用初始密码登录
platform-auth 重取 enrollment 挑战）。不经手 otpauth_uri（契约一次展示原则）。"""

from typing import Any
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import INVALID_REQUEST, STATE_CONFLICT
from app.modules.identity import security as sec
from app.modules.identity.models import PlatformRole, User
from app.modules.identity.services.authentication import create_challenge
from app.modules.identity.services.common import ServiceError, iso, now

DEFAULT_ROLE_CODE = "platform_admin"
# platform_memberships.display_name 列宽 String(80)：超列宽在应用层拒绝，
# 不让 MySQL 1406 冒充成配置/环境错误
_DISPLAY_NAME_MAX = 80


def _email_taken(session: Session, normalized: str) -> bool:
    # 查重抽成独立函数：并发初始化用例可替换它，复现“查重通过、INSERT 撞唯一键”的窗口
    return (
        session.execute(select(User.id).where(User.email_normalized == normalized))
        .scalar_one_or_none()
        is not None
    )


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
    # 未绑 MFA 的平台管理员空口令等于把身份送给任何知道该邮箱的人：入口即拒、零写入
    if not password or not password.strip():
        raise ServiceError(INVALID_REQUEST, "初始密码不能为空", status_code=400)
    normalized = email.strip().lower()
    if not normalized:
        raise ServiceError(INVALID_REQUEST, "邮箱不能为空", status_code=400)
    if not display_name.strip():
        raise ServiceError(INVALID_REQUEST, "显示名不能为空", status_code=400)
    if len(display_name) > _DISPLAY_NAME_MAX:
        raise ServiceError(
            INVALID_REQUEST,
            f"显示名不能超过 {_DISPLAY_NAME_MAX} 个字符",
            status_code=400,
        )

    with db.session() as session:
        # users 是租户/平台共享表：邮箱已被任何身份占用都拒绝，避免半初始化出第二个入口
        if _email_taken(session, normalized):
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
        role_link_id = str(uuid4())
        try:
            session.execute(
                text(
                    "INSERT INTO users (id, created_at, updated_at, version, email_normalized,"
                    " password_hash, mfa_secret_ref, disabled) VALUES"
                    " (UNHEX(REPLACE(:i,'-','')), :t, :t, 1, :e, :p, NULL, 0)"
                ),
                {
                    "i": user_id,
                    "t": current,
                    "e": normalized,
                    "p": sec.hash_password(password),
                },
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
                    " (UNHEX(REPLACE(:l,'-','')), :t, :t, 1,"
                    " UNHEX(REPLACE(:m,'-','')), UNHEX(REPLACE(:r,'-','')))"
                ),
                {"l": role_link_id, "t": current, "m": membership_id, "r": role.id},
            )
        except IntegrityError as exc:
            # 查重 TOCTOU 窗口内他者抢先落库：唯一键兜底，回滚后与查重拒绝同语义；
            # 固定文案不含参数——IntegrityError 的 str 带 INSERT 参数（含 Argon2 哈希）
            session.rollback()
            raise ServiceError(
                STATE_CONFLICT, "该邮箱已是用户，禁止重复初始化", status_code=409
            ) from exc
        # 主体原子落库；挑战独立事务——签发失败不回滚主体（见下方恢复指引）
        session.commit()

        # platform 受众的 enrollment 挑战：tenant_id 恒 NULL，5 分钟单次有效。
        # 主体已提交，此后任何失败都不回滚——转成带恢复指引的业务错误由 CLI 呈现
        try:
            capability, expires_at = create_challenge(
                session,
                user_id=user_id,
                subject_id=membership_id,
                purpose="mfa_enrollment",
                audience="platform",
                tenant_id=None,
            )
        except Exception as exc:
            raise ServiceError(
                sec.SERVICE_UNAVAILABLE,
                "主体已创建，请用初始密码登录 platform-auth 重取 enrollment 挑战",
                status_code=503,
            ) from exc
        # 返回能力凭据 id 而非 otpauth_uri：URI 留到绑定端点首次展示
        return {
            "email": normalized,
            "platform_member_id": membership_id,
            "enrollment_challenge_id": capability,
            "expires_at": iso(expires_at),
        }
