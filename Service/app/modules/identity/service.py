"""Tenant M-face identity use cases; all permissions come from current database state."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import bindparam, select, text
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.core.errors import AppError
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyError, SecretKeyring
from app.modules.identity.models import (
    AuthChallenge,
    AuthSession,
    MemberRole,
    Membership,
    Tenant,
    User,
)

_DUMMY_PASSWORD_HASH = sec.hash_password("not-a-real-user-password")


class ServiceError(AppError):
    """Domain errors translated by the shared error envelope handler."""


class LoginResult:
    def __init__(
        self,
        kind: str,
        *,
        session: dict[str, Any] | None = None,
        challenge_id: str | None = None,
        expires_at: datetime | None = None,
    ) -> None:
        self.kind = kind
        self.session = session
        self.challenge_id = challenge_id
        self.expires_at = expires_at


def _rowcount(result: Any) -> int:
    return int(result.rowcount)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _keyring(settings: Settings | None = None) -> SecretKeyring:
    try:
        return SecretKeyring.from_settings(settings or Settings())
    except (SecretKeyError, TypeError, ValueError) as exc:
        raise ServiceError(
            sec.SERVICE_UNAVAILABLE,
            "MFA 凭据服务不可用",
            status_code=503,
        ) from exc


def _permissions(session: Session, tenant_id: str, member_id: str) -> set[str]:
    rows = session.execute(
        text(
            "SELECT DISTINCT rp.permission_code FROM member_roles mr "
            "JOIN roles r ON r.tenant_id=mr.tenant_id AND r.id=mr.role_id AND r.enabled=1 "
            "JOIN role_permissions rp ON rp.tenant_id=r.tenant_id AND rp.role_id=r.id "
            "WHERE mr.tenant_id=UNHEX(REPLACE(:tenant_id,'-','')) "
            "AND mr.membership_id=UNHEX(REPLACE(:member_id,'-',''))"
        ),
        {"tenant_id": tenant_id, "member_id": member_id},
    )
    return {row[0] for row in rows}


def effective_session_mode(
    tenant_status: str, permissions: set[str], current_mode: str
) -> str | None:
    """Block suspended tenants for non-admins and never auto-escalate restricted sessions."""
    if tenant_status == "archived":
        return None
    tenant_blocked = tenant_status in {"suspended", "expired"}
    if current_mode == "restricted":
        return "restricted"
    if not tenant_blocked:
        return "normal"
    if permissions & sec.ADMIN_PERMISSIONS:
        return "restricted"
    return None


def _session_view(
    session: Session,
    auth_session: AuthSession,
    tenant: Tenant,
    member: Membership,
) -> dict[str, Any]:
    permissions = _permissions(session, tenant.id, member.id)
    if auth_session.access_mode == "restricted":
        permissions.intersection_update(sec.RESTRICTED_ALLOWED_PERMISSIONS)
    if permissions:
        menu_query = text(
            "SELECT code,parent_code,route_name,permission_code,sort FROM menus "
            "WHERE permission_code IS NULL OR permission_code IN :permissions ORDER BY sort"
        ).bindparams(bindparam("permissions", expanding=True))
        menus = session.execute(menu_query, {"permissions": sorted(permissions)}).all()
    else:
        menus = session.execute(
            text(
                "SELECT code,parent_code,route_name,permission_code,sort FROM menus "
                "WHERE permission_code IS NULL ORDER BY sort"
            )
        ).all()
    role_ids = (
        session.execute(
            select(MemberRole.role_id).where(
                MemberRole.tenant_id == member.tenant_id,
                MemberRole.membership_id == member.id,
            )
        )
        .scalars()
        .all()
    )
    return {
        "member": {
            "id": member.id,
            "display_name": member.display_name,
            "organization_id": member.organization_id,
            "status": member.status,
            "role_ids": role_ids,
            "version": member.version,
        },
        "tenant_code": tenant.code,
        "permissions": sorted(permissions),
        "menus": [dict(row._mapping) for row in menus],
        "expires_at": _iso(auth_session.expires_at),
        "access_mode": auth_session.access_mode,
        "authz_version": auth_session.authz_version,
        "_session_id": auth_session.id,
    }


def _create_challenge(
    session: Session,
    *,
    user_id: str,
    tenant_id: str,
    member_id: str,
    purpose: str,
) -> tuple[str, datetime]:
    # The returned UUID is a one-time pre-auth capability; only its hash is stored.
    challenge_token = str(uuid.uuid4())
    now = _now()
    expires_at = now + timedelta(minutes=5)
    session.add(
        AuthChallenge(
            id=str(uuid.uuid4()),
            user_id=user_id,
            audience="tenant",
            tenant_id=tenant_id,
            subject_id=member_id,
            challenge_hash=sec.token_hash(challenge_token),
            purpose=purpose,
            status="pending",
            attempts=0,
            expires_at=expires_at,
            created_at=now,
            updated_at=now,
            version=1,
        )
    )
    session.commit()
    return challenge_token, expires_at


def login_tenant(username: str, password: str, tenant_code: str) -> LoginResult:
    with db.session() as session:
        tenant = session.execute(
            select(Tenant).where(Tenant.code == tenant_code)
        ).scalar_one_or_none()
        normalized = username.strip().lower()
        login_name = username.strip()
        user = None
        member = None
        if tenant is not None:
            # Resolve the tenant-local login name first. A login name may equal
            # another tenant's/global user's email and must not bind that identity.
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
        password_hash = user.password_hash if user is not None else _DUMMY_PASSWORD_HASH
        password_ok = sec.verify_password(password_hash, password)
        if tenant is None or user is None or user.disabled or not password_ok:
            raise ServiceError(sec.INVALID_CREDENTIALS, "用户名或密码不正确", status_code=401)
        if member is None or member.status != "active":
            raise ServiceError(sec.INVALID_CREDENTIALS, "用户名或密码不正确", status_code=401)

        permissions = _permissions(session, tenant.id, member.id)
        is_admin = bool(permissions & sec.ADMIN_PERMISSIONS)
        if tenant.status == "archived":
            raise ServiceError(sec.TENANT_DISABLED, "租户不可用", status_code=403)
        if tenant.status in {"suspended", "expired"} and not is_admin:
            raise ServiceError(sec.TENANT_DISABLED, "租户不可用", status_code=403)
        if is_admin:
            purpose = "login" if user.mfa_secret_ref else "mfa_enrollment"
            challenge_id, expires_at = _create_challenge(
                session,
                user_id=user.id,
                tenant_id=tenant.id,
                member_id=member.id,
                purpose=purpose,
            )
            return LoginResult(
                "mfa" if purpose == "login" else "enrollment",
                challenge_id=challenge_id,
                expires_at=expires_at,
            )
        issued = _issue_session(session, user, tenant, member)
        return LoginResult("session", session=issued)


def _issue_session(
    session: Session,
    user: User,
    tenant: Tenant,
    member: Membership,
    *,
    commit: bool = True,
) -> dict[str, Any]:
    if tenant.status == "archived":
        raise ServiceError(sec.TENANT_DISABLED, "租户不可用", status_code=403)
    token = sec.new_session_token()
    session_id = str(uuid.uuid4())
    now = _now()
    expires_at = now + timedelta(hours=24)
    auth_session = AuthSession(
        tenant_id=tenant.id,
        id=session_id,
        user_id=user.id,
        membership_id=member.id,
        token_hash=sec.token_hash(token),
        status="active",
        expires_at=expires_at,
        last_seen_at=now,
        authz_version=member.authz_version,
        access_mode="restricted"
        if tenant.status in {"suspended", "expired"}
        else "normal",
        created_at=now,
        updated_at=now,
        version=1,
    )
    session.add(auth_session)
    session.flush()
    issued = {
        "token": token,
        "view": _session_view(session, auth_session, tenant, member),
    }
    if commit:
        session.commit()
    return issued


def mfa_verify(challenge_id: str, code: str, *, settings: Settings | None = None) -> dict[str, Any]:
    with db.session() as session:
        # Resolve the client capability by its digest; the database row ID stays internal.
        challenge = session.execute(
            select(AuthChallenge).where(
                AuthChallenge.challenge_hash == sec.token_hash(challenge_id)
            )
        ).scalar_one_or_none()
        if challenge is None or challenge.audience != "tenant" or challenge.purpose != "login":
            raise ServiceError(sec.CHALLENGE_EXPIRED, "挑战不存在或已过期", status_code=409)
        if challenge.status == "locked":
            raise ServiceError(sec.CHALLENGE_LOCKED, "错误次数过多，请重新登录", status_code=409)
        if challenge.status == "consumed":
            raise ServiceError(sec.CHALLENGE_CONSUMED, "挑战已被处理", status_code=409)
        if challenge.status != "pending":
            raise ServiceError(sec.CHALLENGE_EXPIRED, "挑战不存在或已过期", status_code=409)
        if challenge.expires_at <= _now():
            _expire_challenge(session, challenge)
            raise ServiceError(sec.CHALLENGE_EXPIRED, "挑战不存在或已过期", status_code=409)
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
            raise ServiceError(sec.INVALID_CREDENTIALS, "身份不可用", status_code=403)
        try:
            secret = _keyring(settings).decrypt(
                user.mfa_secret_ref or "",
                context=f"user-mfa:{user.id}",
            )
        except SecretKeyError as exc:
            raise ServiceError(
                sec.SERVICE_UNAVAILABLE, "MFA 凭据不可用", status_code=503
            ) from exc

        if not sec.totp_verify(secret, code):
            _record_challenge_failure(session, challenge)
            raise ServiceError(sec.MFA_CODE_INVALID, "验证码不正确", status_code=401)
        consumed = session.execute(
            text(
                "UPDATE auth_challenges SET status='consumed',consumed_at=:now,updated_at=:now "
                "WHERE challenge_hash=:challenge_hash AND status='pending' "
                "AND purpose='login' AND expires_at>:now"
            ),
            {"challenge_hash": sec.token_hash(challenge_id), "now": _now()},
        )
        if _rowcount(consumed) != 1:
            session.rollback()
            raise ServiceError(sec.CHALLENGE_CONSUMED, "挑战已被处理", status_code=409)
        issued = _issue_session(session, user, tenant, member, commit=False)
        session.commit()
        return issued


def _record_challenge_failure(session: Session, challenge: AuthChallenge) -> None:
    now = _now()
    updated = session.execute(
        text(
            "UPDATE auth_challenges SET "
            "status=CASE WHEN attempts>=4 THEN 'locked' ELSE status END, "
            "pending_secret_ref=CASE WHEN attempts>=4 THEN NULL ELSE pending_secret_ref END, "
            "attempts=attempts+1,updated_at=:now "
            "WHERE id=UNHEX(REPLACE(:id,'-','')) AND status='pending' AND expires_at>:now"
        ),
        {"id": challenge.id, "now": now},
    )
    if _rowcount(updated) != 1:
        session.rollback()
        raise ServiceError(sec.CHALLENGE_CONSUMED, "挑战已被处理", status_code=409)
    session.commit()
    session.refresh(challenge)
    if challenge.attempts >= 5:
        raise ServiceError(sec.CHALLENGE_LOCKED, "错误次数过多，请重新登录", status_code=409)


def _expire_challenge(session: Session, challenge: AuthChallenge) -> None:
    """Expired one-time challenges lose pending TOTP material immediately."""
    session.execute(
        text(
            "UPDATE auth_challenges SET status='expired',pending_secret_ref=NULL,updated_at=:now "
            "WHERE id=UNHEX(REPLACE(:id,'-','')) AND status='pending'"
        ),
        {"id": challenge.id, "now": _now()},
    )
    session.commit()


def session_view(token: str) -> dict[str, Any] | None:
    with db.session() as session:
        auth_session = session.execute(
            select(AuthSession).where(AuthSession.token_hash == sec.token_hash(token))
        ).scalar_one_or_none()
        now = _now()
        if auth_session is None or auth_session.status != "active":
            return None
        if auth_session.expires_at <= now:
            session.execute(
                text(
                    "UPDATE auth_sessions SET status='expired',updated_at=:now "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND id=UNHEX(REPLACE(:id,'-','')) AND status='active'"
                ),
                {"tenant": auth_session.tenant_id, "id": auth_session.id, "now": now},
            )
            session.commit()
            return None
        member = session.execute(
            select(Membership).where(
                Membership.tenant_id == auth_session.tenant_id,
                Membership.id == auth_session.membership_id,
            )
        ).scalar_one_or_none()
        tenant = session.execute(
            select(Tenant).where(Tenant.id == auth_session.tenant_id)
        ).scalar_one_or_none()
        user = session.execute(
            select(User).where(User.id == auth_session.user_id)
        ).scalar_one_or_none()
        if (
            member is None
            or member.status != "active"
            or tenant is None
            or user is None
            or user.disabled
            or member.authz_version != auth_session.authz_version
        ):
            return None
        current_permissions = _permissions(session, tenant.id, member.id)
        mode = effective_session_mode(
            tenant.status, current_permissions, auth_session.access_mode
        )
        if mode is None:
            return None
        if mode != auth_session.access_mode:
            session.execute(
                text(
                    "UPDATE auth_sessions SET access_mode=:mode,updated_at=:now "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND id=UNHEX(REPLACE(:id,'-','')) AND status='active'"
                ),
                {
                    "mode": mode,
                    "now": now,
                    "tenant": auth_session.tenant_id,
                    "id": auth_session.id,
                },
            )
            session.commit()
            auth_session.access_mode = mode
        session.execute(
            text(
                "UPDATE auth_sessions SET last_seen_at=:now "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-','')) AND status='active'"
            ),
            {"tenant": auth_session.tenant_id, "id": auth_session.id, "now": now},
        )
        session.commit()
        return _session_view(session, auth_session, tenant, member)


def logout(token: str) -> None:
    with db.session() as session:
        result = session.execute(
            text(
                "UPDATE auth_sessions SET status='revoked',updated_at=:now "
                "WHERE token_hash=:token_hash AND status='active'"
            ),
            {"token_hash": sec.token_hash(token), "now": _now()},
        )
        session.commit()
        if _rowcount(result) != 1:
            raise ServiceError(sec.SESSION_REVOKED, "会话已失效", status_code=401)


def start_mfa_enrollment(challenge_id: str, *, settings: Settings | None = None) -> dict[str, str]:
    with db.session() as session:
        challenge = session.execute(
            select(AuthChallenge).where(
                AuthChallenge.challenge_hash == sec.token_hash(challenge_id)
            )
        ).scalar_one_or_none()
        now = _now()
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
        if challenge.expires_at <= now:
            _expire_challenge(session, challenge)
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
        encrypted = _keyring(settings).encrypt(secret, context=f"challenge-mfa:{challenge.id}")
        result = session.execute(
            text(
                "UPDATE auth_challenges SET pending_secret_ref=:secret,updated_at=:now "
                "WHERE id=UNHEX(REPLACE(:id,'-','')) AND purpose='mfa_enrollment' "
                "AND status='pending' AND pending_secret_ref IS NULL AND expires_at>:now"
            ),
            {"secret": encrypted, "id": challenge.id, "now": now},
        )
        if _rowcount(result) != 1:
            session.rollback()
            raise ServiceError(
                sec.STATE_CONFLICT,
                "绑定挑战已由另一个请求处理",
                status_code=409,
            )
        session.commit()
        return {
            "enrollment_id": challenge_id,
            "otpauth_uri": sec.totp_uri("WS Platform", user.email_normalized, secret),
            "expires_at": _iso(challenge.expires_at),
        }


def confirm_mfa_enrollment(
    enrollment_id: str, code: str, *, settings: Settings | None = None
) -> None:
    with db.session() as session:
        challenge = session.execute(
            select(AuthChallenge).where(
                AuthChallenge.challenge_hash == sec.token_hash(enrollment_id)
            )
        ).scalar_one_or_none()
        now = _now()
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
        if challenge.expires_at <= now:
            _expire_challenge(session, challenge)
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
            pending_secret = _keyring(settings).decrypt(
                challenge.pending_secret_ref or "",
                context=f"challenge-mfa:{challenge.id}",
            )
        except SecretKeyError as exc:
            raise ServiceError(
                sec.SERVICE_UNAVAILABLE, "MFA 凭据不可用", status_code=503
            ) from exc
        if not sec.totp_verify(pending_secret, code):
            _record_challenge_failure(session, challenge)
            raise ServiceError(sec.MFA_CODE_INVALID, "验证码不正确", status_code=401)

        stored_secret = _keyring(settings).encrypt(pending_secret, context=f"user-mfa:{user.id}")
        result = session.execute(
            text(
                "UPDATE auth_challenges SET status='consumed',consumed_at=:now,"
                "pending_secret_ref=NULL,updated_at=:now "
                "WHERE id=UNHEX(REPLACE(:id,'-','')) AND status='pending' "
                "AND purpose='mfa_enrollment' AND expires_at>:now"
            ),
            {"id": challenge.id, "now": now},
        )
        if _rowcount(result) != 1:
            session.rollback()
            raise ServiceError(sec.CHALLENGE_CONSUMED, "绑定挑战已被处理", status_code=409)
        updated = session.execute(
            text(
                "UPDATE users SET mfa_secret_ref=:secret,updated_at=:now "
                "WHERE id=UNHEX(REPLACE(:id,'-','')) AND mfa_secret_ref IS NULL"
            ),
            {
                "secret": stored_secret,
                "id": user.id,
                "now": now,
            },
        )
        if _rowcount(updated) != 1:
            session.rollback()
            raise ServiceError(sec.STATE_CONFLICT, "用户状态已变更", status_code=409)
        session.commit()


def rotate_mfa_secrets(
    *, settings: Settings | None = None, batch_size: int = 100
) -> dict[str, int]:
    """Re-encrypt old-key values and report whether an old key is still referenced."""
    if not 1 <= batch_size <= 1000:
        raise ValueError("batch_size must be between 1 and 1000")
    keyring = _keyring(settings)
    user_count = 0
    challenge_count = 0
    with db.session() as session:
        now = _now()
        expired = session.execute(
            text(
                "UPDATE auth_challenges SET "
                "status=CASE WHEN status='pending' THEN 'expired' ELSE status END,"
                "pending_secret_ref=NULL,updated_at=:now "
                "WHERE pending_secret_ref IS NOT NULL "
                "AND (status<>'pending' OR expires_at<=:now)"
            ),
            {"now": now},
        )
        users = (
            session.execute(
                select(User)
                .where(User.mfa_secret_ref.is_not(None))
                .where(User.mfa_secret_ref.not_like(f"enc:v1:{keyring.active_key_id}:%"))
                .order_by(User.id)
                .limit(batch_size)
            )
            .scalars()
            .all()
        )
        for user in users:
            old_envelope = user.mfa_secret_ref
            if old_envelope is None:
                continue
            replacement = keyring.rotate(
                old_envelope,
                context=f"user-mfa:{user.id}",
            )
            if replacement == old_envelope:
                continue
            updated = session.execute(
                text(
                    "UPDATE users SET mfa_secret_ref=:replacement,updated_at=:now "
                    "WHERE id=UNHEX(REPLACE(:id,'-','')) AND BINARY mfa_secret_ref=BINARY :old"
                ),
                {
                    "replacement": replacement,
                    "now": _now(),
                    "id": user.id,
                    "old": old_envelope,
                },
            )
            user_count += _rowcount(updated)

        pending = (
            session.execute(
                select(AuthChallenge)
                .where(
                    AuthChallenge.status == "pending",
                    AuthChallenge.pending_secret_ref.is_not(None),
                )
                .where(
                    AuthChallenge.pending_secret_ref.not_like(f"enc:v1:{keyring.active_key_id}:%"),
                    AuthChallenge.expires_at > now,
                )
                .order_by(AuthChallenge.id)
                .limit(batch_size)
            )
            .scalars()
            .all()
        )
        for challenge in pending:
            old_envelope = challenge.pending_secret_ref
            if old_envelope is None:
                continue
            replacement = keyring.rotate(
                old_envelope,
                context=f"challenge-mfa:{challenge.id}",
            )
            if replacement == old_envelope:
                continue
            updated = session.execute(
                text(
                    "UPDATE auth_challenges SET pending_secret_ref=:replacement,updated_at=:now "
                    "WHERE id=UNHEX(REPLACE(:id,'-','')) AND status='pending' "
                    "AND BINARY pending_secret_ref=BINARY :old"
                ),
                {
                    "replacement": replacement,
                    "now": _now(),
                    "id": challenge.id,
                    "old": old_envelope,
                },
            )
            challenge_count += _rowcount(updated)
        active_pattern = f"enc:v1:{keyring.active_key_id}:%"
        users_remaining = session.execute(
            text(
                "SELECT COUNT(*) FROM users WHERE mfa_secret_ref IS NOT NULL "
                "AND BINARY mfa_secret_ref NOT LIKE BINARY :active_pattern"
            ),
            {"active_pattern": active_pattern},
        ).scalar_one()
        challenges_remaining = session.execute(
            text(
                "SELECT COUNT(*) FROM auth_challenges "
                "WHERE pending_secret_ref IS NOT NULL "
                "AND BINARY pending_secret_ref NOT LIKE BINARY :active_pattern"
            ),
            {"active_pattern": active_pattern},
        ).scalar_one()
        session.commit()
    return {
        "users_rotated": user_count,
        "challenges_rotated": challenge_count,
        "expired_challenges_cleared": _rowcount(expired),
        "users_remaining": int(users_remaining),
        "challenges_remaining": int(challenges_remaining),
    }


def rotate_mfa_secrets_cli() -> int:
    """Operational entry point: rotate one bounded batch and print only counts."""
    result = rotate_mfa_secrets(settings=Settings())
    print(
        f"users_rotated={result['users_rotated']} "
        f"challenges_rotated={result['challenges_rotated']} "
        f"expired_challenges_cleared={result['expired_challenges_cleared']} "
        f"users_remaining={result['users_remaining']} "
        f"challenges_remaining={result['challenges_remaining']}"
    )
    if result["users_remaining"] or result["challenges_remaining"]:
        return 2
    return 0
