"""成员列表与修改用例（F02 API02）：SM02 状态机、If-Match CAS、改权即掉线。

改权即掉线：status/role_ids 是授权维度，任一实际变化就在同一条 UPDATE 里
authz_version=authz_version+1（P2 读侧按会话 authz_version 比对，不匹配即 401）；
仅 display_name/organization_id 变更不递增 authz_version，旧会话不被误杀。
"""

from typing import Any

from sqlalchemy import delete, false, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import (
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VALIDATION_FAILED,
    VERSION_CONFLICT,
)
from app.modules.identity import audit, repository
from app.modules.identity.models import (
    MemberRole,
    Membership,
    Organization,
    Role,
    RolePermission,
)
from app.modules.identity.services import roles as roles_svc
from app.modules.identity.services.common import ServiceError, rowcount

# SM02 成员状态机中 PATCH 可触发的出边：invited 只能被移除——转 active 的唯一合法
# 路径是接受有效邀请（POST /invitations/accept），不经 PATCH 直接激活；
# active⇄disabled 需管理员显式操作；任一可移除状态可转 removed；
# removed 是终态不复活（历史 actor 记录保留）
_SM02_ALLOWED: dict[str, set[str]] = {
    "invited": {"removed"},
    "active": {"disabled", "removed"},
    "disabled": {"active", "removed"},
    "removed": set(),
}

# 修改白名单：与 OPENAPI-31 PatchMemberRequest 的已批准字段子集一致
_CHANGE_KEYS = frozenset({"display_name", "organization_id", "status", "role_ids"})

_DISPLAY_NAME_MAX = 80

# 固定文案：预检与 IntegrityError 兜底共用，保证并发窗口内外语义一致且不泄漏底层错误
_MEMBER_NOT_FOUND_MSG = "成员不存在"
_ORG_NOT_FOUND_MSG = "组织不存在"
_ROLE_SCOPE_MSG = "role_ids 含非本租户角色"
_INTEGRITY_FALLBACK_MSG = "成员数据冲突，请刷新后重试"
_VERSION_MSG = "版本不匹配，请重新读取后重试"
_REMOVED_MSG = "已移除成员不可修改"

_VERSION_STALE_DETAILS = [{"field": "version", "reason": "stale"}]


def _clean_display_name(name: str) -> str:
    cleaned = name.strip()
    # VARCHAR(80) 超宽会变成 MySQL Data too long 冒充 500：应用层先拒
    if not cleaned:
        raise ServiceError(INVALID_REQUEST, "成员名称不能为空", status_code=400)
    if len(cleaned) > _DISPLAY_NAME_MAX:
        raise ServiceError(
            INVALID_REQUEST,
            f"成员名称不能超过 {_DISPLAY_NAME_MAX} 个字符",
            status_code=400,
        )
    return cleaned


# S 支持投影键集：契约 §2 Member 白名单去掉写侧 version——S 是纯只读身份，
# 没有 If-Match/CAS 场景；按白名单重建而非删键，将来 M 视图若挂联系方式类
# 扩展字段（contact_phone_masked 等）也不会经脱敏开关漏进 S 响应
_S_MEMBER_PROJECTION = ("id", "display_name", "organization_id", "status", "role_ids")


def _view(
    member: Membership, role_ids: list[str], *, redacted: bool = False
) -> dict[str, Any]:
    """Member DTO 白名单（OPENAPI-31 Member）：不序列化 tenant_id/user_id/authz_version。

    redacted=True（S 支持读面，注册表分发携带）：行按 S 投影键集重建——version
    不出网、联系方式类字段结构性缺席；M 面默认保持契约 §2 全字段（含 version）。
    """
    row = {
        "id": member.id,
        "display_name": member.display_name,
        "organization_id": member.organization_id,
        "status": member.status,
        "role_ids": sorted(role_ids),
        "version": member.version,
    }
    if redacted:
        return {key: row[key] for key in _S_MEMBER_PROJECTION if key in row}
    return row


def _scope_conditions(resource_scope: Any) -> list[Any]:
    """grant.resource_scope → 成员行过滤条件（S 支持面行级范围，默认拒绝）。

    对象形状（契约主形状）：member_ids 显式点名优先，缺 member_ids 才按
    organization_ids 圈组织（无组织归属的成员不在任何圈内）；两键皆无、值不是
    数组、或标量等认不出的形状一律给空条件——查询侧空集即 fail-closed 空列表。
    数组形状由校验层宽容承接：元素按成员 id 收口，空数组自然为空范围。
    None 表示 M 权限门面"不带资源范围"，不加过滤——只有非 S 调用方走此分支。
    """
    if resource_scope is None:
        return []
    if isinstance(resource_scope, dict):
        member_ids = resource_scope.get("member_ids")
        if isinstance(member_ids, list):
            # 显式点名压过组织圈定：两条键同时给出时只认点名集合
            return [Membership.id.in_([str(value) for value in member_ids])]
        org_ids = resource_scope.get("organization_ids")
        if isinstance(org_ids, list):
            return [Membership.organization_id.in_([str(value) for value in org_ids])]
        return [false()]
    if isinstance(resource_scope, list):
        return [Membership.id.in_([str(value) for value in resource_scope])]
    return [false()]


