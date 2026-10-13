"""支持访问申请/待办/批准/撤销（F03.03 API03）：L6 行锁短事务、申请者不能自批、批准子集。

批准在单条 SELECT ... FOR UPDATE 锁定申请行的短事务内完成：自批/状态/版本/子集
四道校验全过才建 grant 并回写 decision，任一步失败整体回滚——杜绝"grant 已建而申请
仍 pending"的半批准状态。自批按自然人判定（P 侧申请者与 M 批准人同一 user 即拒）：
两边分属 platform_memberships 与 memberships 不同 id 空间，直接比主键永远不相等、
防线会形同虚设。范围子集递归支持对象/数组两种 JSON 形状，越界项按契约 details 逐码
列出。撤销是软删：revoked_at 置位即失效，重复撤销幂等（契约 DELETE 无 409 响应位）。
"""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import (
    FORBIDDEN,
    INTERNAL,
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VALIDATION_FAILED,
    VERSION_CONFLICT,
)
from app.core.request_id import get_request_id
from app.modules.identity import audit
from app.modules.identity.models import (
    Membership,
    PlatformMembership,
    SupportAccessGrant,
    SupportAccessRequest,
    Tenant,
)
from app.modules.identity.services.common import ServiceError, iso, now

# 固定文案：预检与 IntegrityError 兜底共用，保证并发窗口内外语义一致且不泄漏底层错误
_REQUEST_NOT_FOUND_MSG = "支持申请不存在"
_TENANT_NOT_FOUND_MSG = "租户不存在"
_GRANT_NOT_FOUND_MSG = "支持授权不存在"
_SELF_APPROVAL_MSG = "申请者不能批准自己的支持申请"
_DECIDED_MSG = "支持申请已处理，不能重复批准"
_SUBSET_MSG = "批准范围必须是原申请范围的子集"
_INTEGRITY_FALLBACK_MSG = "支持申请数据冲突，请刷新后重试"
_VERSION_MSG = "版本不匹配，请重新读取后重试"
# 游标签名失效文案与 repository.created_at_cursor_page 同口径
_BAD_CURSOR_MSG = "cursor 无效或已失效"

_VERSION_STALE_DETAILS = [{"field": "version", "reason": "stale"}]


def _naive_utc(value: datetime) -> datetime:
    # DTO 收到的 date-time 可带时区；库内统一 UTC 无时区（DATA-MODEL-SPEC D02）
    if value.tzinfo is not None:
        return value.astimezone(UTC).replace(tzinfo=None)
    return value


def _load_json_cell(value: Any) -> Any:
    # text() 直取 JSON 列拿到驱动返回的 JSON 文本，统一 loads 还原（工厂测试同口径）
    return json.loads(value)


def _uuid_str(value: bytes) -> str:
    # text() 直读 BINARY(16) 不经 TypeDecorator：拿到原始字节，还原 36 位串后才能
    # 再进 UNHEX(REPLACE(:id,...)) 参数——字节直传会被 MySQL 当字面量拒收（1411）
    return str(uuid.UUID(bytes=bytes(value)))


def _request_view(row: Any) -> dict[str, Any]:
    """SupportAccessRequestView 白名单（OPENAPI-31）：不出网 support_user_id/tenant_id/grant_id。"""
    return {
        "id": row.id,
        "reason": row.reason,
        "requested_actions": row.requested_actions,
        "requested_resource_scope": row.requested_resource_scope,
        "decision": row.decision,
        "decided_by": row.decided_by,
        "expires_at": iso(row.expires_at),
        "version": row.version,
    }


def _grant_view(
    *, grant_id: str, allowed_actions: list[str], resource_scope: Any, expires_at: datetime
) -> dict[str, Any]:
    """SupportAccessGrantView 白名单（OPENAPI-31）：不出网 reason/approved_by/version 等内部列。"""
    return {
        "id": grant_id,
        "allowed_actions": allowed_actions,
        "resource_scope": resource_scope,
        "expires_at": iso(expires_at),
        "revoked_at": None,
    }


