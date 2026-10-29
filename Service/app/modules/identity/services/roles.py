"""角色/权限/菜单字典与资源授权用例（F03 API03）：授权天花板与 O9 同租户校验。

授权天花板：角色 permission_codes 与邀请发放汇总出的角色权限码并集都不得超出
操作者当前权限集——低权管理员既不能自提权，也不能经邀请铸造高权身份。
字典读取消费会话读侧的有效权限集（restricted 裁剪随 /auth/me 同口径透传）；
角色权限集/启停变更即绑定成员 authz_version+1（F03.01 改权即掉线）。
资源授权 subject/resource 多态无原生 FK（O9）：服务层逐侧同租户存在性校验，
越租户与不存在统一 404 防枚举。
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import (
    FORBIDDEN,
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VERSION_CONFLICT,
)
from app.modules.identity import audit, repository
from app.modules.identity.models import (
    JobRun,
    MemberInvitation,
    MemberRole,
    Membership,
    Menu,
    Organization,
    Permission,
    ResourceGrant,
    Role,
    RolePermission,
)
from app.modules.identity.services.common import ServiceError, iso, rowcount

_NAME_MAX = 80
_CHANGE_KEYS = frozenset({"name", "permission_codes", "enabled"})

# 固定文案：预检与唯一键兜底共用，保证并发窗口内外语义一致且不泄漏底层错误
_ROLE_NOT_FOUND_MSG = "角色不存在"
_ROLE_NAME_TAKEN_MSG = "角色名已被占用"
_INTEGRITY_FALLBACK_MSG = "角色数据冲突，请刷新后重试"
_VERSION_MSG = "版本不匹配，请重新读取后重试"
_NAME_EMPTY_MSG = "角色名称不能为空"
# 游标签名失效文案与 repository.created_at_cursor_page 同口径
_BAD_CURSOR_MSG = "cursor 无效或已失效"
_SUBJECT_NOT_FOUND_MSG = "授权主体不存在"
_RESOURCE_NOT_FOUND_MSG = "资源不存在"
_GRANT_NOT_FOUND_MSG = "授权不存在"

_CEILING_MSG = "不能授予自己没有的权限"
_VERSION_STALE_DETAILS = [{"field": "version", "reason": "stale"}]

# O9 多态两侧的同租户校验注册表：resource_type → 领域表。当前只登记 T02 已落库的
# M 域资源；connection/conversation 等随各自领域落地再登记——未登记类型与不存在
# 同回 404，不向调用方泄露部署里"支持哪些类型"的能力面。
_SUBJECT_MODELS: dict[str, Any] = {
    "member": Membership,
    "organization": Organization,
}
_RESOURCE_MODELS: dict[str, Any] = {
    "organization": Organization,
    "member": Membership,
    "role": Role,
    "invitation": MemberInvitation,
    "job": JobRun,
}


def assert_grantable(actor_permissions: set[str], requested: set[str]) -> None:
    # 授权天花板：角色只能装下操作者自己持有的权限——否则低权管理员可自提权；
    # 邀请发放侧复用同一判定（记账 14），越权码逐条列进 details 便于前端定位
    overflow = requested - actor_permissions
    if overflow:
        raise ServiceError(
            FORBIDDEN,
            _CEILING_MSG,
            status_code=403,
            details=[
                {"field": "permission_codes", "reason": code} for code in sorted(overflow)
            ],
        )


def _clean_name(name: str) -> str:
    # VARCHAR(80) 超宽会变成 MySQL Data too long 冒充 500：应用层先拒
    cleaned = name.strip()
    if not cleaned:
        raise ServiceError(INVALID_REQUEST, _NAME_EMPTY_MSG, status_code=400)
    if len(cleaned) > _NAME_MAX:
        raise ServiceError(
            INVALID_REQUEST,
            f"角色名称不能超过 {_NAME_MAX} 个字符",
            status_code=400,
        )
    return cleaned


def _name_taken(
    session: Session, tenant_id: str, name: str, *, exclude_role_id: str | None = None
) -> bool:
    conds = [Role.tenant_id == tenant_id, Role.name == name]
    if exclude_role_id is not None:
        conds.append(Role.id != exclude_role_id)
    return session.execute(select(Role.id).where(*conds)).first() is not None


def _conflict_from_integrity(exc: IntegrityError) -> ServiceError:
    # 底层文本只用于判定撞了哪条约束，从而选固定文案；
    # str(IntegrityError) 含 INSERT 参数（P2 泄漏教训），任何情况下不拼进 message
    detail = str(getattr(exc, "orig", exc))
    if "uq_roles_tenant_name" in detail:
        return ServiceError(STATE_CONFLICT, _ROLE_NAME_TAKEN_MSG, status_code=409)
    return ServiceError(STATE_CONFLICT, _INTEGRITY_FALLBACK_MSG, status_code=409)


def _codes_by_role(
    session: Session, tenant_id: str, role_ids: list[str]
) -> dict[str, list[str]]:
    """按角色批量取权限码（列表/详情共用，避免逐行查询）；无角色直接空映射。"""
    if not role_ids:
        return {}
    mapping: dict[str, list[str]] = {}
    rows = session.execute(
        select(RolePermission.role_id, RolePermission.permission_code).where(
            RolePermission.tenant_id == tenant_id,
            RolePermission.role_id.in_(role_ids),
        )
    ).all()
    for role_id, code in rows:
        mapping.setdefault(role_id, []).append(code)
    return {key: sorted(value) for key, value in mapping.items()}


def _view(role: Role, permission_codes: list[str]) -> dict[str, Any]:
    """Role DTO 白名单（OPENAPI-31 RoleView）：不序列化 tenant_id。"""
    return {
        "id": role.id,
        "name": role.name,
        "permission_codes": sorted(permission_codes),
        "enabled": role.enabled,
        "version": role.version,
    }


def list_roles(
    tenant_id: str, *, limit: int, cursor: str | None
) -> tuple[list[dict[str, Any]], str | None]:
    """本租户角色列表：游标分页与组织/成员列表共用 repository 同一口径。"""
    with db.session() as session:
        page, next_cursor = repository.created_at_cursor_page(
            session, Role, tenant_id, limit=limit, cursor=cursor
        )
        role_ids = [role.id for role in page]
        code_map = _codes_by_role(session, tenant_id, role_ids)
        return [_view(role, code_map.get(role.id, [])) for role in page], next_cursor


def get_role(tenant_id: str, role_id: str) -> dict[str, Any]:
    """角色详情：按租户收口（越租户/不存在统一 404 防枚举），并回 ETag 用版本。"""
    with db.session() as session:
        role = session.execute(
            select(Role).where(Role.tenant_id == tenant_id, Role.id == role_id)
        ).scalar_one_or_none()
        if role is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _ROLE_NOT_FOUND_MSG, status_code=404)
        codes = _codes_by_role(session, tenant_id, [role_id]).get(role_id, [])
        return _view(role, codes)


def create_role(
    tenant_id: str,
    *,
    name: str,
    permission_codes: list[str],
    enabled: bool,
    actor_permissions: set[str],
    actor_id: str | None = None,
) -> dict[str, Any]:
    """创建角色：授权天花板先于落库；同租户同名 409 预检 + 唯一键 TOCTOU 兜底。"""
    cleaned = _clean_name(name)
    requested = sorted(set(permission_codes))
    assert_grantable(actor_permissions, set(requested))
    with db.session() as session:
        if _name_taken(session, tenant_id, cleaned):
            raise ServiceError(STATE_CONFLICT, _ROLE_NAME_TAKEN_MSG, status_code=409)
        role = Role(tenant_id=tenant_id, name=cleaned, enabled=enabled)
        session.add(role)
        try:
            session.flush()
            for code in requested:
                session.add(
                    RolePermission(
                        tenant_id=tenant_id,
                        role_id=role.id,
                        permission_code=code,
                    )
                )
            if actor_id is not None:
                audit.record_tenant_audit(
                    session,
                    tenant_id=tenant_id,
                    actor_id=actor_id,
                    action="role.create",
                    resource_type="role",
                    resource_id=role.id,
                    redacted_diff={
                        "name": cleaned,
                        "permission_codes": requested,
                        "enabled": enabled,
                    },
                )
            session.commit()
        except IntegrityError as exc:
            # 预检到落库之间他者抢先：唯一键兜底，回滚后与预检同语义同文案
            session.rollback()
            raise _conflict_from_integrity(exc) from exc
        return _view(role, requested)


def update_role(
    tenant_id: str,
    role_id: str,
    *,
    expected_version: int,
    changes: dict[str, Any],
    actor_permissions: set[str],
    actor_id: str | None = None,
) -> dict[str, Any]:
    """修改角色：If-Match 版本 CAS + 授权天花板 + 改权即掉线（F03.01）。

    permission_codes 实际集合变化或 enabled 翻转都是授权维度变更：同事务把绑定
    成员 authz_version+1（P2 读侧比对不匹配即 401，旧会话不得继续授权）；
    仅改名不递增，旧会话不被误杀。
    """
    unknown = set(changes) - _CHANGE_KEYS
    if unknown:
        raise ServiceError(
            INVALID_REQUEST, f"不支持的修改字段: {sorted(unknown)}", status_code=400
        )

    with db.session() as session:
        role = session.execute(
            select(Role).where(Role.tenant_id == tenant_id, Role.id == role_id)
        ).scalar_one_or_none()
        if role is None:
            # 私有资源越租户统一 404，防枚举
            raise ServiceError(RESOURCE_NOT_FOUND, _ROLE_NOT_FOUND_MSG, status_code=404)
        if role.version != expected_version:
            raise ServiceError(
                VERSION_CONFLICT,
                _VERSION_MSG,
                status_code=409,
                details=_VERSION_STALE_DETAILS,
            )
        current_codes = _codes_by_role(session, tenant_id, [role_id]).get(role_id, [])
        if not changes:
            return _view(role, current_codes)

        # 天花板先于业务改写：提交里出现的 permission_codes 是整包新集合，
        # 其中任一码不在操作者权限集即 403（含"保留自己没有的历史码"场景）
        new_codes: list[str] | None = None
        if "permission_codes" in changes:
            new_codes = sorted(set(changes["permission_codes"]))
            assert_grantable(actor_permissions, set(new_codes))

        new_name = _clean_name(changes["name"]) if "name" in changes else role.name
        new_enabled = changes["enabled"] if "enabled" in changes else role.enabled
        if "name" in changes and _name_taken(
            session, tenant_id, new_name, exclude_role_id=role_id
        ):
            raise ServiceError(STATE_CONFLICT, _ROLE_NAME_TAKEN_MSG, status_code=409)

        codes_changed = new_codes is not None and new_codes != current_codes
        name_changed = "name" in changes and new_name != role.name
        enabled_changed = "enabled" in changes and new_enabled != role.enabled

        values: dict[str, Any] = {"version": expected_version + 1}
        if "name" in changes:
            values["name"] = new_name
        if "enabled" in changes:
            values["enabled"] = new_enabled
        try:
            result = session.execute(
                update(Role)
                .where(
                    Role.tenant_id == tenant_id,
                    Role.id == role_id,
                    Role.version == expected_version,
                )
                .values(**values)
                .execution_options(synchronize_session=False)
            )
            if rowcount(result) != 1:
                # 预检后版本被并发改写：单条 UPDATE 带版本谓词兜住最后窗口
                raise ServiceError(
                    VERSION_CONFLICT,
                    _VERSION_MSG,
                    status_code=409,
                    details=_VERSION_STALE_DETAILS,
                )
            if codes_changed:
                # 权限集整表替换：先删本角色旧码再插新集合，同事务与角色行一起提交
                session.execute(
                    delete(RolePermission).where(
                        RolePermission.tenant_id == tenant_id,
                        RolePermission.role_id == role_id,
                    )
                )
                for code in new_codes or []:
                    session.add(
                        RolePermission(
                            tenant_id=tenant_id,
                            role_id=role_id,
                            permission_code=code,
                        )
                    )
            if codes_changed or enabled_changed:
                # 改权即掉线（F03.01）：授权维度变更即递增绑定成员的 authz_version，
                # 增量在数据库侧 +1；成员行 version 不动——那是成员 PATCH 的 CAS 面
                session.execute(
                    update(Membership)
                    .where(
                        Membership.tenant_id == tenant_id,
                        Membership.id.in_(
                            select(MemberRole.membership_id).where(
                                MemberRole.tenant_id == tenant_id,
                                MemberRole.role_id == role_id,
                            )
                        ),
                    )
                    .values(authz_version=Membership.authz_version + 1)
                    .execution_options(synchronize_session=False)
                )
            changed_fields = []
            if name_changed:
                changed_fields.append("name")
            if codes_changed:
                changed_fields.append("permission_codes")
            if enabled_changed:
                changed_fields.append("enabled")
            if actor_id is not None and changed_fields:
                audit.record_tenant_audit(
                    session,
                    tenant_id=tenant_id,
                    actor_id=actor_id,
                    action="role.update",
                    resource_type="role",
                    resource_id=role_id,
                    redacted_diff={
                        "changed_fields": changed_fields,
                        "before": {
                            "name": role.name,
                            "permission_codes": current_codes,
                            "enabled": role.enabled,
                        },
                        "after": {
                            "name": new_name,
                            "permission_codes": (
                                new_codes
                                if new_codes is not None
                                else current_codes
                            ),
                            "enabled": new_enabled,
                        },
                    },
                )
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise _conflict_from_integrity(exc) from exc
        return {
            "id": role_id,
            "name": new_name,
            "permission_codes": new_codes if new_codes is not None else current_codes,
            "enabled": new_enabled,
            "version": expected_version + 1,
        }


def _dictionary_page(
    session: Session, model: Any, criteria: list[Any], *, limit: int, cursor: str | None
) -> tuple[list[Any], str | None]:
    """字典表（G，无 tenant 列）的游标分页：锚点行必须仍命中同一筛选集——
    §1"变更筛选后旧 cursor 拒绝"；锚点缺失/格式非法/已裁出筛选集统一 400。"""
    anchor_created: datetime | None = None
    if cursor is not None:
        try:
            uuid.UUID(cursor)
        except ValueError as exc:
            raise ServiceError(INVALID_REQUEST, _BAD_CURSOR_MSG, status_code=400) from exc
        anchor_created = session.execute(
            select(model.created_at).where(model.id == cursor, *criteria)
        ).scalar_one_or_none()
        if anchor_created is None:
            raise ServiceError(INVALID_REQUEST, _BAD_CURSOR_MSG, status_code=400)
        criteria = [
            *criteria,
            or_(
                model.created_at > anchor_created,
                and_(model.created_at == anchor_created, model.id > cursor),
            ),
        ]
    rows = list(
        session.execute(
            select(model)
            .where(*criteria)
            .order_by(model.created_at, model.id)
            .limit(limit + 1)
        )
        .scalars()
        .all()
    )
    page = rows[:limit]
    next_cursor = page[-1].id if len(rows) > limit else None
    return page, next_cursor


def list_permission_dictionary(
    *, effective_permissions: set[str], limit: int, cursor: str | None
) -> tuple[list[dict[str, Any]], str | None]:
    """权限字典只回当前会话有效权限集命中的条目：restricted 裁剪已在会话读侧
    完成，路由透传同一集合，不在本层复制裁剪口径。"""
    with db.session() as session:
        page, next_cursor = _dictionary_page(
            session,
            Permission,
            [Permission.code.in_(sorted(effective_permissions))],
            limit=limit,
            cursor=cursor,
        )
        return [
            {"code": permission.code, "description": permission.description}
            for permission in page
        ], next_cursor


def list_menu_dictionary(
    *, effective_permissions: set[str], limit: int, cursor: str | None
) -> tuple[list[dict[str, Any]], str | None]:
    """菜单字典与会话视图共用 menu_visibility_filter 过滤口径（不复制裁剪 SQL）；
    分页按 created_at,id 稳定排序，sort 字段随 DTO 返回由客户端排导航序。"""
    with db.session() as session:
        page, next_cursor = _dictionary_page(
            session,
            Menu,
            [repository.menu_visibility_filter(effective_permissions)],
            limit=limit,
            cursor=cursor,
        )
        return [
            {
                "code": menu.code,
                "parent_code": menu.parent_code,
                "route_name": menu.route_name,
                "permission_code": menu.permission_code,
                "sort": menu.sort,
            }
            for menu in page
        ], next_cursor


def _naive_utc(value: datetime | None) -> datetime | None:
    # MySQL DATETIME 无时区：入参可能带 tz（RFC3339），统一折算 UTC naive 再落库
    if value is None:
        return None
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def _grant_view(grant: ResourceGrant) -> dict[str, Any]:
    """ResourceGrantView 白名单（OPENAPI-31 脱敏授权视图）：不序列化 tenant_id。"""
    return {
        "id": grant.id,
        "subject_type": grant.subject_type,
        "subject_id": grant.subject_id,
        "resource_type": grant.resource_type,
        "resource_id": grant.resource_id,
        "actions": list(grant.actions or []),
        "expires_at": iso(grant.expires_at) if grant.expires_at else None,
        "version": grant.version,
    }


def _assert_same_tenant_row(
    session: Session, tenant_id: str, model: Any, row_id: str, message: str
) -> None:
    # O9 补偿校验：多态引用没有原生 FK，主体/资源必须逐侧落在本租户才放行；
    # 越租户与不存在走同一 404 文案，调用方无法借响应差异枚举他租户 id
    found = session.execute(
        select(model.id).where(model.tenant_id == tenant_id, model.id == row_id)
    ).scalar_one_or_none()
    if found is None:
        raise ServiceError(RESOURCE_NOT_FOUND, message, status_code=404)


def create_resource_grant(
    tenant_id: str,
    *,
    subject_type: str,
    subject_id: str,
    resource_type: str,
    resource_id: str,
    actions: list[str],
    expires_at: datetime | None,
) -> dict[str, Any]:
    """创建资源授权：subject/resource 双侧同租户存在性校验后落库（O9）；
    两侧校验都在 INSERT 前，越租户引用不会以任何形式持久化。

    申报口径（MEDIUM-1，记账 15 关联）：resource_grants 无业务唯一键——同一
    subject/resource/actions 重复 POST 会得到并列授权行（"叠加授权/续期"语义
    契约未定义，新增唯一键属未批准的行为变更）。本轮不新造幂等基建：重试去重
    归 T05 幂等表/前端防重提交；调用方以 201 响应的 Location/id 视为本次写入结果，
    重复提交产生新行是当前如实行为，不以服务端"聪明去重"掩盖。"""
    with db.session() as session:
        subject_model = _SUBJECT_MODELS.get(subject_type)
        if subject_model is None:
            raise ServiceError(
                RESOURCE_NOT_FOUND, _SUBJECT_NOT_FOUND_MSG, status_code=404
            )
        _assert_same_tenant_row(
            session, tenant_id, subject_model, subject_id, _SUBJECT_NOT_FOUND_MSG
        )
        resource_model = _RESOURCE_MODELS.get(resource_type)
        if resource_model is None:
            raise ServiceError(
                RESOURCE_NOT_FOUND, _RESOURCE_NOT_FOUND_MSG, status_code=404
            )
        _assert_same_tenant_row(
            session, tenant_id, resource_model, resource_id, _RESOURCE_NOT_FOUND_MSG
        )
        grant = ResourceGrant(
            tenant_id=tenant_id,
            subject_type=subject_type,
            subject_id=subject_id,
            resource_type=resource_type,
            resource_id=resource_id,
            actions=list(actions),
            expires_at=_naive_utc(expires_at),
        )
        session.add(grant)
        session.commit()
        return _grant_view(grant)


def delete_resource_grant(tenant_id: str, grant_id: str) -> None:
    """撤销资源授权：按租户收口单行 DELETE，rowcount=0 即越租户/不存在统一 404。"""
    with db.session() as session:
        result = session.execute(
            delete(ResourceGrant).where(
                ResourceGrant.tenant_id == tenant_id,
                ResourceGrant.id == grant_id,
            )
        )
        if rowcount(result) != 1:
            raise ServiceError(RESOURCE_NOT_FOUND, _GRANT_NOT_FOUND_MSG, status_code=404)
        session.commit()
