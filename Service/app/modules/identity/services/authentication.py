"""Tenant credential resolution, MFA challenges, and login verification."""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.core.errors import RATE_LIMITED
from app.modules.identity import security as sec
from app.modules.identity.auth_failure_audit import record_auth_failure
from app.modules.identity.mfa_secrets import SecretKeyError
from app.modules.identity.models import AuthChallenge, Membership, Tenant, User
from app.modules.identity.repository import permissions
from app.modules.identity.services import throttle
from app.modules.identity.services.common import (
    _ZERO_ID,
    LoginResult,
    ServiceError,
    keyring,
    now,
    rowcount,
)
from app.modules.identity.services.sessions import issue_session

DUMMY_PASSWORD_HASH = sec.hash_password("not-a-real-user-password")


def create_challenge(
    session: Session,
    *,
    user_id: str,
    subject_id: str,
    purpose: str,
    audience: str = "tenant",
    tenant_id: str | None = None,
) -> tuple[str, Any]:
    """签发 5 分钟一次性挑战，返回 (capability, expires_at)。
    配对不变量：audience="tenant" ⇔ tenant_id 非空（租户域挑战）；
    audience="platform" ⇔ tenant_id 为 NULL（模型列注释约定，platform 不归属租户）。
    主体身份统一记 subject_id——tenant 受众是 Membership 主键，platform 受众是
    PlatformMembership 主键，服务层按 audience 解释该列。"""
    challenge_token = str(uuid.uuid4())
    current_time = now()
    expires_at = current_time + timedelta(minutes=5)
    session.add(
        AuthChallenge(
            id=str(uuid.uuid4()),
            user_id=user_id,
            audience=audience,
            tenant_id=tenant_id,
            subject_id=subject_id,
            challenge_hash=sec.token_hash(challenge_token),
            purpose=purpose,
            status="pending",
            attempts=0,
            expires_at=expires_at,
            created_at=current_time,
            updated_at=current_time,
            version=1,
        )
    )
    session.commit()
    return challenge_token, expires_at


