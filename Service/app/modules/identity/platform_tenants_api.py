"""P 面租户元数据与域名验证意图路由（API02）+ M 面域名脱敏列表。

P 路由复用 platform_api 的独立 Cookie 守卫（P_SESSION/_actor 单源 import，不复制）：
M Cookie（wa_session）不被识别 → 401。权限门与 M 面共用 api._require_permission
同款判定，按平台种子码分端点挂门：租户/域名面用 platform.tenant.create/read/update，
支持申请面与换 S 会话面（发起侧同域）用 platform.support.request；写操作
Origin/CSRF 走 api.check_csrf（与 /platform-auth 写端点同源）。M GET /domains 走
M 会话（api._actor）+ domains.read——回脱敏列表，M 无域名写面、改不了 verified_at。
"""

from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app import db
from app.contracts.schemas import (
    ErrorBody,
    ListEnvelope,
    PageMeta,
    SingleEnvelope,
)
from app.core.request_id import get_request_id
from app.modules.identity import schemas as sch
from app.modules.identity.api import (
    AUTH_ERROR_RESPONSES,
    M_SESSION,
    _if_match_version,
    _require_permission,
    _tenant_id,
    check_csrf,
)
from app.modules.identity.api import (
    _actor as m_actor,
)
from app.modules.identity.platform_api import P_SESSION, _envelope
from app.modules.identity.platform_api import _actor as p_actor
from app.modules.identity.services import support_access, support_sessions, tenant_admin
from app.modules.identity.support_api import set_support_cookie

# P 面租户/域名路由：security scheme P 单源于 platform_api.P_SESSION（同 cookie 实例）
router = APIRouter(tags=["identity-platform"])
# M 面 /domains：与 M 会话同守卫，标签跟 identity 组（org_router 同款）
m_domains_router = APIRouter(tags=["identity"])

# PATCH 白名单（API-CONTRACT §API02 五字段 + §2 补充 description）：只把 DTO 里
# 显式出现的字段交给服务层；白名单外字段在 DTO extra=forbid 处已 422
_PATCH_TENANT_FIELDS = (
    "name",
    "description",
    "timezone",
    "expires_at",
    "status",
    "plan_id",
)


def _list_envelope(rows: list[dict[str, Any]], limit: int, next_cursor: str | None):
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    ).model_dump()


@router.get(
    "/tenants",
    response_model=ListEnvelope[sch.TenantView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(P_SESSION)],
)
def get_tenants(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    # 租户列表：platform.tenant.read 门 + G 表游标分页（§1 禁止默认无限范围），只读不校验 CSRF
    actor_view, _ = p_actor(request)
    _require_permission(actor_view, "platform.tenant.read")
    rows, next_cursor = tenant_admin.list_tenants(limit=limit, cursor=cursor)
    return _list_envelope(rows, limit, next_cursor)


@router.post(
    "/tenants",
    status_code=201,
    response_model=SingleEnvelope[sch.TenantView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(P_SESSION)],
)
def post_tenants(body: sch.CreateTenantRequest, request: Request, response: Response):
    # 创建：platform.tenant.create 权限门先于 Origin/CSRF；201+Location+初始 ETag（§1）
    actor_view, session_id = p_actor(request)
    _require_permission(actor_view, "platform.tenant.create")
    check_csrf(request, session_id)
    data = tenant_admin.create_tenant(
        code=body.code,
        name=body.name,
        timezone=body.timezone,
        # 套餐域 T11 未建：plan_id 只透传 UUID 形状，不校验存在性（DEC09 关联，见服务层）
        plan_id=str(body.plan_id),
        # 初始管理员开通语义契约未定义：admin_email 只作边界字段接收（见服务层）
        admin_email=body.admin_email,
        expires_at=body.expires_at,
    )
    response.headers["Location"] = f"/api/v1/tenants/{data['id']}"
    response.headers["ETag"] = f'"{data["version"]}"'
    return _envelope(data)


@router.get(
    "/tenants/{tenant_id}",
    response_model=SingleEnvelope[sch.TenantView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(P_SESSION)],
)
def get_tenant(tenant_id: UUID, request: Request, response: Response):
    # 详情：platform.tenant.read 门；回 ETag 供后续 If-Match CAS 先读版本（§1）
    actor_view, _ = p_actor(request)
    _require_permission(actor_view, "platform.tenant.read")
    data = tenant_admin.get_tenant(str(tenant_id))
    response.headers["ETag"] = f'"{data["version"]}"'
    return _envelope(data)


@router.patch(
    "/tenants/{tenant_id}",
    response_model=SingleEnvelope[sch.TenantView],
    responses={
        **cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
        428: {"model": ErrorBody},
    },
    dependencies=[Depends(P_SESSION)],
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Current TenantView.version as \"<version>\"",
                "schema": {"type": "string"},
            }
        ]
    },
)
def patch_tenant(
    tenant_id: UUID,
    body: sch.PatchTenantRequest,
    request: Request,
    response: Response,
):
    # 更新：platform.tenant.update 门 → Origin/CSRF → If-Match（缺头 428、版本不符 409）
    actor_view, session_id = p_actor(request)
    _require_permission(actor_view, "platform.tenant.update")
    check_csrf(request, session_id)
    expected_version = _if_match_version(request)
    changes: dict[str, Any] = {}
    for field in _PATCH_TENANT_FIELDS:
        if field in body.model_fields_set:
            changes[field] = getattr(body, field)
    data = tenant_admin.update_tenant(
        str(tenant_id), expected_version=expected_version, changes=changes
    )
    response.headers["ETag"] = f'"{data["version"]}"'
    return _envelope(data)