def _code(value: Any) -> str:
    # details.reason 用越界码本身：字符串原样返回，集合形状给稳定 JSON 串
    if isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _scope_violations(approved: Any, requested: Any) -> list[dict[str, str]]:
    """resource_scope 子集越界列举：对象逐键（值再递归）、数组逐元素、标量须相等。

    形状错配（对象 vs 数组）不算子集——批准范围只能在申请同一形状内收窄；
    返回空列表当且仅当 approved ⊆ requested，非空时每项 reason 是越界码本身。
    """
    if isinstance(approved, dict) and isinstance(requested, dict):
        details: list[dict[str, str]] = []
        for key, value in approved.items():
            if key not in requested:
                details.append({"field": "resource_scope", "reason": str(key)})
            else:
                details.extend(_scope_violations(value, requested[key]))
        return details
    if isinstance(approved, list) and isinstance(requested, list):
        details = []
        for item in approved:
            # 元素被任一候选包含即合法（数组对数组是元素级子集，不是全等）
            if any(_scope_violations(item, candidate) == [] for candidate in requested):
                continue
            details.append({"field": "resource_scope", "reason": _code(item)})
        return details
    if approved == requested:
        return []
    return [{"field": "resource_scope", "reason": _code(approved)}]


def _subset_details(
    allowed_actions: list[str],
    requested_actions: Any,
    resource_scope: Any,
    requested_resource_scope: Any,
) -> list[dict[str, str]]:
    # 批准范围必须是申请子集（API03）：动作逐个包含检查 + 范围递归子集，
    # 越界项按契约 details 逐码列出（field=越界维度、reason=越界码本身）
    details: list[dict[str, str]] = []
    for action in allowed_actions:
        if action not in requested_actions:
            details.append({"field": "allowed_actions", "reason": str(action)})
    details.extend(_scope_violations(resource_scope, requested_resource_scope))
    return details


def create_request(
    tenant_id: str,
    *,
    support_user_id: str,
    requested_actions: list[str],
    requested_resource_scope: dict[str, Any],
    reason: str,
    expires_at: datetime,
) -> dict[str, Any]:
    """P 提交支持申请：租户必须存在（404）；decision 显式 pending——未批准零支持身份。"""
    expires_at = _naive_utc(expires_at)
    with db.session() as session:
        tenant_exists = session.execute(
            select(Tenant.id).where(Tenant.id == tenant_id)
        ).scalar_one_or_none()
        if tenant_exists is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _TENANT_NOT_FOUND_MSG, status_code=404)
        request = SupportAccessRequest(
            tenant_id=tenant_id,
            support_user_id=support_user_id,
            requested_actions=list(requested_actions),
            requested_resource_scope=requested_resource_scope,
            reason=reason,
            expires_at=expires_at,
            # 三态由服务层显式赋值（库层无默认）：新申请恒 pending，O10 两列保持 NULL
            decision="pending",
            decided_by=None,
            grant_id=None,
        )
        session.add(request)
        try:
            session.commit()
        except IntegrityError as exc:
            # 被支持者外键在预检后被并发改写的兜底：固定文案，str(exc) 不进 message
            session.rollback()
            raise ServiceError(
                STATE_CONFLICT, _INTEGRITY_FALLBACK_MSG, status_code=409
            ) from exc
    return _request_view(request)