def _require_version(member: Membership, expected_version: int) -> None:
    # 读侧预检：If-Match 与当前 version 不符先 409，避免白跑后续校验
    if member.version != expected_version:
        raise ServiceError(
            VERSION_CONFLICT,
            _VERSION_MSG,
            status_code=409,
            details=_VERSION_STALE_DETAILS,
        )


def _current_role_ids(session: Session, tenant_id: str, member_id: str) -> list[str]:
    return list(
        session.execute(
            select(MemberRole.role_id).where(
                MemberRole.tenant_id == tenant_id,
                MemberRole.membership_id == member_id,
            )
        )
        .scalars()
        .all()
    )


def _assert_org_exists(session: Session, tenant_id: str, org_id: str) -> None:
    # 组织归属必须同租户可见：他租户/不存在统一 404，防枚举
    row = session.execute(
        select(Organization.id).where(
            Organization.tenant_id == tenant_id, Organization.id == org_id
        )
    ).scalar_one_or_none()
    if row is None:
        raise ServiceError(RESOURCE_NOT_FOUND, _ORG_NOT_FOUND_MSG, status_code=404)


def _validate_role_ids(session: Session, tenant_id: str, role_ids: list[str]) -> None:
    # 角色必须同租户：跨租户 role_id 一旦落库，后续授权就是越权——插入前先拒
    if not role_ids:
        return
    found = session.execute(
        select(func.count())
        .select_from(Role)
        .where(Role.tenant_id == tenant_id, Role.id.in_(role_ids))
    ).scalar_one()
    if found != len(role_ids):
        raise ServiceError(VALIDATION_FAILED, _ROLE_SCOPE_MSG, status_code=422)


def _conflict_from_integrity(exc: IntegrityError) -> ServiceError:
    # 底层文本只用于判定撞了哪条约束，从而选固定文案；
    # str(IntegrityError) 含 INSERT 参数（P2 泄漏教训），任何情况下不拼进 message
    detail = str(getattr(exc, "orig", exc))
    if "fk_memberships_org" in detail:
        # 预检后组织被并发删除：回滚并报缺失，不把 FK 文本当用户文案
        return ServiceError(RESOURCE_NOT_FOUND, _ORG_NOT_FOUND_MSG, status_code=404)
    if "fk_member_roles_role" in detail:
        # 预检后角色被并发删除：与预检同语义同文案
        return ServiceError(VALIDATION_FAILED, _ROLE_SCOPE_MSG, status_code=422)
    return ServiceError(STATE_CONFLICT, _INTEGRITY_FALLBACK_MSG, status_code=409)


def list_members(
    tenant_id: str,
    *,
    limit: int,
    cursor: str | None,
    redacted: bool = False,
    resource_scope: Any = None,
) -> tuple[list[dict[str, Any]], str | None]:
    """本租户成员列表：游标分页与组织列表共用口径；role_ids 一次 IN 查询批量取回。

    resource_scope（S 支持面按 grant 圈定）：过滤并进分页查询而非回读后裁剪，
    跨页游标才不会漏行/错行；M 面缺省 None 不过滤。redacted 见 _view。
    """
    with db.session() as session:
        page, next_cursor = repository.created_at_cursor_page(
            session,
            Membership,
            tenant_id,
            limit=limit,
            cursor=cursor,
            extra_conditions=_scope_conditions(resource_scope),
        )
        member_ids = [member.id for member in page]
        role_map: dict[str, list[str]] = {member_id: [] for member_id in member_ids}
        if member_ids:
            bindings = session.execute(
                select(MemberRole.membership_id, MemberRole.role_id).where(
                    MemberRole.tenant_id == tenant_id,
                    MemberRole.membership_id.in_(member_ids),
                )
            ).all()
            for membership_id, role_id in bindings:
                role_map[membership_id].append(role_id)
        return [
            _view(member, role_map[member.id], redacted=redacted) for member in page
        ], next_cursor


