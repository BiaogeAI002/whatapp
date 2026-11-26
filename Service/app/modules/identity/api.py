"""Tenant M-face authentication endpoints (API01); P and S remain separate scopes."""

import hmac
import ipaddress
import re
from datetime import datetime
from typing import Annotated, Any, Literal, cast
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.security import APIKeyCookie
from sqlalchemy import select

from app import db
from app.contracts.schemas import (
    IDEMPOTENCY_KEY_HEADER,
    IDEMPOTENCY_KEY_PATTERN,
    ErrorBody,
    ListEnvelope,
    PageMeta,
    SingleEnvelope,
)
from app.core.errors import (
    AUTH_REQUIRED,
    FORBIDDEN,
    INVALID_REQUEST,
    PRECONDITION_REQUIRED,
)
from app.core.request_id import get_request_id
from app.modules.identity import schemas as sch
from app.modules.identity import security as sec
from app.modules.identity import service
from app.modules.identity.models import AuthSession
from app.modules.identity.services import invitations as invitation_svc
from app.modules.identity.services import job_cancel as job_cancel_svc
from app.modules.identity.services import job_retry as job_retry_svc
from app.modules.identity.services import jobs as job_svc
from app.modules.identity.services import members as member_svc
from app.modules.identity.services import online_members, session_admin, support_access
from app.modules.identity.services import organizations as orgs
from app.modules.identity.services import password_reset as reset_svc
from app.modules.identity.services import roles as role_svc
from app.modules.identity.services import sessions as session_svc
from app.modules.identity.services.common import iso

router = APIRouter(prefix="/auth", tags=["identity"])
SESSION_COOKIE = "wa_session"
M_SESSION = APIKeyCookie(name=SESSION_COOKIE, scheme_name="M", auto_error=False)
AUTH_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: {"model": ErrorBody}
    for status in (400, 401, 403, 404, 409, 500, 503)
}
# 429 RATE_LIMITED 必须回 Retry-After 秒数（API-CONTRACT §1）：
# 响应声明带上该头，锁定工件与生成的 TS 类型才如实反映运行时行为
AUTH_ERROR_RESPONSES[429] = {
    "model": ErrorBody,
    "headers": {
        "Retry-After": {
            "description": "Seconds to wait before retrying",
            "schema": {"type": "integer"},
        }
    },
}
# G10：428 只属于真正做 If-Match 前置的路由。默认错误集不含 428，
# 需要 428 的 operation 显式选用本变体（不要再塞回共享 ERROR_RESPONSES）。
PRECONDITION_RESPONSES: dict[int | str, dict[str, Any]] = {
    **AUTH_ERROR_RESPONSES,
    428: {"model": ErrorBody},
}
RETRY_JOB_RESPONSES: dict[int | str, dict[str, Any]] = {
    **AUTH_ERROR_RESPONSES,
    200: {
        "model": SingleEnvelope[sch.JobView],
        "description": "Idempotent replay of the same retry request",
    },
    202: {
        "model": SingleEnvelope[sch.JobView],
        "description": "A new retry child was created",
    },
    428: {
        "model": ErrorBody,
        "description": "If-Match is required",
    },
}
CANCEL_JOB_RESPONSES: dict[int | str, dict[str, Any]] = {
    **AUTH_ERROR_RESPONSES,
    200: {
        "model": SingleEnvelope[sch.JobView],
        "description": "Job cancelled immediately",
    },
    202: {
        "model": SingleEnvelope[sch.JobView],
        "description": "Running Job cancellation request accepted",
    },
    428: {
        "model": ErrorBody,
        "description": "If-Match is required",
    },
}


# M 面组织域路由：与 /auth 同一 M Cookie/CSRF 守卫，但不挂 /auth 前缀（API02 路径组）
org_router = APIRouter(tags=["identity"])


def _trace() -> str:
    return get_request_id()


def _tenant_id(session_id: str) -> str:
    # 业务写入的租户身份只能来自已验真的 M 会话：按会话行取归属租户，
    # 不接受请求体/query 里的 tenant 选择（API-CONTRACT §1 身份规则）
    with db.session() as session:
        tenant_id = session.execute(
            select(AuthSession.tenant_id).where(AuthSession.id == session_id)
        ).scalar_one_or_none()
    if tenant_id is None:
        raise service.ServiceError(AUTH_REQUIRED, "会话无效或已过期", status_code=401)
    return tenant_id


