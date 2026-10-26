"""Operations-only first grant for tenant role permissions (REV-014).

Normal role APIs keep the actor permission ceiling. This service is reachable only from the
deployment CLI and records each attempt as a platform system audit event.
"""

from typing import Any
from uuid import uuid4

from sqlalchemy import select, update

from app import db
from app.core.errors import INVALID_REQUEST, RESOURCE_NOT_FOUND
from app.modules.identity.models import (
    MemberRole,
    Membership,
    Permission,
    PlatformAuditLog,
    Role,
    RolePermission,
    Tenant,
)
from app.modules.identity.services.common import ServiceError, rowcount


def bootstrap_role_permissions(
    tenant_code: str, role_name: str, permission_codes: list[str]
) -> dict[str, Any]:
    """Idempotently append known permissions to one existing tenant role.

    A role row lock serializes concurrent bootstrap attempts. Bound members are invalidated only
    when at least one permission is newly granted, so a replay has no authorization side effect.
    """
    normalized_tenant = tenant_code.strip()
    normalized_role = role_name.strip()
    requested = sorted({code.strip() for code in permission_codes if code.strip()})
    if not normalized_tenant or not normalized_role or not requested:
        raise ServiceError(
            INVALID_REQUEST,
            "租户代码、角色名和至少一个权限码不能为空",
            status_code=400,
        )

    with db.session() as session:
        tenant = session.execute(
            select(Tenant).where(Tenant.code == normalized_tenant)
        ).scalar_one_or_none()
        if tenant is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "租户不存在", status_code=404)

        role = session.execute(
            select(Role)
            .where(Role.tenant_id == tenant.id, Role.name == normalized_role)
            .with_for_update()
        ).scalar_one_or_none()
        if role is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "角色不存在", status_code=404)

        known = set(
            session.execute(select(Permission.code).where(Permission.code.in_(requested)))
            .scalars()
            .all()
        )
        unknown = sorted(set(requested) - known)
        if unknown:
            raise ServiceError(
                INVALID_REQUEST,
                "包含未注册的权限码",
                status_code=400,
                details=[{"field": "permission_codes", "reason": code} for code in unknown],
            )

        existing = set(
            session.execute(
                select(RolePermission.permission_code).where(
                    RolePermission.tenant_id == tenant.id,
                    RolePermission.role_id == role.id,
                    RolePermission.permission_code.in_(requested),
                )
            )
            .scalars()
            .all()
        )
        added = sorted(set(requested) - existing)
        for code in added:
            session.add(
                RolePermission(
                    tenant_id=tenant.id,
                    role_id=role.id,
                    permission_code=code,
                )
            )

        invalidated = 0
        if added:
            result = session.execute(
                update(Membership)
                .where(
                    Membership.tenant_id == tenant.id,
                    Membership.id.in_(
                        select(MemberRole.membership_id).where(
                            MemberRole.tenant_id == tenant.id,
                            MemberRole.role_id == role.id,
                        )
                    ),
                )
                .values(authz_version=Membership.authz_version + 1)
                .execution_options(synchronize_session=False)
            )
            invalidated = rowcount(result)

        # Deployment bootstrap is a platform system action. The platform audit schema supports a
        # NULL system actor and preserves the target tenant without impersonating a tenant member.
        session.add(
            PlatformAuditLog(
                actor_id=None,
                actor_type="system",
                action="tenant.role_permissions.bootstrap",
                target_tenant_id=tenant.id,
                resource_type="role",
                resource_id=role.id,
                result="success",
                trace_id=str(uuid4()),
                redacted_metadata={
                    "role_name": role.name,
                    "requested_permissions": requested,
                    "added_permissions": added,
                    "invalidated_members": invalidated,
                },
            )
        )
        session.commit()
        return {
            "tenant_code": tenant.code,
            "role_id": role.id,
            "role_name": role.name,
            "requested_permissions": requested,
            "added_permissions": added,
            "invalidated_members": invalidated,
        }
