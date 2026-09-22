"""Tenant-scoped identity reads used by multiple service modules."""

from typing import Any

from sqlalchemy import bindparam, select, text
from sqlalchemy.orm import Session

from app.modules.identity import security as sec
from app.modules.identity.models import AuthSession, MemberRole, Membership, Tenant
from app.modules.identity.services.common import iso


def permissions(session: Session, tenant_id: str, member_id: str) -> set[str]:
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


def session_view(
    session: Session,
    auth_session: AuthSession,
    tenant: Tenant,
    member: Membership,
) -> dict[str, Any]:
    current_permissions = permissions(session, tenant.id, member.id)
    if auth_session.access_mode == "restricted":
        current_permissions.intersection_update(sec.RESTRICTED_ALLOWED_PERMISSIONS)
    if current_permissions:
        menu_query = text(
            "SELECT code,parent_code,route_name,permission_code,sort FROM menus "
            "WHERE permission_code IS NULL OR permission_code IN :permissions ORDER BY sort"
        ).bindparams(bindparam("permissions", expanding=True))
        menus = session.execute(
            menu_query, {"permissions": sorted(current_permissions)}
        ).all()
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
        "permissions": sorted(current_permissions),
        "menus": [dict(row._mapping) for row in menus],
        "expires_at": iso(auth_session.expires_at),
        "access_mode": auth_session.access_mode,
        "authz_version": auth_session.authz_version,
        "_session_id": auth_session.id,
    }