@router.get(
    "/tenants/{tenant_id}/domains",
    response_model=ListEnvelope[sch.DomainView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(P_SESSION)],
)
def get_tenant_domains(
    tenant_id: UUID,
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    # 租户域名列表（P）：platform.tenant.read 门 + 该租户游标分页；DTO 与 M 面同款脱敏
    actor_view, _ = p_actor(request)
    _require_permission(actor_view, "platform.tenant.read")
    rows, next_cursor = tenant_admin.list_domains(
        str(tenant_id), limit=limit, cursor=cursor
    )
    return _list_envelope(rows, limit, next_cursor)


@router.post(
    "/tenants/{tenant_id}/domains",
    status_code=201,
    response_model=SingleEnvelope[sch.DomainCreateView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(P_SESSION)],
)
def post_domain(
    tenant_id: UUID,
    body: sch.CreateDomainRequest,
    request: Request,
    response: Response,
):
    # 创建验证意图：域名是租户元数据写面（无独立 domain.create 种子码）→ platform.tenant.update 门
    actor_view, session_id = p_actor(request)
    _require_permission(actor_view, "platform.tenant.update")
    check_csrf(request, session_id)
    data = tenant_admin.create_domain(str(tenant_id), host=body.host)
    # Location 指向新资源标识；单资源 GET 面契约未定义，回读走列表接口
    response.headers["Location"] = (
        f"/api/v1/tenants/{tenant_id}/domains/{data['id']}"
    )
    response.headers["ETag"] = f'"{data["version"]}"'
    return _envelope(data)


@router.post(
    "/tenants/{tenant_id}/domains/{id}/verify",
    status_code=202,
    response_model=SingleEnvelope[sch.JobView],
    responses={
        202: {"model": SingleEnvelope[sch.JobView]},
        **cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    },
    dependencies=[Depends(P_SESSION)],
)
def verify_domain(tenant_id: UUID, id: UUID, request: Request):
    # 验证入口只排队 Platform Job；DNS 查询与域名启用由独立 worker 在持有可信证据后执行。
    actor_view, session_id = p_actor(request)
    _require_permission(actor_view, "platform.tenant.update")
    check_csrf(request, session_id)
    data = tenant_admin.request_domain_verification(
        str(tenant_id),
        str(id),
        actor_id=str(actor_view["platform_member_id"]),
    )
    return _envelope(data)


@router.post(
    "/tenants/{tenant_id}/support-access-requests",
    status_code=201,
    response_model=SingleEnvelope[sch.SupportAccessRequestView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(P_SESSION)],
)
def post_support_access_request(
    tenant_id: UUID,
    body: sch.CreateSupportAccessRequest,
    request: Request,
    response: Response,
):
    # 支持申请（P 发起）：platform.support.request 种子码门（…104"P 发起支持申请"，
    # 发起与自查同域，不借租户元数据门）→ Origin/CSRF；身份服务端推导——
    # support_user_id 取 P 会话平台成员，decision 显式 pending，未批准零支持身份（O10）
    actor_view, session_id = p_actor(request)
    _require_permission(actor_view, "platform.support.request")
    check_csrf(request, session_id)
    data = support_access.create_request(
        str(tenant_id),
        support_user_id=str(actor_view["platform_member_id"]),
        requested_actions=list(body.requested_actions),
        requested_resource_scope=dict(body.requested_resource_scope),
        reason=body.reason,
        expires_at=body.expires_at,
    )
    response.headers["Location"] = (
        f"/api/v1/tenants/{tenant_id}/support-access-requests/{data['id']}"
    )
    # ETag 给后续 If-Match CAS 的初始版本：批准面以申请 version 做乐观并发（§2）
    response.headers["ETag"] = f'"{data["version"]}"'
    return _envelope(data)


@router.get(
    "/tenants/{tenant_id}/support-access-requests",
    response_model=ListEnvelope[sch.SupportAccessRequestView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(P_SESSION)],
)
def get_tenant_support_access_requests(
    tenant_id: UUID,
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    # P 本人申请列表（自查）：与发起同挂 platform.support.request 门（发起与自查同域），
    # 并按会话平台成员收口——P 只见自己提交的申请，不回他人的 support_user 记录
    actor_view, _ = p_actor(request)
    _require_permission(actor_view, "platform.support.request")
    rows, next_cursor = support_access.list_requests(
        str(tenant_id),
        support_user_id=str(actor_view["platform_member_id"]),
        decision=None,
        limit=limit,
        cursor=cursor,
    )
    return _list_envelope(rows, limit, next_cursor)


@router.post(
    "/tenants/{tenant_id}/support-sessions",
    status_code=201,
    response_model=SingleEnvelope[sch.SupportSessionView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(P_SESSION)],
)
def post_support_session(
    tenant_id: UUID,
    body: sch.CreateSupportSessionRequest,
    request: Request,
    response: Response,
):
    # 换 S 会话（P 发起）：platform.support.request 种子码门（…104，与申请发起同域同码）
    # → Origin/CSRF → 服务层签发瞬间三重绑定全重验（grant 越租户 404、撤销/过期 403、
    # P 会话 401、主体同一性 403——他人借换同撤销文案、resource_scope 现读），
    # TTL=2h 且不超 grant.expires_at（SM01）；
    # Set-Cookie 落独立 wa_support_session——S 不冒充 M/P，201 响应体即 SupportSessionView
    actor_view, session_id = p_actor(request)
    _require_permission(actor_view, "platform.support.request")
    check_csrf(request, session_id)
    with db.session() as db_session:
        issued = support_sessions.issue_support_session(
            db_session,
            tenant_id=str(tenant_id),
            grant_id=str(body.grant_id),
            platform_session_id=session_id,
        )
    set_support_cookie(response, request, str(issued["token"]))
    # §1 创建 201+Location：指向新会话标识（读取面无单资源 GET，退出经 DELETE 同路径，
    # 与 Task 2 批准面 Location 指向仅含 DELETE 的 grant 同口径）
    response.headers["Location"] = (
        f"/api/v1/support-sessions/{issued['view']['support_session_id']}"
    )
    response.headers["Cache-Control"] = "no-store"
    return _envelope(issued["view"])


@m_domains_router.get(
    "/domains",
    response_model=ListEnvelope[sch.DomainView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_my_domains(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    # 本租户域名脱敏列表：domains.read 门（restricted 会话保留通道亦含此码）
    # + 会话租户收口——不接受请求体/query 指定租户（§1 身份规则）
    actor_view, session_id = m_actor(request)
    _require_permission(actor_view, "domains.read")
    rows, next_cursor = tenant_admin.list_domains(
        _tenant_id(session_id), limit=limit, cursor=cursor
    )
    return _list_envelope(rows, limit, next_cursor)
