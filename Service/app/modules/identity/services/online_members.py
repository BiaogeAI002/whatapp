"""Online-member read model (F21.01-F).

在线成员 = 本租户内当前处于 active、会话未过期、且最近五分钟有活动的成员，
按 membership 去重。查询只经可信 M 会话拿 tenant_id，不接收请求体/query 里的
租户选择；出网键只保留 id/display_name/last_seen_at/session_count。
"""

from datetime import timedelta
from typing import Any

from sqlalchemy import desc, func, select

from app import db
from app.modules.identity.models import AuthSession, Membership, User
from app.modules.identity.services.common import iso, now

_ONLINE_WINDOW_MINUTES = 5


def list_online_members(tenant_id: str, *, limit: int) -> list[dict[str, Any]]:
    current = now()
    cutoff = current - timedelta(minutes=_ONLINE_WINDOW_MINUTES)
    with db.session() as session:
        rows = session.execute(
            select(
                Membership.id,
                Membership.display_name,
                func.max(AuthSession.last_seen_at).label("last_seen_at"),
                func.count(AuthSession.id).label("session_count"),
            )
            .join(
                AuthSession,
                (AuthSession.tenant_id == tenant_id)
                & (AuthSession.membership_id == Membership.id),
            )
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.tenant_id == tenant_id,
                Membership.status == "active",
                User.disabled.is_(False),
                AuthSession.status == "active",
                AuthSession.authz_version == Membership.authz_version,
                AuthSession.expires_at > current,
                AuthSession.last_seen_at >= cutoff,
            )
            .group_by(Membership.id, Membership.display_name)
            .order_by(desc("last_seen_at"), Membership.id)
            .limit(limit)
        ).all()
    return [
        {
            "id": row.id,
            "display_name": row.display_name,
            "last_seen_at": iso(row.last_seen_at),
            "session_count": int(row.session_count),
        }
        for row in rows
    ]
