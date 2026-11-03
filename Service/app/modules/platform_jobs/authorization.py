"""Current platform-member authorization checks shared by command and job code."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.identity.models import (
    PlatformMemberRole,
    PlatformMembership,
    PlatformRole,
    PlatformRolePermission,
    User,
)


def platform_member_has_permission(
    session: Session,
    membership_id: str,
    permission: str,
) -> bool:
    """Require an active member, enabled user, enabled role, and current grant."""

    row = session.execute(
        select(PlatformMembership.id)
        .join(User, User.id == PlatformMembership.user_id)
        .join(
            PlatformMemberRole,
            PlatformMemberRole.platform_membership_id == PlatformMembership.id,
        )
        .join(PlatformRole, PlatformRole.id == PlatformMemberRole.role_id)
        .join(
            PlatformRolePermission,
            PlatformRolePermission.role_id == PlatformRole.id,
        )
        .where(
            PlatformMembership.id == membership_id,
            PlatformMembership.status == "active",
            User.disabled.is_(False),
            PlatformRole.enabled.is_(True),
            PlatformRolePermission.permission_code == permission,
        )
        .limit(1)
    ).scalar_one_or_none()
    return row is not None