def list_requests(
    tenant_id: str,
    *,
    support_user_id: str | None,
    decision: str | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    """支持申请分页：P 本人模式按 support_user_id 过滤，M 待办模式按 decision=pending 过滤。

    游标锚点与列表同一租户+过滤条件：格式非法/锚点被过滤条件排除统一 400（与 G 表口径
    同文案），不泄露游标是否指向存在的行。
    """
    with db.session() as session:
        stmt = select(SupportAccessRequest).where(
            SupportAccessRequest.tenant_id == tenant_id
        )
        if support_user_id is not None:
            stmt = stmt.where(SupportAccessRequest.support_user_id == support_user_id)
        if decision is not None:
            stmt = stmt.where(SupportAccessRequest.decision == decision)
        if cursor is not None:
            try:
                anchor_id = str(uuid.UUID(cursor))
            except ValueError as exc:
                raise ServiceError(INVALID_REQUEST, _BAD_CURSOR_MSG, status_code=400) from exc
            anchor_stmt = select(SupportAccessRequest.created_at).where(
                SupportAccessRequest.tenant_id == tenant_id,
                SupportAccessRequest.id == anchor_id,
            )
            if support_user_id is not None:
                anchor_stmt = anchor_stmt.where(
                    SupportAccessRequest.support_user_id == support_user_id
                )
            if decision is not None:
                anchor_stmt = anchor_stmt.where(SupportAccessRequest.decision == decision)
            anchor = session.execute(anchor_stmt).scalar_one_or_none()
            if anchor is None:
                raise ServiceError(INVALID_REQUEST, _BAD_CURSOR_MSG, status_code=400)
            stmt = stmt.where(
                or_(
                    SupportAccessRequest.created_at > anchor,
                    and_(
                        SupportAccessRequest.created_at == anchor,
                        SupportAccessRequest.id > anchor_id,
                    ),
                )
            )
        rows = list(
            session.execute(
                stmt.order_by(SupportAccessRequest.created_at, SupportAccessRequest.id)
                .limit(limit + 1)
            )
            .scalars()
            .all()
        )
        page = rows[:limit]
        next_cursor = page[-1].id if len(rows) > limit else None
    return [_request_view(row) for row in page], next_cursor


def _apply_approval(
    session: Session,
    *,
    tenant_id: str,
    request_id: str,
    grant_id: str,
    actor_id: str,
    expected_version: int,
    current: datetime,
) -> None:
    # 申请行回写与 grant INSERT 同事务：approved + O10 指针 + 决定人 + 版本推进一次到位；
    # 行已被上方 FOR UPDATE 锁定，此写与校验读之间无并发改写窗口（L6 裁决）
    session.execute(
        text(
            "UPDATE support_access_requests SET decision='approved',"
            " grant_id=UNHEX(REPLACE(:g,'-','')), decided_by=UNHEX(REPLACE(:actor,'-','')),"
            " version=version+1, updated_at=:now"
            " WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) AND id=UNHEX(REPLACE(:i,'-',''))"
            " AND version=:expected"
        ),
        {
            "g": grant_id,
            "actor": actor_id,
            "now": current,
            "t": tenant_id,
            "i": request_id,
            "expected": expected_version,
        },
    )


def approve_request(
    tenant_id: str,
    request_id: str,
    actor_id: str,
    *,
    expected_version: int,
    allowed_actions: list[str],
    resource_scope: dict[str, Any],
    expires_at: datetime,
) -> dict[str, Any]:
    """M 批准支持申请（L6 行锁短事务）：锁行 → 自批 403 → 已决/版本 409 → 子集 422
    → 建 grant + 回写 decision 同事务提交，任一步失败全回滚。actor_id=批准人 membership。"""
    expires_at = _naive_utc(expires_at)
    with db.session() as session:
        # 行锁读：后续校验与写入都基于这一行的锁定快照，并发批准在此串行化
        row = session.execute(
            text(
                "SELECT id, support_user_id, requested_actions, requested_resource_scope,"
                " reason, decision, version FROM support_access_requests"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) AND id=UNHEX(REPLACE(:i,'-',''))"
                " FOR UPDATE"
            ),
            {"t": tenant_id, "i": request_id},
        ).first()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _REQUEST_NOT_FOUND_MSG, status_code=404)
        # 自批=自我授权：申请者（P 侧自然人）与批准人（本租户 M 成员）同一 user 即拒——
        # 两面分属不同 membership 表，必须回到 users 层比对，直接比主键永远不相等
        applicant_user = session.execute(
            select(PlatformMembership.user_id).where(
                PlatformMembership.id == row.support_user_id
            )
        ).scalar_one_or_none()
        approver_user = session.execute(
            select(Membership.user_id).where(
                Membership.tenant_id == tenant_id, Membership.id == actor_id
            )
        ).scalar_one_or_none()
        if applicant_user == approver_user:
            raise ServiceError(FORBIDDEN, _SELF_APPROVAL_MSG, status_code=403)
        if row.decision != "pending":
            raise ServiceError(STATE_CONFLICT, _DECIDED_MSG, status_code=409)
        if row.version != expected_version:
            raise ServiceError(
                VERSION_CONFLICT,
                _VERSION_MSG,
                status_code=409,
                details=_VERSION_STALE_DETAILS,
            )
        details = _subset_details(
            list(allowed_actions),
            _load_json_cell(row.requested_actions),
            resource_scope,
            _load_json_cell(row.requested_resource_scope),
        )
        if details:
            raise ServiceError(VALIDATION_FAILED, _SUBSET_MSG, status_code=422, details=details)

        grant_id = str(uuid.uuid4())
        current = now()
        # 行锁读出的被支持者是原始字节：还原成规范 UUID 串再入 INSERT 参数
        support_user_id = _uuid_str(row.support_user_id)
        try:
            # 显式列清单落库：created/updated/version 与 revoked_at=NULL 都由服务层赋值，
            # reason 继承申请理由（批准 DTO 不带 reason，但 grant 行该列非空）
            session.execute(
                text(
                    "INSERT INTO support_access_grants (tenant_id, id, created_at,"
                    " updated_at, version, support_user_id, approved_by, reason,"
                    " allowed_actions, resource_scope, expires_at, revoked_at)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')), UNHEX(REPLACE(:g,'-','')),"
                    " :now, :now, 1, UNHEX(REPLACE(:su,'-','')), UNHEX(REPLACE(:actor,'-','')),"
                    " :reason, :allowed_actions, :resource_scope, :expires_at, NULL)"
                ),
                {
                    "t": tenant_id,
                    "g": grant_id,
                    "now": current,
                    "su": support_user_id,
                    "actor": actor_id,
                    "reason": row.reason,
                    "allowed_actions": json.dumps(list(allowed_actions), ensure_ascii=False),
                    "resource_scope": json.dumps(resource_scope, ensure_ascii=False),
                    "expires_at": expires_at,
                },
            )
            _apply_approval(
                session,
                tenant_id=tenant_id,
                request_id=request_id,
                grant_id=grant_id,
                actor_id=actor_id,
                expected_version=expected_version,
                current=current,
            )
            try:
                trace_id = get_request_id()
                if trace_id == "-":
                    trace_id = f"service:{request_id}"
                audit.record_tenant_audit(
                    session,
                    tenant_id=tenant_id,
                    actor_id=actor_id,
                    action="support_access.approve",
                    resource_type="support_access_request",
                    resource_id=request_id,
                    trace_id=trace_id,
                    redacted_diff={
                        "decision": {"from": "pending", "to": "approved"},
                        "grant_id": grant_id,
                        "allowed_actions": list(allowed_actions),
                        "expires_at": iso(expires_at),
                    },
                )
            except Exception as exc:
                session.rollback()
                raise ServiceError(
                    INTERNAL,
                    "审计记录失败，操作未完成",
                    status_code=500,
                ) from exc
            session.commit()
        except IntegrityError as exc:
            # 复合外键拒绝（批准人非本租户成员等）：回滚全量，固定文案不含 INSERT 参数
            session.rollback()
            raise ServiceError(
                STATE_CONFLICT, _INTEGRITY_FALLBACK_MSG, status_code=409
            ) from exc
    return _grant_view(
        grant_id=grant_id,
        allowed_actions=list(allowed_actions),
        resource_scope=resource_scope,
        expires_at=expires_at,
    )


def revoke_grant(tenant_id: str, grant_id: str) -> None:
    """M 撤销支持授权：软删置位 revoked_at 即失效（行保留供审计）；按租户收口 404；
    重复撤销幂等——契约 DELETE 无 409 响应位，保持首个 revoked_at 不被覆盖。"""
    with db.session() as session:
        exists = session.execute(
            select(SupportAccessGrant.id).where(
                SupportAccessGrant.tenant_id == tenant_id,
                SupportAccessGrant.id == grant_id,
            )
        ).scalar_one_or_none()
        if exists is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _GRANT_NOT_FOUND_MSG, status_code=404)
        session.execute(
            text(
                "UPDATE support_access_grants SET revoked_at=:now, updated_at=:now,"
                " version=version+1"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) AND id=UNHEX(REPLACE(:i,'-',''))"
                " AND revoked_at IS NULL"
            ),
            {"t": tenant_id, "i": grant_id, "now": now()},
        )
        session.commit()
