"""First-time MFA enrollment use cases (tenant/platform audiences, never interchangeable)."""

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyError
from app.modules.identity.models import AuthChallenge, Membership, PlatformMembership, User
from app.modules.identity.services.authentication import (
    pending_challenge,
    record_challenge_failure,
)
from app.modules.identity.services.common import ServiceError, iso, keyring, now, rowcount


def _enrollment_active_user(session: Session, challenge: AuthChallenge) -> User | None:
    """绑定挑战主体必须仍可用：用户未停用且其在对应受众下的成员关系为 active 时
    返回该 user（调用方后续要用它拼 otpauth_uri/写 mfa_secret_ref），否则返回 None。
    platform 受众核对 PlatformMembership（不归属租户，tenant_id 为 NULL）；
    tenant 受众核对租户范围内的 Membership，防止跨租户主体冒用绑定。"""
    user = session.execute(select(User).where(User.id == challenge.user_id)).scalar_one_or_none()
    if user is None or user.disabled:
        return None
    if challenge.audience == "platform":
        membership = session.execute(
            select(PlatformMembership).where(PlatformMembership.id == challenge.subject_id)
        ).scalar_one_or_none()
        if membership is None or membership.status != "active":
            return None
        return user
    member = session.execute(
        select(Membership).where(
            Membership.tenant_id == challenge.tenant_id,
            Membership.id == challenge.subject_id,
        )
    ).scalar_one_or_none()
    if member is None or member.status != "active":
        return None
    return user


def start_enrollment(
    challenge_id: str, *, audience: str = "tenant", settings: Settings | None = None
) -> dict[str, str]:
    with db.session() as session:
        # 绑定入口与登录验证共用同一条守卫链（audience/purpose/状态/期限语义一致），
        # label 保留“绑定挑战…”对外文案；audience 参数让 platform 绑定走同一实现
        challenge = pending_challenge(
            session,
            challenge_id,
            audience=audience,
            purpose="mfa_enrollment",
            label="绑定挑战",
        )
        current_time = now()
        user = _enrollment_active_user(session, challenge)
        if user is None:
            raise ServiceError(sec.CHALLENGE_EXPIRED, "绑定挑战身份不可用", status_code=409)
        if challenge.pending_secret_ref:
            raise ServiceError(
                sec.STATE_CONFLICT,
                "绑定 URI 已展示；请重新登录获取新的绑定挑战",
                status_code=409,
            )
        secret = sec.new_totp_secret()
        encrypted = keyring(settings).encrypt(secret, context=f"challenge-mfa:{challenge.id}")
        result = session.execute(
            text(
                "UPDATE auth_challenges SET pending_secret_ref=:secret,updated_at=:now "
                "WHERE id=UNHEX(REPLACE(:id,'-','')) AND purpose='mfa_enrollment' "
                "AND status='pending' AND pending_secret_ref IS NULL AND expires_at>:now"
            ),
            {"secret": encrypted, "id": challenge.id, "now": current_time},
        )
        if rowcount(result) != 1:
            session.rollback()
            raise ServiceError(sec.STATE_CONFLICT, "绑定挑战已由另一个请求处理", status_code=409)
        session.commit()
        return {
            "enrollment_id": challenge_id,
            "otpauth_uri": sec.totp_uri("WS Platform", user.email_normalized, secret),
            "expires_at": iso(challenge.expires_at),
        }


def confirm_enrollment(
    enrollment_id: str, code: str, *, audience: str = "tenant", settings: Settings | None = None
) -> None:
    with db.session() as session:
        # 确认入口同样共享守卫链：audience 参数化后 platform 绑定确认复用本实现
        challenge = pending_challenge(
            session,
            enrollment_id,
            audience=audience,
            purpose="mfa_enrollment",
            label="绑定挑战",
        )
        current_time = now()
        user = _enrollment_active_user(session, challenge)
        if user is None:
            raise ServiceError(sec.CHALLENGE_EXPIRED, "绑定挑战身份不可用", status_code=409)
        try:
            pending_secret = keyring(settings).decrypt(
                challenge.pending_secret_ref or "", context=f"challenge-mfa:{challenge.id}"
            )
        except SecretKeyError as exc:
            raise ServiceError(sec.SERVICE_UNAVAILABLE, "MFA 凭据不可用", status_code=503) from exc
        if not sec.totp_verify(pending_secret, code):
            record_challenge_failure(session, challenge)
            raise ServiceError(sec.MFA_CODE_INVALID, "验证码不正确", status_code=401)
        stored_secret = keyring(settings).encrypt(pending_secret, context=f"user-mfa:{user.id}")
        result = session.execute(
            text(
                "UPDATE auth_challenges SET status='consumed',consumed_at=:now,"
                "pending_secret_ref=NULL,updated_at=:now "
                "WHERE id=UNHEX(REPLACE(:id,'-','')) AND status='pending' "
                "AND purpose='mfa_enrollment' AND expires_at>:now"
            ),
            {"id": challenge.id, "now": current_time},
        )
        if rowcount(result) != 1:
            session.rollback()
            raise ServiceError(sec.CHALLENGE_CONSUMED, "绑定挑战已被处理", status_code=409)
        updated = session.execute(
            text(
                "UPDATE users SET mfa_secret_ref=:secret,updated_at=:now "
                "WHERE id=UNHEX(REPLACE(:id,'-','')) AND mfa_secret_ref IS NULL"
            ),
            {"secret": stored_secret, "id": user.id, "now": current_time},
        )
        if rowcount(updated) != 1:
            session.rollback()
            raise ServiceError(sec.STATE_CONFLICT, "用户状态已变更", status_code=409)
        session.commit()
