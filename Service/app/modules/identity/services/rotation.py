"""MFA envelope rotation, stale-challenge cleanup, and inventory reporting."""

from sqlalchemy import select, text

from app import db
from app.core.config import Settings
from app.modules.identity.mfa_secrets import SecretKeyError
from app.modules.identity.models import AuthChallenge, User
from app.modules.identity.services.common import keyring, now, rowcount


def rotate_mfa_secrets(
    *, settings: Settings | None = None, batch_size: int = 100
) -> dict[str, int]:
    if not 1 <= batch_size <= 1000:
        raise ValueError("batch_size must be between 1 and 1000")
    keys = keyring(settings)
    user_count = 0
    challenge_count = 0
    with db.session() as session:
        current_time = now()
        expired = session.execute(
            text(
                "UPDATE auth_challenges SET "
                "status=CASE WHEN status='pending' THEN 'expired' ELSE status END,"
                "pending_secret_ref=NULL,updated_at=:now "
                "WHERE pending_secret_ref IS NOT NULL "
                "AND (status<>'pending' OR expires_at<=:now)"
            ),
            {"now": current_time},
        )
        users = (
            session.execute(
                select(User)
                .where(User.mfa_secret_ref.is_not(None))
                .where(User.mfa_secret_ref.not_like(f"enc:v1:{keys.active_key_id}:%"))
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
            try:
                replacement = keys.rotate(old_envelope, context=f"user-mfa:{user.id}")
            except SecretKeyError:
                # 引用未配置旧 key 或已损坏（解密失败）的信封：跳过该行并留在
                # remaining，不让单行卡死整批重跑
                continue
            if replacement == old_envelope:
                continue
            updated = session.execute(
                text(
                    "UPDATE users SET mfa_secret_ref=:replacement,updated_at=:now "
                    "WHERE id=UNHEX(REPLACE(:id,'-','')) AND BINARY mfa_secret_ref=BINARY :old"
                ),
                {
                    "replacement": replacement,
                    "now": now(),
                    "id": user.id,
                    "old": old_envelope,
                },
            )
            user_count += rowcount(updated)

        pending = (
            session.execute(
                select(AuthChallenge)
                .where(
                    AuthChallenge.status == "pending",
                    AuthChallenge.pending_secret_ref.is_not(None),
                )
                .where(
                    AuthChallenge.pending_secret_ref.not_like(
                        f"enc:v1:{keys.active_key_id}:%"
                    ),
                    AuthChallenge.expires_at > current_time,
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
            try:
                replacement = keys.rotate(
                    old_envelope, context=f"challenge-mfa:{challenge.id}"
                )
            except SecretKeyError:
                # 同 users 循环：未配置旧 key 或损坏的信封跳过并留在 remaining，
                # 不阻塞其余挑战行轮换
                continue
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
                    "now": now(),
                    "id": challenge.id,
                    "old": old_envelope,
                },
            )
            challenge_count += rowcount(updated)
        active_pattern = f"enc:v1:{keys.active_key_id}:%"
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
        "expired_challenges_cleared": rowcount(expired),
        "users_remaining": int(users_remaining),
        "challenges_remaining": int(challenges_remaining),
    }


def rotate_mfa_secrets_cli() -> int:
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
