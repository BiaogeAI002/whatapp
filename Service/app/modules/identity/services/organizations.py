"""组织树用例（F02 API02）：创建/修改/移动防环/停用。

O2 语义（同父同名唯一、每租户至多一个 root）由服务层预检给出友好文案，
唯一键 IntegrityError 只作 TOCTOU 兜底转固定 409——str(exc) 携带 SQL 参数，绝不进 message。
"""

from typing import Any

from sqlalchemy import false, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import (
    INVALID_REQUEST,
    RESOURCE_IN_USE,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VERSION_CONFLICT,
)
from app.modules.identity import repository
from app.modules.identity.models import Membership, Organization
from app.modules.identity.services.common import ServiceError, rowcount

_NAME_MAX = 80
_CHANGE_KEYS = frozenset({"name", "kind", "parent_id"})

# 固定文案：预检与唯一键兜底共用同一句，保证并发窗口内外语义一致且不泄漏底层错误
_ROOT_TAKEN_MSG = "该租户已有根组织"
_SIBLING_TAKEN_MSG = "同一父组织下已存在同名组织"
_INTEGRITY_FALLBACK_MSG = "组织数据冲突，请刷新后重试"
_CYCLE_MSG = "组织树成环：父节点是自身或其后代"
_DATA_CYCLE_MSG = "组织树数据异常（父链成环）"
_PARENT_NOT_FOUND_MSG = "父组织不存在"
_ORG_NOT_FOUND_MSG = "组织不存在"
_VERSION_MSG = "版本不匹配，请重新读取后重试"
_STATE_CHANGED_MSG = "组织状态已变化，请刷新后重试"
_DISABLE_CHILD_MSG = "组织下仍有子组织，不能停用"
_DISABLE_MEMBER_MSG = "仍有成员挂靠该组织，不能停用"

_VERSION_STALE_DETAILS = [{"field": "version", "reason": "stale"}]


def _clean_name(name: str) -> str:
    cleaned = name.strip()
    # VARCHAR(80) 超宽会变成 MySQL Data too long 冒充 500：应用层先拒
    if not cleaned:
        raise ServiceError(INVALID_REQUEST, "组织名称不能为空", status_code=400)
    if len(cleaned) > _NAME_MAX:
        raise ServiceError(
            INVALID_REQUEST, f"组织名称不能超过 {_NAME_MAX} 个字符", status_code=400
        )
    return cleaned


# S 支持投影键集：组织面唯一写侧控制字段是 version（If-Match CAS）——S 无写面
# 不需要；按白名单重建，将来组织视图若挂扩展字段也不会经脱敏开关漏进 S 响应
_S_ORG_PROJECTION = ("id", "name", "parent_id", "kind", "enabled")


def _view(org: Organization, *, redacted: bool = False) -> dict[str, Any]:
    """Organization DTO 白名单（OPENAPI-31 OrganizationView），不序列化 ORM 整体。

    redacted=True（S 支持读面，注册表分发携带）：version 不出网；M 面默认全字段。
    """
    row = {
        "id": org.id,
        "name": org.name,
        "parent_id": org.parent_id,
        "kind": org.kind,
        "enabled": org.enabled,
        "version": org.version,
    }
    if redacted:
        return {key: row[key] for key in _S_ORG_PROJECTION if key in row}
    return row


def _scope_conditions(resource_scope: Any) -> list[Any]:
    """grant.resource_scope → 组织行过滤条件（S 支持面行级范围，默认拒绝）。

    只认对象里的 organization_ids（精确到 id、不级联子树）；键缺失、值非数组、
    标量等认不出的形状给空条件 fail-closed；数组形状校验层宽容——元素按组织
    id 收口。None 表示 M 权限门面不带资源范围，不加过滤。
    """
    if resource_scope is None:
        return []
    if isinstance(resource_scope, dict):
        org_ids = resource_scope.get("organization_ids")
        if isinstance(org_ids, list):
            return [Organization.id.in_([str(value) for value in org_ids])]
        return [false()]
    if isinstance(resource_scope, list):
        return [Organization.id.in_([str(value) for value in resource_scope])]
    return [false()]