def _if_match_version(request: Request) -> int:
    # 可变对象更新必须带唯一的 If-Match：缺头 428 先读版本，版本不符由服务层 409；
    # 多个独立字段会让代理与服务对 CAS 版本产生歧义，统一按非法请求 400。
    raw_values = request.headers.getlist("if-match")
    if not raw_values:
        raise service.ServiceError(
            PRECONDITION_REQUIRED, "缺少 If-Match 请求头", status_code=428
        )
    if len(raw_values) > 1:
        raise service.ServiceError(
            INVALID_REQUEST, "If-Match 只能包含一个版本", status_code=400
        )
    # 单个字段仍须是精确的 "正整数版本"；弱 ETag、裸版本、逗号列表和 wildcard
    # 都不能降级为业务对象版本（API-CONTRACT §1 分页、写入与版本）。
    raw = raw_values[0]
    match = re.fullmatch(r'"([1-9][0-9]*)"', raw)
    if match is None:
        raise service.ServiceError(
            INVALID_REQUEST, "If-Match 必须是带引号的正整数版本", status_code=400
        )
    # Python 会拒绝超出整数转换位数的十进制串；该输入仍是非法版本，不能泄漏 500。
    try:
        return int(match.group(1))
    except ValueError as exc:
        raise service.ServiceError(
            INVALID_REQUEST, "If-Match 必须是带引号的正整数版本", status_code=400
        ) from exc


def _require_idempotency_key(request: Request) -> str:
    # 业务创建必须携带幂等键（§1：16-128 ASCII）。此守卫只校验格式；
    # 同键同内容收敛和并发竞争由各业务服务在持久幂等记录中完成。
    key = request.headers.get(IDEMPOTENCY_KEY_HEADER)
    if key is None:
        raise service.ServiceError(
            INVALID_REQUEST, "缺少 Idempotency-Key 请求头", status_code=400
        )
    if not (16 <= len(key) <= 128) or not key.isascii():
        raise service.ServiceError(
            INVALID_REQUEST,
            "Idempotency-Key 须为 16-128 位 ASCII 字符",
            status_code=400,
        )
    return key


def _effective_permissions(actor_view: dict[str, object]) -> set[str]:
    # 会话读侧已算好的有效权限集：restricted 会话在此前已被
    # RESTRICTED_ALLOWED_PERMISSIONS 交集裁剪，授权天花板与权限门同用这一份
    return set(cast(list[str], actor_view.get("permissions", [])))


def _require_permission(actor_view: dict[str, object], permission_code: str) -> None:
    # 端点权限门：按端点对应权限码判定，restricted 会话裁剪后缺码同样 403，
    # 堵住挂起租户旁路；判定先于 Origin/CSRF/If-Match 与查找，无权者拿不到门后任何语义
    if permission_code not in _effective_permissions(actor_view):
        raise service.ServiceError(FORBIDDEN, "权限不足", status_code=403)


def _envelope(data: object) -> dict[str, object]:
    return SingleEnvelope(data=data, trace_id=_trace()).model_dump()


def _set_cookie(response: Response, request: Request, token: str) -> None:
    production = request.app.state.settings.app_env == "production"
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        secure=production,
        samesite="lax",
        path="/",
        max_age=86400,
    )


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax")


