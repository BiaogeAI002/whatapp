"""Tenant-scoped identity reads used by multiple service modules."""

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import and_, or_, select, text
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.core.errors import INVALID_REQUEST
from app.modules.identity import security as sec
from app.modules.identity.models import AuthSession, MemberRole, Membership, Menu, Tenant
from app.modules.identity.services.common import ServiceError, iso

# 游标签名统一文案：锚点缺失/他租户/格式非法一律 400，不泄露游标是否指向存在的行
_BAD_CURSOR_MSG = "cursor 无效或已失效"


def created_at_cursor_page(
    session: Session,
    model: type[Any],
    tenant_id: str,
    *,
    limit: int,
    cursor: str | None,
    extra_conditions: Sequence[ColumnElement[bool]] = (),
    cursor_conditions: Sequence[ColumnElement[bool]] = (),
) -> tuple[list[Any], str | None]:
    """按 created_at,id 稳定排序的租户内游标分页（API-CONTRACT §1）。

    组织与成员列表共用同一口径：游标是锚点行 id，解析时必须仍属本租户，
    他租户/已删除锚点与格式非法统一 400，等价于绑定租户拒绝；多取一行判定是否还有下一页。
    extra_conditions 与租户条件 AND 进取数查询；cursor_conditions 只承载必须随游标
    重新验证的授权范围。普通筛选变化可以继续沿用旧锚点，资源授权范围外的锚点则
    统一拒绝，避免游标成为资源存在性或排序位置探针。
    """
    stmt = select(model).where(model.tenant_id == tenant_id, *extra_conditions)
    if cursor is not None:
        try:
            anchor_id = str(uuid.UUID(cursor))
        except ValueError as exc:
            raise ServiceError(INVALID_REQUEST, _BAD_CURSOR_MSG, status_code=400) from exc
        anchor = session.execute(
            select(model.created_at).where(
                model.tenant_id == tenant_id,
                model.id == anchor_id,
                *cursor_conditions,
            )
        ).scalar_one_or_none()
        if anchor is None:
            raise ServiceError(INVALID_REQUEST, _BAD_CURSOR_MSG, status_code=400)
        stmt = stmt.where(
            or_(
                model.created_at > anchor,
                and_(model.created_at == anchor, model.id > anchor_id),
            )
        )
    rows = list(
        session.execute(
            stmt.order_by(model.created_at, model.id).limit(limit + 1)
        )
        .scalars()
        .all()
    )
    page = rows[:limit]
    next_cursor = page[-1].id if len(rows) > limit else None
    return page, next_cursor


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


def menu_visibility_filter(permissions: set[str]):
    """菜单可见性过滤（菜单不替代授权）：permission_code 空的根菜单恒可见，
    其余必须命中有效权限集合；空集合只剩根菜单。会话视图与 GET /menus 字典
    端点共用本口径，任何一侧都不再复制裁剪 SQL。"""
    return or_(
        Menu.permission_code.is_(None),
        Menu.permission_code.in_(sorted(permissions)),
    )


def permitted_menus(session: Session, permissions: set[str]) -> list[dict[str, Any]]:
    """按有效权限集取可见菜单（会话导航序按 sort）。字典端点走游标分页另序，
    过滤条件与本函数同一 menu_visibility_filter。"""
    rows = session.execute(
        select(Menu)
        .where(menu_visibility_filter(permissions))
        .order_by(Menu.sort, Menu.id)
    ).scalars().all()
    return [
        {
            "code": menu.code,
            "parent_code": menu.parent_code,
            "route_name": menu.route_name,
            "permission_code": menu.permission_code,
            "sort": menu.sort,
        }
        for menu in rows
    ]


def session_view(
    session: Session,
    auth_session: AuthSession,
    tenant: Tenant,
    member: Membership,
) -> dict[str, Any]:
    current_permissions = permissions(session, tenant.id, member.id)
    if auth_session.access_mode == "restricted":
        current_permissions.intersection_update(sec.RESTRICTED_ALLOWED_PERMISSIONS)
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
        "menus": permitted_menus(session, current_permissions),
        "expires_at": iso(auth_session.expires_at),
        "access_mode": auth_session.access_mode,
        "authz_version": auth_session.authz_version,
        "_session_id": auth_session.id,
    }