def _assert_no_cycle(
    session: Session, tenant_id: str, org_id: str | None, new_parent_id: str | None
) -> None:
    # 移动目标的父链不得包含自身：沿 parent_id 逐层上溯（树高有限、可测），
    # 撞到自身即成环；数据侧已有自环（父链绕回）时同样在此拒绝。
    # org_id 为空表示新建——新节点尚无后代，只需校验父链本身可解析且不含异常环
    seen: set[str] = set()
    cursor = new_parent_id
    while cursor is not None:
        if cursor == org_id:
            raise ServiceError(STATE_CONFLICT, _CYCLE_MSG, status_code=409)
        if cursor in seen:
            raise ServiceError(STATE_CONFLICT, _DATA_CYCLE_MSG, status_code=409)
        seen.add(cursor)
        # 取 id+parent_id 两列：parent_id 单列的 NULL 无法区分“根节点”与“行不存在”，
        # new_parent_id 本身缺失必须 404，不能被根节点的 NULL 假象吞掉
        row = session.execute(
            select(Organization.id, Organization.parent_id).where(
                Organization.tenant_id == tenant_id, Organization.id == cursor
            )
        ).one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _PARENT_NOT_FOUND_MSG, status_code=404)
        cursor = row.parent_id


def _existing_root_id(
    session: Session, tenant_id: str, *, exclude_org_id: str | None = None
) -> str | None:
    stmt = select(Organization.id).where(
        Organization.tenant_id == tenant_id, Organization.parent_id.is_(None)
    )
    if exclude_org_id is not None:
        stmt = stmt.where(Organization.id != exclude_org_id)
    return session.execute(stmt).scalars().first()


def _sibling_exists(
    session: Session,
    tenant_id: str,
    parent_id: str | None,
    name: str,
    *,
    exclude_org_id: str | None = None,
) -> bool:
    conds = [Organization.tenant_id == tenant_id, Organization.name == name]
    if parent_id is None:
        conds.append(Organization.parent_id.is_(None))
    else:
        conds.append(Organization.parent_id == parent_id)
    if exclude_org_id is not None:
        conds.append(Organization.id != exclude_org_id)
    return session.execute(select(Organization.id).where(*conds)).first() is not None


def _conflict_from_integrity(exc: IntegrityError) -> ServiceError:
    # 底层文本只用于判定撞了哪条约束，从而选固定文案；
    # str(IntegrityError) 含 INSERT 参数（P2 泄漏教训），任何情况下不拼进 message
    detail = str(getattr(exc, "orig", exc))
    if "uq_organizations_parent_name" in detail:
        return ServiceError(STATE_CONFLICT, _SIBLING_TAKEN_MSG, status_code=409)
    if "uq_organizations_single_root" in detail:
        return ServiceError(STATE_CONFLICT, _ROOT_TAKEN_MSG, status_code=409)
    if "fk_organizations_parent" in detail:
        # 预检后父组织被并发删除：回滚并报缺失，不把 FK 文本当用户文案
        return ServiceError(RESOURCE_NOT_FOUND, _PARENT_NOT_FOUND_MSG, status_code=404)
    return ServiceError(STATE_CONFLICT, _INTEGRITY_FALLBACK_MSG, status_code=409)


def list_organizations(
    tenant_id: str,
    *,
    limit: int,
    cursor: str | None,
    redacted: bool = False,
    resource_scope: Any = None,
) -> tuple[list[dict[str, Any]], str | None]:
    """本租户组织列表：游标分页口径与成员列表共用 repository.created_at_cursor_page。

    resource_scope（S 支持面按 grant 圈定）：过滤并进分页查询，跨页游标不漏行；
    M 面缺省 None 不过滤。redacted 见 _view。
    """
    with db.session() as session:
        page, next_cursor = repository.created_at_cursor_page(
            session,
            Organization,
            tenant_id,
            limit=limit,
            cursor=cursor,
            extra_conditions=_scope_conditions(resource_scope),
        )
    return [_view(org, redacted=redacted) for org in page], next_cursor


def create_organization(
    tenant_id: str, *, name: str, kind: str, parent_id: str | None
) -> dict[str, Any]:
    """创建组织：首个 root（parent_id 空）由 O2 单根预检+唯一键兜底，同父同名 409。"""
    cleaned = _clean_name(name)
    with db.session() as session:
        # 父链先验：parent 不存在 404、指向将成环位置 409（新建节点不会含自身）
        _assert_no_cycle(session, tenant_id, None, parent_id)
        if parent_id is None and _existing_root_id(session, tenant_id) is not None:
            raise ServiceError(STATE_CONFLICT, _ROOT_TAKEN_MSG, status_code=409)
        if _sibling_exists(session, tenant_id, parent_id, cleaned):
            raise ServiceError(STATE_CONFLICT, _SIBLING_TAKEN_MSG, status_code=409)

        org = Organization(
            tenant_id=tenant_id,
            parent_id=parent_id,
            name=cleaned,
            kind=kind,
            enabled=True,
        )
        session.add(org)
        try:
            session.commit()
        except IntegrityError as exc:
            # 预检到落库之间他者抢先：唯一键兜底，回滚后与预检同语义同文案
            session.rollback()
            raise _conflict_from_integrity(exc) from exc
        return _view(org)


