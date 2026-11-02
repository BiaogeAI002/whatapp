"""平台成员（P）认证：无租户依赖，登录必 MFA（SM01）。
会话独立于 tenant（platform_sessions 表），M Cookie 不能换取 P 会话。"""

from datetime import timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.core.errors import RATE_LIMITED
from app.modules.identity import security as sec
from app.modules.identity.auth_failure_audit import record_auth_failure
from app.modules.identity.mfa_secrets import SecretKeyError
from app.modules.identity.models import PlatformMembership, PlatformSession, User
from app.modules.identity.services import throttle
from app.modules.identity.services.authentication import (
    DUMMY_PASSWORD_HASH,
    create_challenge,
    pending_challenge,
    record_challenge_failure,
)
from app.modules.identity.services.common import (
    LoginResult,
    ServiceError,
    iso,
    keyring,
    now,
    rowcount,
)


def platform_login(email: str, password: str) -> LoginResult:
    identity = email.strip().lower()
    with db.session() as session:
        # 以提交邮箱为节流身份：账号不存在同样计数，锁定行为不泄露账号存在性
        retry_after = throttle.check(session, "platform", identity)
        if retry_after is not None:
            record_auth_failure(
                session,
                realm="platform",
                stage="password",
                reason="throttle_locked",
                target_tenant_id=None,
                rate_limited=True,
            )
            session.commit()
            raise ServiceError(
                RATE_LIMITED,
                "尝试次数过多，请稍后再试",
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
        # 与 tenant 登录不同：user 未命中只少一条按 user_id 的索引 membership 查询
        # （<1ms），argon2 哑校验 ~100ms 主导耗时，差值不可测，故不做哨兵等量化
        user = session.execute(
            select(User).where(User.email_normalized == identity)
        ).scalar_one_or_none()
        membership = None
        if user is not None:
            membership = session.execute(
                select(PlatformMembership).where(PlatformMembership.user_id == user.id)
            ).scalar_one_or_none()
        password_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
        password_ok = sec.verify_password(password_hash, password)
        if (
            user is None
            or membership is None
            or membership.status != "active"
            or user.disabled
            or not password_ok
        ):
            if user is None:
                reason = "user_not_found"
            elif user.disabled:
                reason = "user_disabled"
            elif membership is None:
                reason = "membership_not_found"
            elif membership.status != "active":
                reason = "membership_inactive"
            else:
                reason = "invalid_password"
            throttle.record_failure(session, "platform", identity, commit=False)
            record_auth_failure(
                session,
                realm="platform",
                stage="password",
                reason=reason,
                target_tenant_id=None,
            )
            session.commit()
            raise ServiceError(sec.INVALID_CREDENTIALS, "邮箱或密码不正确", status_code=401)
        throttle.reset(session, "platform", identity)
        # P 始终需要 MFA：已绑定走 login 挑战，未绑定只允许 enrollment（WF01/SM01）
        purpose = "login" if user.mfa_secret_ref else "mfa_enrollment"
        challenge_id, expires_at = create_challenge(
            session,
            user_id=user.id,
            subject_id=membership.id,
            purpose=purpose,
            audience="platform",
            tenant_id=None,
        )
        return LoginResult(
            "mfa" if purpose == "login" else "enrollment",
            challenge_id=challenge_id,
            expires_at=expires_at,
        )


def platform_permissions(session: Session, membership_id: str) -> set[str]:
    rows = session.execute(
        text(
            "SELECT DISTINCT rp.permission_code FROM platform_member_roles mr "
            "JOIN platform_roles r ON r.id=mr.role_id AND r.enabled=1 "
            "JOIN platform_role_permissions rp ON rp.role_id=r.id "
            "WHERE mr.platform_membership_id=UNHEX(REPLACE(:mid,'-',''))"
        ),
        {"mid": membership_id},
    )
    return {row[0] for row in rows}


def verify_platform_mfa(
    challenge_id: str, code: str, *, settings: Settings | None = None
) -> dict[str, Any]:
    with db.session() as session:
        # platform 受众的 login 挑战才能过守卫；tenant 挑战在这里被 audience 检查拒绝
        try:
            challenge = pending_challenge(
                session, challenge_id, audience="platform", purpose="login"
            )
        except ServiceError as exc:
            record_auth_failure(
                session,
                realm="platform",
                stage="mfa",
                reason=exc.code,
                target_tenant_id=None,
            )
            session.commit()
            raise
        user = session.execute(select(User).where(User.id == challenge.user_id)).scalar_one()
        membership = session.execute(
            select(PlatformMembership).where(PlatformMembership.id == challenge.subject_id)
        ).scalar_one_or_none()
        if user.disabled or membership is None or membership.status != "active":
            record_auth_failure(
                session,
                realm="platform",
                stage="mfa",
                reason="identity_unavailable",
                target_tenant_id=None,
            )
            session.commit()
            raise ServiceError(sec.INVALID_CREDENTIALS, "身份不可用", status_code=403)
        try:
            secret = keyring(settings).decrypt(
                user.mfa_secret_ref or "", context=f"user-mfa:{user.id}"
            )
        except SecretKeyError as exc:
            record_auth_failure(
                session,
                realm="platform",
                stage="mfa",
                reason="mfa_credential_unavailable",
                target_tenant_id=None,
            )
            session.commit()
            raise ServiceError(sec.SERVICE_UNAVAILABLE, "MFA 凭据不可用", status_code=503) from exc
        if not sec.totp_verify(secret, code):
            locked = record_challenge_failure(session, challenge, commit=False)
            record_auth_failure(
                session,
                realm="platform",
                stage="mfa",
                reason="invalid_code",
                target_tenant_id=None,
            )
            if locked:
                record_auth_failure(
                    session,
                    realm="platform",
                    stage="mfa",
                    reason="challenge_locked",
                    target_tenant_id=None,
                    rate_limited=True,
                )
            session.commit()
            if locked:
                raise ServiceError(
                    sec.CHALLENGE_LOCKED,
                    "错误次数过多，请重新登录",
                    status_code=409,
                )
            raise ServiceError(sec.MFA_CODE_INVALID, "验证码不正确", status_code=401)
        # 挑战消费与平台会话签发同一事务：CAS 同时限定 platform/login 受众，
        # 防止并发下挑战被重复消费或被其他受众的验证路径误消费
        consumed = session.execute(
            text(
                "UPDATE auth_challenges SET status='consumed',consumed_at=:now,updated_at=:now "
                "WHERE challenge_hash=:h AND status='pending' AND purpose='login' "
                "AND audience='platform' AND expires_at>:now"
            ),
            {"h": sec.token_hash(challenge_id), "now": now()},
        )
        if rowcount(consumed) != 1:
            session.rollback()
            raise ServiceError(sec.CHALLENGE_CONSUMED, "挑战已被处理", status_code=409)
        token, view = _issue_platform_session(session, membership)
        return {"token": token, "view": view}


def _issue_platform_session(
    session: Session, membership: PlatformMembership
) -> tuple[str, dict[str, Any]]:
    """挑战消费成功后签发 P 会话并构建视图：与消费 CAS 同事务（调用方尚未 commit）。
    与 tenant issue_session 对称——add/flush/组视图之后统一提交，视图构建失败即整体回滚。"""
    token = sec.new_session_token()
    current = now()
    expires_at = current + timedelta(hours=24)  # 会话时长候选，DEC11 冻结前与 tenant 一致
    ps = PlatformSession(
        id=str(uuid4()),
        platform_membership_id=membership.id,
        token_hash=sec.token_hash(token),
        status="active",
        expires_at=expires_at,
        last_seen_at=current,
        authz_version=membership.authz_version,
        created_at=current,
        updated_at=current,
        version=1,
    )
    session.add(ps)
    session.flush()
    view = _platform_view(session, ps, membership)
    session.commit()
    return token, view


def _platform_view(
    session: Session, ps: PlatformSession, membership: PlatformMembership
) -> dict[str, Any]:
    # PlatformSessionView 字段白名单（契约 §2）：无 tenant_code/membership 身份、无 secret
    return {
        "platform_member_id": membership.id,
        "display_name": membership.display_name,
        "permissions": sorted(platform_permissions(session, membership.id)),
        "authz_version": ps.authz_version,
        "expires_at": iso(ps.expires_at),
        "_session_id": ps.id,
    }


def platform_session_view(token: str) -> dict[str, Any] | None:
    with db.session() as session:
        ps = session.execute(
            select(PlatformSession).where(PlatformSession.token_hash == sec.token_hash(token))
        ).scalar_one_or_none()
        current = now()
        if ps is None or ps.status != "active":
            return None
        if ps.expires_at <= current:
            session.execute(
                text(
                    "UPDATE platform_sessions SET status='expired',updated_at=:now "
                    "WHERE id=UNHEX(REPLACE(:id,'-','')) AND status='active'"
                ),
                {"id": ps.id, "now": current},
            )
            session.commit()
            return None
        membership = session.execute(
            select(PlatformMembership).where(
                PlatformMembership.id == ps.platform_membership_id
            )
        ).scalar_one_or_none()
        user = None
        if membership is not None:
            user = session.execute(
                select(User).where(User.id == membership.user_id)
            ).scalar_one_or_none()
        if (
            membership is None
            or membership.status != "active"
            # 授权版本变化（停用/改角色）即失效：不复活旧授权
            or membership.authz_version != ps.authz_version
            # 用户停用即会话失效（与 login/verify/tenant read_session 同口径）：
            # 否则 users.disabled 落地后 P 会话最长再活一个 TTL
            or user is None
            or user.disabled
        ):
            return None
        session.execute(
            text(
                "UPDATE platform_sessions SET last_seen_at=:now "
                "WHERE id=UNHEX(REPLACE(:id,'-','')) AND status='active'"
            ),
            {"id": ps.id, "now": current},
        )
        session.commit()
        return _platform_view(session, ps, membership)


def platform_logout(token: str) -> None:
    with db.session() as session:
        result = session.execute(
            text(
                "UPDATE platform_sessions SET status='revoked',updated_at=:now "
                "WHERE token_hash=:h AND status='active'"
            ),
            {"h": sec.token_hash(token), "now": now()},
        )
        session.commit()
        if rowcount(result) != 1:
            raise ServiceError(sec.SESSION_REVOKED, "会话已失效", status_code=401)