def login_tenant(username: str, password: str, tenant_code: str) -> LoginResult:
    with db.session() as session:
        # 以提交的租户+用户名为节流身份：账号不存在同样计数，锁定行为不泄露账号存在性
        identity = f"{tenant_code}|{username.strip().lower()}"
        retry_after = throttle.check(session, "tenant", identity)
        if retry_after is not None:
            tenant = session.execute(
                select(Tenant).where(Tenant.code == tenant_code)
            ).scalar_one_or_none()
            record_auth_failure(
                session,
                realm="tenant",
                stage="password",
                reason="throttle_locked",
                target_tenant_id=tenant.id if tenant is not None else None,
                rate_limited=True,
            )
            session.commit()
            raise ServiceError(
                RATE_LIMITED,
                "尝试次数过多，请稍后再试",
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
        tenant = session.execute(
            select(Tenant).where(Tenant.code == tenant_code)
        ).scalar_one_or_none()
        normalized = username.strip().lower()
        login_name = username.strip()
        user = None
        member = None
        if tenant is not None:
            member = session.execute(
                select(Membership).where(
                    Membership.tenant_id == tenant.id,
                    Membership.login_name == login_name,
                )
            ).scalar_one_or_none()
            if member is not None:
                user = session.execute(
                    select(User).where(User.id == member.user_id)
                ).scalar_one_or_none()
            else:
                user = session.execute(
                    select(User).where(User.email_normalized == normalized)
                ).scalar_one_or_none()
                if user is not None:
                    member = session.execute(
                        select(Membership).where(
                            Membership.tenant_id == tenant.id,
                            Membership.user_id == user.id,
                        )
                    ).scalar_one_or_none()
        else:
            # 租户不存在时补齐查询数，等量化范围限于“租户存在+成员不存在”的 email
            # 兜底链（成员→用户→成员，共 4 条）；成员直接命中路径为 3 条，差值是一条
            # 空索引查询（<1ms），相对 argon2 哑校验的耗时（~100ms 量级）不可测。
            # 三条哨兵查询各走索引（PK 前缀/PK/FK）并与兜底链一一对应，不引入全表扫描
            session.execute(
                select(Membership).where(Membership.tenant_id == _ZERO_ID)
            ).scalar_one_or_none()
            session.execute(select(User).where(User.id == _ZERO_ID)).scalar_one_or_none()
            session.execute(
                select(Membership).where(Membership.user_id == _ZERO_ID)
            ).scalar_one_or_none()
        password_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
        password_ok = sec.verify_password(password_hash, password)
        if tenant is None or user is None or user.disabled or not password_ok:
            if tenant is None:
                reason = "tenant_not_found"
            elif user is None:
                reason = "user_not_found"
            elif user.disabled:
                reason = "user_disabled"
            else:
                reason = "invalid_password"
            throttle.record_failure(session, "tenant", identity, commit=False)
            record_auth_failure(
                session,
                realm="tenant",
                stage="password",
                reason=reason,
                target_tenant_id=tenant.id if tenant is not None else None,
            )
            session.commit()
            raise ServiceError(sec.INVALID_CREDENTIALS, "用户名或密码不正确", status_code=401)
        if member is None or member.status != "active":
            throttle.record_failure(session, "tenant", identity, commit=False)
            record_auth_failure(
                session,
                realm="tenant",
                stage="password",
                reason=(
                    "member_not_found"
                    if member is None
                    else "member_inactive"
                ),
                target_tenant_id=tenant.id,
            )
            session.commit()
            raise ServiceError(sec.INVALID_CREDENTIALS, "用户名或密码不正确", status_code=401)

        current_permissions = permissions(session, tenant.id, member.id)
        is_admin = bool(current_permissions & sec.ADMIN_PERMISSIONS)
        if tenant.status == "archived":
            record_auth_failure(
                session,
                realm="tenant",
                stage="password",
                reason="tenant_archived",
                target_tenant_id=tenant.id,
            )
            session.commit()
            raise ServiceError(sec.TENANT_DISABLED, "租户不可用", status_code=403)
        if tenant.status in {"suspended", "expired"} and not is_admin:
            record_auth_failure(
                session,
                realm="tenant",
                stage="password",
                reason=f"tenant_{tenant.status}",
                target_tenant_id=tenant.id,
            )
            session.commit()
            raise ServiceError(sec.TENANT_DISABLED, "租户不可用", status_code=403)
        if is_admin:
            purpose = "login" if user.mfa_secret_ref else "mfa_enrollment"
            challenge_id, expires_at = create_challenge(
                session,
                user_id=user.id,
                tenant_id=tenant.id,
                subject_id=member.id,
                purpose=purpose,
            )
            # 密码已验证通过：清零该身份的失败计数，锁定只针对连续失败
            throttle.reset(session, "tenant", identity)
            return LoginResult(
                "mfa" if purpose == "login" else "enrollment",
                challenge_id=challenge_id,
                expires_at=expires_at,
            )
        throttle.reset(session, "tenant", identity)
        # 非管理员直登免 MFA（P1 口径），签发的会话因此未验证：切管理员上下文前
        # 必须补 step-up（DEC11 ②），该标记只写在这一行会话上
        return LoginResult(
            "session",
            session=issue_session(session, user, tenant, member, mfa_verified=False),
        )


def expire_challenge(session: Session, challenge: AuthChallenge) -> None:
    session.execute(
        text(
            "UPDATE auth_challenges SET status='expired',pending_secret_ref=NULL,updated_at=:now "
            "WHERE id=UNHEX(REPLACE(:id,'-','')) AND status='pending'"
        ),
        {"id": challenge.id, "now": now()},
    )
    session.commit()


def record_challenge_failure(
    session: Session,
    challenge: AuthChallenge,
    *,
    commit: bool = True,
) -> bool:
    current_time = now()
    updated = session.execute(
        text(
            "UPDATE auth_challenges SET "
            "status=CASE WHEN attempts>=4 THEN 'locked' ELSE status END, "
            "pending_secret_ref=CASE WHEN attempts>=4 THEN NULL ELSE pending_secret_ref END, "
            "attempts=attempts+1,updated_at=:now "
            "WHERE id=UNHEX(REPLACE(:id,'-','')) AND status='pending' AND expires_at>:now"
        ),
        {"id": challenge.id, "now": current_time},
    )
    if rowcount(updated) != 1:
        session.rollback()
        raise ServiceError(sec.CHALLENGE_CONSUMED, "挑战已被处理", status_code=409)
    if commit:
        session.commit()
    session.refresh(challenge)
    locked = challenge.attempts >= 5
    if commit and locked:
        raise ServiceError(sec.CHALLENGE_LOCKED, "错误次数过多，请重新登录", status_code=409)
    return locked


def pending_challenge(
    session: Session, capability: str, *, audience: str, purpose: str, label: str = "挑战"
) -> AuthChallenge:
    """按 capability 哈希取挑战并统一做 audience/purpose/状态/过期守卫。
    tenant 登录验证（verify_mfa）、platform 登录验证（verify_platform_mfa）与
    tenant/platform 绑定验证（start/confirm_enrollment）共用同一条守卫链，拒绝语义和
    状态码完全一致；label 只保留各入口既有对外文案（登录验证“挑战…”，绑定“绑定挑战…”）。"""
    challenge = session.execute(
        select(AuthChallenge).where(AuthChallenge.challenge_hash == sec.token_hash(capability))
    ).scalar_one_or_none()
    if challenge is None or challenge.audience != audience or challenge.purpose != purpose:
        raise ServiceError(sec.CHALLENGE_EXPIRED, f"{label}不存在或已过期", status_code=409)
    if challenge.status == "locked":
        raise ServiceError(sec.CHALLENGE_LOCKED, "错误次数过多，请重新登录", status_code=409)
    if challenge.status == "consumed":
        raise ServiceError(sec.CHALLENGE_CONSUMED, f"{label}已被处理", status_code=409)
    if challenge.status != "pending":
        raise ServiceError(sec.CHALLENGE_EXPIRED, f"{label}不存在或已过期", status_code=409)
    if challenge.expires_at <= now():
        expire_challenge(session, challenge)
        raise ServiceError(sec.CHALLENGE_EXPIRED, f"{label}不存在或已过期", status_code=409)
    return challenge


def verify_mfa(
    challenge_id: str, code: str, *, settings: Settings | None = None
) -> dict[str, Any]:
    with db.session() as session:
        challenge_row = session.execute(
            select(AuthChallenge).where(
                AuthChallenge.challenge_hash == sec.token_hash(challenge_id)
            )
        ).scalar_one_or_none()
        target_tenant_id = (
            challenge_row.tenant_id if challenge_row is not None else None
        )
        try:
            challenge = pending_challenge(
                session, challenge_id, audience="tenant", purpose="login"
            )
        except ServiceError as exc:
            record_auth_failure(
                session,
                realm="tenant",
                stage="mfa",
                reason=exc.code,
                target_tenant_id=target_tenant_id,
            )
            session.commit()
            raise
        user = session.execute(select(User).where(User.id == challenge.user_id)).scalar_one()
        member = session.execute(
            select(Membership).where(
                Membership.tenant_id == challenge.tenant_id,
                Membership.id == challenge.subject_id,
            )
        ).scalar_one_or_none()
        tenant = session.execute(
            select(Tenant).where(Tenant.id == challenge.tenant_id)
        ).scalar_one_or_none()
        if user.disabled or member is None or member.status != "active" or tenant is None:
            record_auth_failure(
                session,
                realm="tenant",
                stage="mfa",
                reason="identity_unavailable",
                target_tenant_id=challenge.tenant_id,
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
                realm="tenant",
                stage="mfa",
                reason="mfa_credential_unavailable",
                target_tenant_id=challenge.tenant_id,
            )
            session.commit()
            raise ServiceError(sec.SERVICE_UNAVAILABLE, "MFA 凭据不可用", status_code=503) from exc
        if not sec.totp_verify(secret, code):
            locked = record_challenge_failure(session, challenge, commit=False)
            record_auth_failure(
                session,
                realm="tenant",
                stage="mfa",
                reason="invalid_code",
                target_tenant_id=challenge.tenant_id,
            )
            if locked:
                record_auth_failure(
                    session,
                    realm="tenant",
                    stage="mfa",
                    reason="challenge_locked",
                    target_tenant_id=challenge.tenant_id,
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
        consumed = session.execute(
            text(
                "UPDATE auth_challenges SET status='consumed',consumed_at=:now,updated_at=:now "
                "WHERE challenge_hash=:challenge_hash AND status='pending' "
                "AND purpose='login' AND expires_at>:now"
            ),
            {"challenge_hash": sec.token_hash(challenge_id), "now": now()},
        )
        if rowcount(consumed) != 1:
            session.rollback()
            raise ServiceError(sec.CHALLENGE_CONSUMED, "挑战已被处理", status_code=409)
        # 管理员 MFA 验证通过即视为已完成二次验证（P1：管理员登录必 MFA），
        # 签发即 mfa_verified=1——后续切管理员目标无需再 step-up
        issued = issue_session(
            session, user, tenant, member, mfa_verified=True, commit=False
        )
        session.commit()
        return issued
