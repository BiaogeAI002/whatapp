"""Shared tenant/platform authentication challenge lifecycle primitives."""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.modules.identity import security as sec
from app.modules.identity.models import AuthChallenge
from app.modules.identity.services.common import ServiceError, now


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

    tenant 受众的 subject_id 是 Membership 主键并绑定 tenant_id；platform
    受众的 subject_id 是 PlatformMembership 主键且 tenant_id 必须为空。
    """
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


def expire_challenge(session: Session, challenge: AuthChallenge) -> None:
    session.execute(
        text(
            "UPDATE auth_challenges SET status='expired',pending_secret_ref=NULL,updated_at=:now "
            "WHERE id=UNHEX(REPLACE(:id,'-','')) AND status='pending'"
        ),
        {"id": challenge.id, "now": now()},
    )
    session.commit()


def pending_challenge(
    session: Session,
    capability: str,
    *,
    audience: str,
    purpose: str,
    label: str = "挑战",
) -> AuthChallenge:
    """按 capability 哈希取挑战并校验 audience、purpose、状态和期限。"""
    challenge = session.execute(
        select(AuthChallenge).where(
            AuthChallenge.challenge_hash == sec.token_hash(capability)
        )
    ).scalar_one_or_none()
    if (
        challenge is None
        or challenge.audience != audience
        or challenge.purpose != purpose
    ):
        raise ServiceError(
            sec.CHALLENGE_EXPIRED,
            f"{label}不存在或已过期",
            status_code=409,
        )
    if challenge.status == "locked":
        raise ServiceError(
            sec.CHALLENGE_LOCKED,
            "错误次数过多，请重新登录",
            status_code=409,
        )
    if challenge.status == "consumed":
        raise ServiceError(
            sec.CHALLENGE_CONSUMED,
            f"{label}已被处理",
            status_code=409,
        )
    if challenge.status != "pending":
        raise ServiceError(
            sec.CHALLENGE_EXPIRED,
            f"{label}不存在或已过期",
            status_code=409,
        )
    if challenge.expires_at <= now():
        expire_challenge(session, challenge)
        raise ServiceError(
            sec.CHALLENGE_EXPIRED,
            f"{label}不存在或已过期",
            status_code=409,
        )
    return challenge