def update_organization(
    tenant_id: str,
    org_id: str,
    *,
    expected_version: int,
    changes: dict[str, Any],
) -> dict[str, Any]:
    """修改组织：If-Match 版本 CAS、移动防环/单根/同父同名复检后单条 UPDATE 落库。"""
    unknown = set(changes) - _CHANGE_KEYS
    if unknown:
        raise ServiceError(
            INVALID_REQUEST, f"不支持的修改字段: {sorted(unknown)}", status_code=400
        )

    with db.session() as session:
        org = session.execute(
            select(Organization).where(
                Organization.tenant_id == tenant_id, Organization.id == org_id
            )
        ).scalar_one_or_none()
        if org is None:
            # 私有资源越租户统一 404，防枚举
            raise ServiceError(RESOURCE_NOT_FOUND, _ORG_NOT_FOUND_MSG, status_code=404)
        if org.version != expected_version:
            raise ServiceError(
                VERSION_CONFLICT,
                _VERSION_MSG,
                status_code=409,
                details=_VERSION_STALE_DETAILS,
            )
        if not changes:
            return _view(org)

        new_name = _clean_name(changes["name"]) if "name" in changes else org.name
        new_kind = changes["kind"] if "kind" in changes else org.kind
        new_parent = changes["parent_id"] if "parent_id" in changes else org.parent_id

        if "parent_id" in changes:
            # 变更父节点必须防环/同租户（API02）；并保证 root 槽位仍唯一（O2）
            _assert_no_cycle(session, tenant_id, org_id, new_parent)
            if (
                new_parent is None
                and _existing_root_id(session, tenant_id, exclude_org_id=org_id) is not None
            ):
                raise ServiceError(STATE_CONFLICT, _ROOT_TAKEN_MSG, status_code=409)
        if "name" in changes or "parent_id" in changes:
            # 名字或父节点变化会换兄弟集合：同父同名复检（排除自身）
            if _sibling_exists(
                session, tenant_id, new_parent, new_name, exclude_org_id=org_id
            ):
                raise ServiceError(STATE_CONFLICT, _SIBLING_TAKEN_MSG, status_code=409)

        values: dict[str, Any] = {"version": expected_version + 1}
        if "name" in changes:
            values["name"] = new_name
        if "kind" in changes:
            values["kind"] = new_kind
        if "parent_id" in changes:
            values["parent_id"] = new_parent
        try:
            result = session.execute(
                update(Organization)
                .where(
                    Organization.tenant_id == tenant_id,
                    Organization.id == org_id,
                    Organization.version == expected_version,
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
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise _conflict_from_integrity(exc) from exc

        return {
            "id": org_id,
            "name": new_name,
            "parent_id": new_parent,
            "kind": new_kind,
            "enabled": org.enabled,
            "version": expected_version + 1,
        }


def disable_organization(tenant_id: str, org_id: str) -> dict[str, Any]:
    """停用组织：被子组织/成员挂靠时 409 RESOURCE_IN_USE（引用中的资源只能 disable 且先解引用）。"""
    with db.session() as session:
        org = session.execute(
            select(Organization).where(
                Organization.tenant_id == tenant_id, Organization.id == org_id
            )
        ).scalar_one_or_none()
        if org is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _ORG_NOT_FOUND_MSG, status_code=404)

        child_count = session.execute(
            select(func.count())
            .select_from(Organization)
            .where(
                Organization.tenant_id == tenant_id, Organization.parent_id == org_id
            )
        ).scalar_one()
        if child_count:
            raise ServiceError(RESOURCE_IN_USE, _DISABLE_CHILD_MSG, status_code=409)

        member_count = session.execute(
            select(func.count())
            .select_from(Membership)
            .where(Membership.tenant_id == tenant_id, Membership.organization_id == org_id)
        ).scalar_one()
        if member_count:
            raise ServiceError(RESOURCE_IN_USE, _DISABLE_MEMBER_MSG, status_code=409)

        if not org.enabled:
            # 重复停用幂等：已停用直接回读当前版本，不再叠加版本
            return _view(org)

        result = session.execute(
            update(Organization)
            .where(
                Organization.tenant_id == tenant_id,
                Organization.id == org_id,
                Organization.version == org.version,
                Organization.enabled.is_(True),
            )
            .values(enabled=False, version=org.version + 1)
            .execution_options(synchronize_session=False)
        )
        if rowcount(result) != 1:
            # 读取后被并发修改（改名/再停用）：不覆盖他者写入，重查状态
            raise ServiceError(STATE_CONFLICT, _STATE_CHANGED_MSG, status_code=409)
        session.commit()
        return {
            "id": org_id,
            "name": org.name,
            "parent_id": org.parent_id,
            "kind": org.kind,
            "enabled": False,
            "version": org.version + 1,
        }
