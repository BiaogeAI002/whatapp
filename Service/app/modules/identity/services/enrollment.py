"""First-time tenant MFA enrollment use cases."""

from sqlalchemy import select, text

from app import db
from app.core.config import Settings
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyError
from app.modules.identity.models import AuthChallenge, Membership, User
from app.modules.identity.services.authentication import (
    expire_challenge,
    record_challenge_failure,
)
from app.modules.identity.services.common import ServiceError, iso, keyring, now, rowcount


def start_enrollment(
    challenge_id: str, *, settings: Settings | None = None
) -> dict[str, str]:
    with db.session() as session:
        challenge = session.execute(
            select(AuthChallenge).where(
                AuthChallenge.challenge_hash == sec.token_hash(challenge_id)
            )
        ).scalar_one_or_none()
        current_time = now()
        if (
            challenge is None
            or challenge.audience != "tenant"
            or challenge.purpose != "mfa_enrollment"
        ):
            raise ServiceError(sec.CHALLENGE_EXPIRED, "绑定挑战不存在或已过期", status_code=409)
        if challenge.status == "locked":
            raise ServiceError(sec.CHALLENGE_LOCKED, "错误次数过多，请重新登录", status_code=409)
        if challenge.status == "consumed":
            raise ServiceError(sec.CHALLENGE_CONSUMED, "绑定挑战已被处理", status_code=409)
        if challenge.status != "pending":
            raise ServiceError(sec.CHALLENGE_EXPIRED, "绑定挑战不存在或已过期", status_code=409)
        if challenge.expires_at <= current_time:
            expire_challenge(session, challenge)
            raise ServiceError(sec.CHALLENGE_EXPIRED, "绑定挑战不存在或已过期", status_code=409)
        user = session.execute(
            select(User).where(User.id == challenge.user_id)
        ).scalar_one_or_none()
        member = session.execute(
            select(Membership).where(
                Membership.tenant_id == challenge.tenant_id,
                Membership.id == challenge.subject_id,
            )
        ).scalar_one_or_none()
        if user is None or member is None or user.disabled or member.status != "active":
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
    enrollment_id: str, code: str, *, settings: Settings | None = None
) -> None:
    with db.session() as session:
        challenge = session.execute(
            select(AuthChallenge).where(
                AuthChallenge.challenge_hash == sec.token_hash(enrollment_id)
            )
        ).scalar_one_or_none()
        current_time = now()
        if (
            challenge is None
            or challenge.audience != "tenant"
            or challenge.purpose != "mfa_enrollment"
        ):
            raise ServiceError(sec.CHALLENGE_EXPIRED, "绑定挑战不存在或已过期", status_code=409)
        if challenge.status == "locked":
            raise ServiceError(sec.CHALLENGE_LOCKED, "错误次数过多，请重新登录", status_code=409)
        if challenge.status == "consumed":
            raise ServiceError(sec.CHALLENGE_CONSUMED, "绑定挑战已被处理", status_code=409)
        if challenge.status != "pending":
            raise ServiceError(sec.CHALLENGE_EXPIRED, "绑定挑战不存在或已过期", status_code=409)
        if challenge.expires_at <= current_time:
            expire_challenge(session, challenge)
            raise ServiceError(sec.CHALLENGE_EXPIRED, "绑定挑战不存在或已过期", status_code=409)
        user = session.execute(
            select(User).where(User.id == challenge.user_id)
        ).scalar_one_or_none()
        member = session.execute(
            select(Membership).where(
                Membership.tenant_id == challenge.tenant_id,
                Membership.id == challenge.subject_id,
            )
        ).scalar_one_or_none()
        if user is None or member is None or user.disabled or member.status != "active":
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