def patch_member(
    tenant_id: str,
    member_id: str,
    *,
    expected_version: int,
    changes: dict[str, Any],
    actor_permissions: set[str] | None = None,
    actor_id: str | None = None,
) -> dict[str, Any]:
    """修改成员：If-Match 版本 CAS + SM02 状态迁移 + 改权即掉线的单条 UPDATE。

    status/role_ids 任一实际变化 → 同一条 UPDATE 里 authz_version+1、version+1
    WHERE version=:expected（rowcount!=1 → 409 VERSION_CONFLICT）；
    仅 display_name/organization_id 变更不递增 authz_version。
    role_ids 变更另过授权天花板（HIGH-1）：目标角色权限码并集 ⊆ 操作者当前权限集，
    未传权限集按零权限 fail-closed——路由必传会话读侧有效权限集。
    """
    unknown = set(changes) - _CHANGE_KEYS
    if unknown:
        raise ServiceError(
            INVALID_REQUEST, f"不支持的修改字段: {sorted(unknown)}", status_code=400
        )

    with db.session() as session:
        member = session.execute(
            select(Membership).where(
                Membership.tenant_id == tenant_id, Membership.id == member_id
            )
        ).scalar_one_or_none()
        if member is None:
            # 私有资源越租户统一 404，防枚举
            raise ServiceError(RESOURCE_NOT_FOUND, _MEMBER_NOT_FOUND_MSG, status_code=404)
        _require_version(member, expected_version)
        current_role_ids = sorted(_current_role_ids(session, tenant_id, member_id))
        if not changes:
            return _view(member, current_role_ids)

        # removed 是终态：不复活也不改写资料，任何再修改一律 409（SM02）
        if member.status == "removed":
            raise ServiceError(STATE_CONFLICT, _REMOVED_MSG, status_code=409)

        new_display_name = (
            _clean_display_name(changes["display_name"])
            if "display_name" in changes
            else member.display_name
        )
        new_organization_id = (
            changes["organization_id"]
            if "organization_id" in changes
            else member.organization_id
        )
        if "organization_id" in changes and new_organization_id is not None:
            _assert_org_exists(session, tenant_id, new_organization_id)

        new_status = changes["status"] if "status" in changes else member.status
        status_changed = "status" in changes and new_status != member.status
        if status_changed and new_status not in _SM02_ALLOWED[member.status]:
            # 邀请激活的唯一路径是接受邀请：文案直接指路，不让操作者在状态机上试错
            if member.status == "invited" and new_status == "active":
                message = "邀请成员须经 accept 激活"
            else:
                message = f"成员状态不能从 {member.status} 迁移到 {new_status}"
            raise ServiceError(STATE_CONFLICT, message, status_code=409)

        new_role_ids = current_role_ids
        roles_changed = False
        if "role_ids" in changes:
            new_role_ids = sorted({str(role_id) for role_id in changes["role_ids"]})
            _validate_role_ids(session, tenant_id, new_role_ids)
            # 授权天花板（HIGH-1 成员改权）：绑定角色的权限码并集必须落在操作者
            # 当前权限集内——否则持 members.update 者可把任何人（含自己）提权到
            # 自己没有的码；拒绝发生在任何写入前，member_roles 零落库
            requested_codes = {
                row[0]
                for row in session.execute(
                    select(RolePermission.permission_code).where(
                        RolePermission.tenant_id == tenant_id,
                        RolePermission.role_id.in_(new_role_ids),
                    )
                )
            }
            roles_svc.assert_grantable(actor_permissions or set(), requested_codes)
            roles_changed = new_role_ids != current_role_ids

        values: dict[str, Any] = {"version": expected_version + 1}
        if "display_name" in changes:
            values["display_name"] = new_display_name
        if "organization_id" in changes:
            values["organization_id"] = new_organization_id
        if "status" in changes:
            values["status"] = new_status
        # 改权即掉线：status/role_ids 实际变化才递增 authz_version；
        # 增量表达式在数据库侧 +1，与 version CAS 谓词合并在同一条 UPDATE 里原子完成
        if status_changed or roles_changed:
            values["authz_version"] = Membership.authz_version + 1

        try:
            result = session.execute(
                update(Membership)
                .where(
                    Membership.tenant_id == tenant_id,
                    Membership.id == member_id,
                    Membership.version == expected_version,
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
            if roles_changed:
                # 角色集整表替换：先删本成员旧绑定再插新集合，同事务与状态更新一起提交
                session.execute(
                    delete(MemberRole).where(
                        MemberRole.tenant_id == tenant_id,
                        MemberRole.membership_id == member_id,
                    )
                )
                for role_id in new_role_ids:
                    session.add(
                        MemberRole(
                            tenant_id=tenant_id,
                            membership_id=member_id,
                            role_id=role_id,
                        )
                    )
            if actor_id is not None and roles_changed:
                audit.record_tenant_audit(
                    session,
                    tenant_id=tenant_id,
                    actor_id=actor_id,
                    action="member.roles_changed",
                    resource_type="member",
                    resource_id=member_id,
                    redacted_diff={
                        "before_role_ids": current_role_ids,
                        "after_role_ids": new_role_ids,
                    },
                )
            if actor_id is not None and status_changed:
                audit.record_tenant_audit(
                    session,
                    tenant_id=tenant_id,
                    actor_id=actor_id,
                    action="member.status_changed",
                    resource_type="member",
                    resource_id=member_id,
                    redacted_diff={
                        "before_status": member.status,
                        "after_status": new_status,
                    },
                )
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise _conflict_from_integrity(exc) from exc

        return {
            "id": member_id,
            "display_name": new_display_name,
            "organization_id": new_organization_id,
            "status": new_status,
            "role_ids": new_role_ids,
            "version": expected_version + 1,
        }