def same_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    if not origin:
        return False
    try:
        parsed = urlsplit(origin)
        host = request.headers.get("host", "")
        # 本地 Vite 反向代理保留浏览器的 Host 时，后端仍按浏览器 Origin 校验。
        # 生产环境不读取代理头，避免把部署代理配置变成信任边界。
        client_host = request.client.host if request.client else ""
        try:
            is_loopback_client = ipaddress.ip_address(client_host).is_loopback
        except ValueError:
            is_loopback_client = client_host == "localhost"
        if request.app.state.settings.app_env != "production" and is_loopback_client:
            host = request.headers.get("x-wa-origin-host", host)
        return (
            parsed.scheme == request.url.scheme
            and parsed.netloc.lower() == host.lower()
            and parsed.path in {"", "/"}
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        return False


def check_csrf(request: Request, session_id: str) -> None:
    if not same_origin(request):
        raise service.ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    provided = request.headers.get("X-CSRF-Token")
    # 非 ASCII 头值在 compare_digest(str, str) 抛 TypeError 会变 500；先挡在比较前，保持 403 语义
    if provided is None or not provided.isascii():
        raise service.ServiceError(FORBIDDEN, "CSRF 校验失败", status_code=403)
    expected = sec.csrf_token(session_id, request.app.state.settings.signing_secret)
    if not hmac.compare_digest(provided, expected):
        raise service.ServiceError(FORBIDDEN, "CSRF 校验失败", status_code=403)


def _actor(request: Request) -> tuple[dict[str, object], str]:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise service.ServiceError(AUTH_REQUIRED, "未认证", status_code=401)
    view = service.session_view(token)
    if view is None:
        raise service.ServiceError(AUTH_REQUIRED, "会话无效或已过期", status_code=401)
    session_id = str(view.pop("_session_id"))
    return view, session_id


def _deliver_session(
    response: Response, request: Request, result: dict[str, object]
) -> dict[str, object]:
    _set_cookie(response, request, str(result["token"]))
    view = dict(cast(dict[str, object], result["view"]))
    view.pop("_session_id", None)
    return _envelope(view)


@router.post(
    "/login",
    responses={
        200: {"model": SingleEnvelope[sch.SessionView]},
        202: {"model": SingleEnvelope[sch.ChallengeView]},
        **cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    },
)
def login(body: sch.LoginRequest, request: Request, response: Response):
    if not same_origin(request):
        raise service.ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    if body.captcha is not None:
        raise service.ServiceError(INVALID_REQUEST, "图形验证码暂未启用", status_code=400)
    outcome = service.login_tenant(body.username, body.password, body.tenant_code)
    if outcome.kind == "session":
        response.headers["Cache-Control"] = "no-store"
        return _deliver_session(response, request, outcome.session or {})
    if outcome.expires_at is None:
        raise RuntimeError("challenge login result is missing expires_at")
    challenge = outcome.challenge_id or ""
    data = {
        "challenge_kind": outcome.kind,
        "challenge_id": challenge if outcome.kind == "mfa" else None,
        "enrollment_challenge_id": challenge if outcome.kind == "enrollment" else None,
        "expires_at": iso(outcome.expires_at),
    }
    response.status_code = 202
    response.headers["Cache-Control"] = "no-store"
    return _envelope(data)


@router.post(
    "/mfa/verify",
    responses={
        200: {"model": SingleEnvelope[sch.SessionView]},
        **cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    },
)
def mfa_verify(body: sch.MfaVerifyRequest, request: Request, response: Response):
    if not same_origin(request):
        raise service.ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    response.headers["Cache-Control"] = "no-store"
    return _deliver_session(
        response,
        request,
        service.mfa_verify(str(body.challenge_id), body.code, settings=request.app.state.settings),
    )


@router.get(
    "/me",
    response_model=SingleEnvelope[sch.SessionView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def me(request: Request, response: Response):
    view, _ = _actor(request)
    response.headers["Cache-Control"] = "no-store"
    return _envelope(view)


@router.get(
    "/csrf",
    response_model=SingleEnvelope[sch.CsrfView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def csrf(request: Request, response: Response):
    _, session_id = _actor(request)
    response.headers["Cache-Control"] = "no-store"
    return _envelope(
        {"token": sec.csrf_token(session_id, request.app.state.settings.signing_secret)}
    )


@router.post(
    "/logout",
    status_code=204,
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def logout(request: Request, response: Response):
    _, session_id = _actor(request)
    check_csrf(request, session_id)
    service.logout(request.cookies.get(SESSION_COOKIE) or "")
    _clear_cookie(response)


@router.post(
    "/switch-tenant",
    responses={
        200: {"model": SingleEnvelope[sch.SessionView]},
        **cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    },
    dependencies=[Depends(M_SESSION)],
)
def switch_tenant(body: sch.SwitchTenantRequest, request: Request, response: Response):
    # 换上下文不是并行（裁决 3）：M 会话 + Origin/CSRF 双守卫后，服务层同事务
    # 撤旧发新；Set-Cookie 覆写同名旧 Cookie，新会话 CSRF 随 /auth/csrf 重取
    #（csrf 派生自 session_id，换上下文即换绑定）
    _, session_id = _actor(request)
    check_csrf(request, session_id)
    response.headers["Cache-Control"] = "no-store"
    return _deliver_session(
        response, request, session_svc.switch_tenant(session_id, body.tenant_code)
    )


@router.post(
    "/mfa/step-up",
    status_code=204,
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def mfa_step_up(body: sch.MfaStepUpRequest, request: Request, response: Response):
    # MFA step-up（DEC11 ②）：M + Origin/CSRF 双守卫后校验当前会话用户的 TOTP，
    # 只把这一行会话的 mfa_verified 置 1（不换发会话、不回 Cookie）——它是
    # switch-tenant 管理员闸的处置指引，验码通过即可再切
    _, session_id = _actor(request)
    check_csrf(request, session_id)
    session_svc.step_up_mfa(
        session_id, body.code, settings=request.app.state.settings
    )
    response.headers["Cache-Control"] = "no-store"


@router.get(
    "/sessions",
    response_model=ListEnvelope[sch.SessionListItemView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def list_sessions(request: Request, response: Response):
    # 会话清单（裁决 4）：恒列当前用户在本租户的全量会话（含终态），不收 query 选人、
    # 不回 token；只读不校验 CSRF，no-store 防共享缓存
    _, session_id = _actor(request)
    response.headers["Cache-Control"] = "no-store"
    return ListEnvelope(
        data=session_admin.list_sessions(session_id),
        page=PageMeta(limit=100, next_cursor=None),
        trace_id=_trace(),
    ).model_dump()


@router.delete(
    "/sessions/{session_id}",
    status_code=204,
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def delete_session(session_id: UUID, request: Request, response: Response):
    # 撤销会话（裁决 4）：M + Origin/CSRF 双守卫先于任何目标查询（拒绝零写入）；
    # 本人恒可、他人过 members.update 的行级判定在服务层单事务完成——归属需要查询，
    # 权限门经回调复用本层 _require_permission（种子码、restricted 裁剪同源）
    actor_view, own_session_id = _actor(request)
    check_csrf(request, own_session_id)

    def _require_member_update(code: str) -> None:
        _require_permission(actor_view, code)

    session_admin.revoke_session(
        own_session_id, str(session_id), require_permission=_require_member_update
    )


@router.post(
    "/mfa/enrollments",
    status_code=201,
    response_model=SingleEnvelope[sch.EnrollmentView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    openapi_extra={"security": []},
)
def start_enrollment(body: sch.EnrollmentStartRequest, request: Request, response: Response):
    if not same_origin(request):
        raise service.ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    if body.challenge_id:
        raise service.ServiceError(
            sec.STATE_CONFLICT,
            "已绑定 MFA 的变更需要独立的再验证流程",
            status_code=409,
        )
    result = service.start_mfa_enrollment(
        str(body.enrollment_challenge_id), settings=request.app.state.settings
    )
    response.headers["Cache-Control"] = "no-store"
    return _envelope(result)


@router.post(
    "/mfa/enrollments/{enrollment_id}/confirm",
    status_code=204,
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    openapi_extra={"security": []},
)
def confirm_enrollment(
    enrollment_id: UUID,
    body: sch.EnrollmentConfirmRequest,
    request: Request,
    response: Response,
):
    if not same_origin(request):
        raise service.ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    service.confirm_mfa_enrollment(
        str(enrollment_id), body.code, settings=request.app.state.settings
    )
    response.headers["Cache-Control"] = "no-store"


@router.post(
    "/password-resets",
    status_code=202,
    response_model=SingleEnvelope[sch.PasswordResetAccepted],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    openapi_extra={"security": []},
)
def request_password_reset(
    body: sch.PasswordResetRequest, request: Request, response: Response
):
    # O 端点无会话可绑 CSRF，与既有 O 写端点同源：拒绝跨站 Origin 提交；
    # 防枚举固定体——服务层命中与否同形，恒 202 {"received": true}，
    # 响应不携带用户存在性与通知结果（契约"不返回实际用户/通知结果"）
    if not same_origin(request):
        raise service.ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    reset_svc.request_reset(body.tenant_code, body.email)
    response.headers["Cache-Control"] = "no-store"
    return _envelope({"received": True})


@router.post(
    "/password-resets/confirm",
    status_code=204,
    responses={
        **cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
        410: {"model": ErrorBody},
    },
    openapi_extra={"security": []},
)
def confirm_password_reset(
    body: sch.PasswordResetConfirmRequest, request: Request, response: Response
):
    # O 端点同源守卫先于消费：跨站请求拿不到令牌分型语义；
    # L3 分型错误（重放 409 / 过期 410 / 未知 404）由服务层抛统一信封，
    # 成功路径同事务完成改密与全会话吊销后回 204 无响应体
    if not same_origin(request):
        raise service.ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    reset_svc.confirm_reset(body.token, body.new_password)
    response.headers["Cache-Control"] = "no-store"


@org_router.get(
    "/organizations",
    response_model=ListEnvelope[sch.OrganizationView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_organizations(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    # 组织列表：organizations.read 权限门 + 本租户范围 + 游标分页（§1 禁止默认无限范围），
    # 只读不校验 CSRF；restricted 会话交集裁剪后缺码同门 403
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "organizations.read")
    rows, next_cursor = orgs.list_organizations(
        _tenant_id(session_id), limit=limit, cursor=cursor
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=_trace(),
    ).model_dump()


@org_router.post(
    "/organizations",
    status_code=201,
    response_model=SingleEnvelope[sch.OrganizationView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def post_organizations(
    body: sch.CreateOrganizationRequest, request: Request, response: Response
):
    # 写请求：organizations.create 权限门 + M 会话 + Origin/CSRF 与 /auth 写端点同源守卫（API02）
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "organizations.create")
    check_csrf(request, session_id)
    data = orgs.create_organization(
        _tenant_id(session_id),
        name=body.name,
        kind=body.kind,
        parent_id=str(body.parent_id) if body.parent_id is not None else None,
    )
    # 201+Location 指向新资源；ETag 给后续 If-Match CAS 的初始版本
    response.headers["Location"] = f"/api/v1/organizations/{data['id']}"
    response.headers["ETag"] = f'"{data["version"]}"'
    return _envelope(data)


@org_router.patch(
    "/organizations/{organization_id}",
    response_model=SingleEnvelope[sch.OrganizationView],
    responses={
        **cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
        428: {"model": ErrorBody},
    },
    dependencies=[Depends(M_SESSION)],
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Current OrganizationView.version as \"<version>\"",
                "schema": {"type": "string"},
            }
        ]
    },
)
def patch_organization(
    organization_id: UUID,
    body: sch.PatchOrganizationRequest,
    request: Request,
    response: Response,
):
    # organizations.update 权限门先于 CSRF/If-Match：无权者拿不到门后任何语义
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "organizations.update")
    check_csrf(request, session_id)
    expected_version = _if_match_version(request)
    # PATCH 白名单：只把显式出现的字段交给服务层，缺省字段不改写
    changes: dict[str, Any] = {}
    if "name" in body.model_fields_set:
        changes["name"] = body.name
    if "kind" in body.model_fields_set:
        changes["kind"] = body.kind
    if "parent_id" in body.model_fields_set:
        changes["parent_id"] = (
            str(body.parent_id) if body.parent_id is not None else None
        )
    data = orgs.update_organization(
        _tenant_id(session_id),
        str(organization_id),
        expected_version=expected_version,
        changes=changes,
    )
    response.headers["ETag"] = f'"{data["version"]}"'
    return _envelope(data)


@org_router.post(
    "/organizations/{organization_id}/disable",
    response_model=SingleEnvelope[sch.OrganizationView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def disable_organization(organization_id: UUID, request: Request, response: Response):
    # 引用中的资源不删除、走停用；被子组织/成员挂靠由服务层 409 RESOURCE_IN_USE 拒绝。
    # 停用同属组织写面：organizations.update 权限门（读门盖不住写语义）
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "organizations.update")
    check_csrf(request, session_id)
    data = orgs.disable_organization(_tenant_id(session_id), str(organization_id))
    response.headers["ETag"] = f'"{data["version"]}"'
    return _envelope(data)


@org_router.get(
    "/online-members",
    response_model=SingleEnvelope[list[sch.OnlineMemberView]],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_online_members(
    request: Request,
    response: Response,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
):
    # 在线成员与成员列表同用 members.read 权限门；租户只从当前 M 会话取得，
    # 只读不校验 CSRF，响应不回 token/user_id/联系方式/ip。
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "members.read")
    rows = online_members.list_online_members(_tenant_id(session_id), limit=limit)
    response.headers["Cache-Control"] = "private, no-store"
    return _envelope(rows)


@org_router.get(
    "/members",
    response_model=ListEnvelope[sch.MemberView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_members(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    # 成员列表：members.read 权限门 + 本租户范围 + 游标分页（§1 禁止默认无限范围），
    # 只读不校验 CSRF；restricted 会话交集裁剪后缺码同门 403
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "members.read")
    rows, next_cursor = member_svc.list_members(
        _tenant_id(session_id), limit=limit, cursor=cursor
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=_trace(),
    ).model_dump()


@org_router.patch(
    "/members/{member_id}",
    response_model=SingleEnvelope[sch.MemberView],
    responses={
        **cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
        428: {"model": ErrorBody},
    },
    dependencies=[Depends(M_SESSION)],
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Current MemberView.version as \"<version>\"",
                "schema": {"type": "string"},
            }
        ]
    },
)
def patch_member(
    member_id: UUID,
    body: sch.PatchMemberRequest,
    request: Request,
    response: Response,
):
    # 成员修改：members.update 权限门 + M 会话 + Origin/CSRF 与 /auth 写端点同源守卫；
    # If-Match 缺 428、不符 409；role_ids 变更在服务层再过授权天花板
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "members.update")
    check_csrf(request, session_id)
    expected_version = _if_match_version(request)
    # PATCH 白名单：只把显式出现的字段交给服务层，缺省字段不改写
    changes: dict[str, Any] = {}
    if "display_name" in body.model_fields_set:
        changes["display_name"] = body.display_name
    if "organization_id" in body.model_fields_set:
        changes["organization_id"] = (
            str(body.organization_id) if body.organization_id is not None else None
        )
    if "status" in body.model_fields_set:
        changes["status"] = body.status
    if "role_ids" in body.model_fields_set:
        changes["role_ids"] = [str(role_id) for role_id in body.role_ids or []]
    data = member_svc.patch_member(
        _tenant_id(session_id),
        str(member_id),
        expected_version=expected_version,
        changes=changes,
        # 授权天花板用会话读侧算好的有效权限集：role_ids 变更只能指向
        # 权限码并集 ⊆ 本集合的目标角色（否则低权管理员可自我提权）
        actor_permissions=_effective_permissions(actor_view),
        actor_id=str(cast(dict[str, object], actor_view["member"])["id"]),
    )
    response.headers["ETag"] = f'"{data["version"]}"'
    return _envelope(data)


@org_router.post(
    "/members/invitations",
    status_code=202,
    response_model=sch.InvitationIssueEnvelope,
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
    openapi_extra={
        "parameters": [
            {
                "name": "Idempotency-Key",
                "in": "header",
                "required": True,
                "description": "16-128 ASCII characters",
                "schema": {
                    "type": "string",
                    "minLength": 16,
                    "maxLength": 128,
                    "pattern": IDEMPOTENCY_KEY_PATTERN,
                },
            }
        ]
    },
)
def post_member_invitation(
    body: sch.CreateMemberInvitationRequest, request: Request, response: Response
):
    # 发放：与详情同收 members.invite 权限门，再 Origin/CSRF，幂等键只验存在与格式
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "members.invite")
    check_csrf(request, session_id)
    _require_idempotency_key(request)
    member_view = cast(dict[str, object], actor_view["member"])
    result = invitation_svc.create_invitation(
        _tenant_id(session_id),
        actor_id=str(member_view["id"]),
        email=body.email,
        login_name=body.login_name,
        organization_id=(
            str(body.organization_id) if body.organization_id is not None else None
        ),
        role_ids=[str(role_id) for role_id in body.role_ids],
    )
    # 明文令牌只在本响应出现一次：No-store 禁缓存；Job 本体给出两个可读取 URL
    response.headers["Cache-Control"] = "no-store"
    response.headers["ETag"] = f'"{result["job"]["version"]}"'
    return {
        "data": result["job"],
        "invitation_token": result["invitation_token"],
        "trace_id": _trace(),
    }


@org_router.get(
    "/members/invitations/{invitation_id}",
    response_model=SingleEnvelope[sch.InvitationView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_member_invitation(invitation_id: UUID, request: Request):
    # 被邀请人联系方式只对持有 members.invite 的成员可见（契约补口条款）；
    # 权限判定先于查找：无权者连 404/200 的存在性差异都拿不到
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "members.invite")
    data = invitation_svc.get_invitation(_tenant_id(session_id), str(invitation_id))
    return _envelope(data)


@org_router.post(
    "/invitations/accept",
    status_code=201,
    response_model=SingleEnvelope[sch.MemberView],
    responses={
        **cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
        410: {"model": ErrorBody},
    },
    openapi_extra={"security": []},
)
def accept_invitation(body: sch.AcceptInvitationRequest, request: Request, response: Response):
    # O 端点无会话可绑 CSRF，但与既有 O 写端点同源：拒绝跨站 Origin 提交
    if not same_origin(request):
        raise service.ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    data = invitation_svc.accept_invitation(
        body.invitation_token,
        login_name=body.login_name,
        password=body.new_password,
        current_password=body.current_password,
    )
    response.headers["ETag"] = f'"{data["version"]}"'
    return _envelope(data)


@org_router.get(
    "/jobs",
    response_model=ListEnvelope[sch.JobView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_jobs(
    request: Request,
    response: Response,
    status: Annotated[
        Literal[
            "pending",
            "running",
            "retrying",
            "succeeded",
            "failed",
            "cancelled",
        ]
        | None,
        Query(),
    ] = None,
    kind: Annotated[str | None, Query(max_length=80)] = None,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: Annotated[datetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
):
    # 列表要求独立 jobs.read；详情仍保持会话租户读取，供既有 status_url 轮询。
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "jobs.read")
    rows, next_cursor = job_svc.list_jobs(
        _tenant_id(session_id),
        status=status,
        kind=kind.strip() if kind and kind.strip() else None,
        from_at=from_,
        to_at=to,
        limit=limit,
        cursor=cursor,
    )
    response.headers["Cache-Control"] = "private, no-store"
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=_trace(),
    )


@org_router.post(
    "/jobs/{job_id}/cancel",
    response_model=SingleEnvelope[sch.JobView],
    responses=cast(dict[int | str, dict[str, Any]], CANCEL_JOB_RESPONSES),
    dependencies=[Depends(M_SESSION)],
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": 'Current Job version as "<version>"',
                "schema": {"type": "string"},
            }
        ]
    },
)
def cancel_job(job_id: UUID, request: Request, response: Response):
    # pending/retrying 立即 cancelled；running 只持久化停止请求，由 worker 在检查点完成。
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "jobs.cancel")
    check_csrf(request, session_id)
    data, accepted = job_cancel_svc.cancel_job(
        _tenant_id(session_id),
        str(job_id),
        actor_id=str(cast(dict[str, Any], actor_view["member"])["id"]),
        expected_version=_if_match_version(request),
    )
    if accepted:
        response.status_code = 202
    response.headers["ETag"] = f'"{data["version"]}"'
    response.headers["Cache-Control"] = "private, no-store"
    return _envelope(data)


@org_router.post(
    "/jobs/{job_id}/retry",
    status_code=202,
    response_model=SingleEnvelope[sch.JobView],
    responses=cast(dict[int | str, dict[str, Any]], RETRY_JOB_RESPONSES),
    dependencies=[Depends(M_SESSION)],
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": 'Current Job version as "<version>"',
                "schema": {"type": "string"},
            },
            {
                "name": "Idempotency-Key",
                "in": "header",
                "required": True,
                "description": "16-128 ASCII characters",
                "schema": {
                    "type": "string",
                    "minLength": 16,
                    "maxLength": 128,
                    "pattern": IDEMPOTENCY_KEY_PATTERN,
                },
            },
        ]
    },
)
def retry_failed_job(job_id: UUID, request: Request, response: Response):
    # 重试命令创建新的子 Job；源 failed Job 保持不可变，持久幂等键防止重复派生。
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "jobs.retry")
    check_csrf(request, session_id)
    data, created = job_retry_svc.create_retry_job(
        _tenant_id(session_id),
        str(job_id),
        str(cast(dict[str, Any], actor_view["member"])["id"]),
        expected_version=_if_match_version(request),
        idempotency_key=_require_idempotency_key(request),
    )
    if not created:
        response.status_code = 200
    response.headers["ETag"] = f'"{data["version"]}"'
    response.headers["Cache-Control"] = "private, no-store"
    return _envelope(data)


@org_router.get(
    "/jobs/{job_id}",
    response_model=SingleEnvelope[sch.JobView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_job(job_id: UUID, request: Request, response: Response):
    # 作业读取按会话租户收口：他租户/不存在统一 404，供 202 的 status_url 真实可读
    _, session_id = _actor(request)
    data = job_svc.get_job(_tenant_id(session_id), str(job_id))
    response.headers["ETag"] = f'"{data["version"]}"'
    return _envelope(data)


@org_router.get(
    "/roles",
    response_model=ListEnvelope[sch.RoleView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_roles(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    # 角色列表：roles.read 权限门 + 本租户范围 + 游标分页（§1 禁止默认无限范围），只读不校验 CSRF
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "roles.read")
    rows, next_cursor = role_svc.list_roles(
        _tenant_id(session_id), limit=limit, cursor=cursor
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=_trace(),
    ).model_dump()


@org_router.post(
    "/roles",
    status_code=201,
    response_model=SingleEnvelope[sch.RoleView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def post_role(body: sch.CreateRoleRequest, request: Request, response: Response):
    # 创建角色：roles.create 权限门 + 授权天花板——角色只能装下操作者自己持有的权限码
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "roles.create")
    check_csrf(request, session_id)
    data = role_svc.create_role(
        _tenant_id(session_id),
        name=body.name,
        permission_codes=list(body.permission_codes),
        enabled=body.enabled,
        actor_permissions=_effective_permissions(actor_view),
        actor_id=str(cast(dict[str, object], actor_view["member"])["id"]),
    )
    # 201+Location 指向新资源；ETag 给后续 If-Match CAS 的初始版本
    response.headers["Location"] = f"/api/v1/roles/{data['id']}"
    response.headers["ETag"] = f'"{data["version"]}"'
    return _envelope(data)


@org_router.get(
    "/roles/{role_id}",
    response_model=SingleEnvelope[sch.RoleView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_role(role_id: UUID, request: Request, response: Response):
    # 详情读取同样过 roles.read 门；权限判定先于查找，越租户/不存在统一 404
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "roles.read")
    data = role_svc.get_role(_tenant_id(session_id), str(role_id))
    # 可变对象：详情回 ETag 供后续 If-Match CAS（§2 版本规则）
    response.headers["ETag"] = f'"{data["version"]}"'
    return _envelope(data)


@org_router.patch(
    "/roles/{role_id}",
    response_model=SingleEnvelope[sch.RoleView],
    responses={
        **cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
        428: {"model": ErrorBody},
    },
    dependencies=[Depends(M_SESSION)],
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Current RoleView.version as \"<version>\"",
                "schema": {"type": "string"},
            }
        ]
    },
)
def patch_role(
    role_id: UUID,
    body: sch.PatchRoleRequest,
    request: Request,
    response: Response,
):
    # 角色修改：roles.update 门 + M 会话 + Origin/CSRF + If-Match（缺 428、不符 409）；
    # permission_codes 整包提交在服务层过授权天花板，改权即掉线由服务层同事务递增 authz_version
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "roles.update")
    check_csrf(request, session_id)
    expected_version = _if_match_version(request)
    # PATCH 白名单：只把显式出现的字段交给服务层，缺省字段不改写
    changes: dict[str, Any] = {}
    if "name" in body.model_fields_set:
        changes["name"] = body.name
    if "permission_codes" in body.model_fields_set:
        changes["permission_codes"] = [
            str(code) for code in (body.permission_codes or [])
        ]
    if "enabled" in body.model_fields_set:
        changes["enabled"] = body.enabled
    data = role_svc.update_role(
        _tenant_id(session_id),
        str(role_id),
        expected_version=expected_version,
        changes=changes,
        actor_permissions=_effective_permissions(actor_view),
        actor_id=str(cast(dict[str, object], actor_view["member"])["id"]),
    )
    response.headers["ETag"] = f'"{data["version"]}"'
    return _envelope(data)


@org_router.get(
    "/permissions",
    response_model=ListEnvelope[sch.PermissionView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_permissions(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    # 权限字典只回当前会话有效权限集命中的条目：restricted 裁剪随会话读侧
    # 同口径透传（与 /auth/me 一致，不在本层复制裁剪逻辑）
    actor_view, _ = _actor(request)
    rows, next_cursor = role_svc.list_permission_dictionary(
        effective_permissions=_effective_permissions(actor_view),
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=_trace(),
    ).model_dump()


@org_router.get(
    "/menus",
    response_model=ListEnvelope[sch.MenuView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_menus(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    # 菜单字典与会话视图共用同一过滤口径：只回当前有效权限可见的菜单，
    # restricted 裁剪同样随会话读侧透传——菜单不替代授权，仅是导航投影
    actor_view, _ = _actor(request)
    rows, next_cursor = role_svc.list_menu_dictionary(
        effective_permissions=_effective_permissions(actor_view),
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=_trace(),
    ).model_dump()


@org_router.post(
    "/resource-grants",
    status_code=201,
    response_model=SingleEnvelope[sch.ResourceGrantView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def post_resource_grant(
    body: sch.CreateResourceGrantRequest, request: Request, response: Response
):
    # 资源授权：resource_grants.create 权限门；subject/resource 双侧同租户校验
    # 在服务层按 O9 补偿——越租户/不存在统一 404 防枚举，校验过了才 INSERT
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "resource_grants.create")
    check_csrf(request, session_id)
    data = role_svc.create_resource_grant(
        _tenant_id(session_id),
        subject_type=body.subject_type,
        subject_id=str(body.subject_id),
        resource_type=body.resource_type,
        resource_id=str(body.resource_id),
        actions=list(body.actions),
        expires_at=body.expires_at,
    )
    response.headers["Location"] = f"/api/v1/resource-grants/{data['id']}"
    response.headers["ETag"] = f'"{data["version"]}"'
    return _envelope(data)


@org_router.delete(
    "/resource-grants/{grant_id}",
    status_code=204,
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def delete_resource_grant(grant_id: UUID, request: Request):
    # 撤销授权：resource_grants.delete 权限门；单行 DELETE 按租户收口，
    # 越租户/已撤销（rowcount=0）统一 404，成功无响应体 204
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "resource_grants.delete")
    check_csrf(request, session_id)
    role_svc.delete_resource_grant(_tenant_id(session_id), str(grant_id))


@org_router.get(
    "/support-access-requests",
    response_model=ListEnvelope[sch.SupportAccessRequestView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_support_access_requests(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    # 支持待办（M）：support.requests.read 种子码门 + 会话租户收口 + 只回 pending——
    # 待办是"等我处理"的工作队列，已决结果经 P 本人列表回看，不混进待办视图
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "support.requests.read")
    rows, next_cursor = support_access.list_requests(
        _tenant_id(session_id),
        support_user_id=None,
        decision="pending",
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=_trace(),
    ).model_dump()


@org_router.post(
    "/support-access-requests/{id}/approve",
    status_code=201,
    response_model=SingleEnvelope[sch.SupportAccessGrantView],
    responses={
        **cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
        428: {"model": ErrorBody},
    },
    dependencies=[Depends(M_SESSION)],
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Current request version as \"<version>\"",
                "schema": {"type": "string"},
            }
        ]
    },
)
def approve_support_access_request(
    id: UUID,
    body: sch.ApproveSupportAccessRequest,
    request: Request,
    response: Response,
):
    # 批准：support.approve 种子码门 → Origin/CSRF → If-Match（缺 428、不符 409）→
    # 服务层 L6 行锁短事务（自批 403、越子集 422 details 逐码、已决 409）三步同事务提交
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "support.approve")
    check_csrf(request, session_id)
    expected_version = _if_match_version(request)
    member_view = cast(dict[str, object], actor_view["member"])
    data = support_access.approve_request(
        _tenant_id(session_id),
        str(id),
        actor_id=str(member_view["id"]),
        expected_version=expected_version,
        allowed_actions=list(body.allowed_actions),
        resource_scope=dict(body.resource_scope),
        expires_at=body.expires_at,
    )
    # 201+Location 指向新 grant（读取面无单资源 GET，撤销经 DELETE 同路径）
    response.headers["Location"] = f"/api/v1/support-access-grants/{data['id']}"
    return _envelope(data)


@org_router.delete(
    "/support-access-grants/{id}",
    status_code=204,
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def revoke_support_access_grant(id: UUID, request: Request):
    # 撤销：support.approve 门 + Origin/CSRF；软删置位 revoked_at 即失效，
    # 重复撤销幂等 204（契约 DELETE 无 409 响应位），越租户/不存在统一 404
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "support.approve")
    check_csrf(request, session_id)
    support_access.revoke_grant(_tenant_id(session_id), str(id))
