"""Tenant session issuance, current-session reads, restriction, and logout."""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import db
from app.modules.identity import security as sec
from app.modules.identity.models import AuthSession, Membership, Tenant, User
from app.modules.identity.repository import permissions
from app.modules.identity.repository import session_view as build_session_view
from app.modules.identity.services.common import ServiceError, now, rowcount


def effective_session_mode(
    tenant_status: str, current_permissions: set[str], current_mode: str
) -> str | None:
    """Block archived tenants and restrict suspended/expired tenant administrators."""
    if tenant_status == "archived":
        return None
    tenant_blocked = tenant_status in {"suspended", "expired"}
    if current_mode == "restricted":
        return "restricted"
    if not tenant_blocked:
        return "normal"
    if current_permissions & sec.ADMIN_PERMISSIONS:
        return "restricted"
    return None


def issue_session(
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
    current_time = now()
    expires_at = current_time + timedelta(hours=24)
    auth_session = AuthSession(
        tenant_id=tenant.id,
        id=session_id,
        user_id=user.id,
        membership_id=member.id,
        token_hash=sec.token_hash(token),
        status="active",
        expires_at=expires_at,
        last_seen_at=current_time,
        authz_version=member.authz_version,
        access_mode=(
            "restricted" if tenant.status in {"suspended", "expired"} else "normal"
        ),
        created_at=current_time,
        updated_at=current_time,
        version=1,
    )
    session.add(auth_session)
    session.flush()
    issued = {
        "token": token,
        "view": build_session_view(session, auth_session, tenant, member),
    }
    if commit:
        session.commit()
    return issued


def read_session(token: str) -> dict[str, Any] | None:
    with db.session() as session:
        auth_session = session.execute(
            select(AuthSession).where(AuthSession.token_hash == sec.token_hash(token))
        ).scalar_one_or_none()
        current_time = now()
        if auth_session is None or auth_session.status != "active":
            return None
        if auth_session.expires_at <= current_time:
            session.execute(
                text(
                    "UPDATE auth_sessions SET status='expired',updated_at=:now "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND id=UNHEX(REPLACE(:id,'-','')) AND status='active'"
                ),
                {
                    "tenant": auth_session.tenant_id,
                    "id": auth_session.id,
                    "now": current_time,
                },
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
        current_permissions = permissions(session, tenant.id, member.id)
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
                    "now": current_time,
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
            {
                "tenant": auth_session.tenant_id,
                "id": auth_session.id,
                "now": current_time,
            },
        )
        session.commit()
        return build_session_view(session, auth_session, tenant, member)


def logout(token: str) -> None:
    with db.session() as session:
        result = session.execute(
            text(
                "UPDATE auth_sessions SET status='revoked',updated_at=:now "
                "WHERE token_hash=:token_hash AND status='active'"
            ),
            {"token_hash": sec.token_hash(token), "now": now()},
        )
        session.commit()
        if rowcount(result) != 1:
            raise ServiceError(sec.SESSION_REVOKED, "会话已失效", status_code=401)
