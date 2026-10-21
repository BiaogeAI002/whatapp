"""S 面支持会话路由（API03）：独立 wa_support_session Cookie、非业务写例外与注册表读。

S 是只读身份：GET /support-auth/me 恢复当前 Cookie 的白名单会话视图；
本文件承载契约明示的两类非业务写例外——取得 CSRF token（GET
/support-auth/csrf，token 绑定当前 S 会话）与退出自身支持会话（DELETE
/support-sessions/{id}，只撤自身）——以及注册表白名单读路由（GET /support/members、
/support/organizations）：分发经 services/support_registry 闭合映射，默认拒绝
（未登记动作 403；未挂载路径 404 由路由层保证）。M Cookie（wa_session）/
P Cookie（wa_platform_session）不被 _support_actor 识别 → 401，三 audience 互斥
（SM01 三种独立会话表）。Origin/CSRF 守卫从 api.py 单源 import（check_csrf 内含
same_origin），不复制实现。
"""

from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.security import APIKeyCookie

from app.contracts.schemas import ListEnvelope, PageMeta, SingleEnvelope
from app.core.errors import AUTH_REQUIRED, FORBIDDEN
from app.modules.identity import schemas as sch
from app.modules.identity import security as sec
from app.modules.identity.api import (
    AUTH_ERROR_RESPONSES,
    _envelope,
    _trace,
    check_csrf,
)
from app.modules.identity.services import support_registry, support_sessions
from app.modules.identity.services.common import ServiceError

# S 会话独立 Cookie 名/audience（OPENAPI-31 securitySchemes.S 同名）：不与 M/P 混用
SUPPORT_SESSION_COOKIE = "wa_support_session"
S_SESSION = APIKeyCookie(name=SUPPORT_SESSION_COOKIE, scheme_name="S", auto_error=False)

router = APIRouter(tags=["identity-support"])


def set_support_cookie(response: Response, request: Request, token: str) -> None:
    """下发 S Cookie：HttpOnly+SameSite=Lax，max_age 与 S 会话 TTL 同源（2 小时候选值），
    浏览器侧与服务端同节奏失效；production 才带 Secure（与 M/P Cookie 同口径）。"""
    production = request.app.state.settings.app_env == "production"
    response.set_cookie(
        SUPPORT_SESSION_COOKIE,
        token,
        httponly=True,
        secure=production,
        samesite="lax",
        path="/",
        max_age=int(support_sessions.S_SESSION_TTL.total_seconds()),
    )


def clear_support_cookie(response: Response) -> None:
    response.delete_cookie(
        SUPPORT_SESSION_COOKIE, path="/", httponly=True, samesite="lax"
    )


def _support_actor(request: Request) -> tuple[dict[str, object], str]:
    # 只读独立 S Cookie：M/P Cookie 名不同、互不识别——任一单独出现都换不来 S 会话（401）
    token = request.cookies.get(SUPPORT_SESSION_COOKIE)
    if not token:
        raise ServiceError(AUTH_REQUIRED, "未认证", status_code=401)
    # 视图读取即逐请求重验三重绑定（grant/P 会话/resource_scope），任一失效惰性置 expired
    view = support_sessions.support_session_view(token)
    if view is None:
        raise ServiceError(AUTH_REQUIRED, "会话无效或已过期", status_code=401)
    return view, str(view["support_session_id"])


def _registry_read(
    request: Request, action: str, *, limit: int, cursor: str | None
) -> dict[str, object]:
    """注册表分发的 S 只读列表：四道判定顺序固定——S 认证 401 → 注册表 403 →
    会话 allowed_actions 403 → resource_scope 行级过滤后调用注册视图。

    注册表给的是平台开放面（support_registry 唯一入口），allowed_actions 给的是
    本 grant 的批准面，两层都过才放行；resource_scope 随本会话 grant 现读，JSON null
    收成空对象走同一 fail-closed 路径——过滤与脱敏开关都来自注册表条目与会话视图，
    路由本身不携带业务数据。"""
    view, _ = _support_actor(request)
    # 认证先行：M/P Cookie 换不出 S 会话，任一单独出现都到不了授权判定（401）
    route = support_registry.SUPPORT_ROUTE_REGISTRY.get(action)
    if route is None:
        # 能力被从注册表撤下时，路由即便仍挂载也默认拒绝——放行依据是注册表而非路由存在
        raise ServiceError(FORBIDDEN, "只读能力未开放", status_code=403)
    if action not in cast(list[str], view.get("allowed_actions", [])):
        raise ServiceError(FORBIDDEN, "当前授权范围不含该操作", status_code=403)
    scope = view["resource_scope"] or {}
    rows, next_cursor = route.view(
        str(view["tenant_id"]),
        limit=limit,
        cursor=cursor,
        resource_scope=scope,
        **route.view_kwargs,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=_trace(),
    ).model_dump()


@router.get(
    "/support-auth/me",
    response_model=SingleEnvelope[sch.SupportSessionView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(S_SESSION)],
)
def support_me(request: Request, response: Response):
    # 刷新或新标签页只能用 S Cookie 恢复当前会话；每次重验 grant/P 绑定，
    # 同签发响应的六字段白名单过滤内部 tenant_id，不返回任何凭据或其他人的会话。
    view, _ = _support_actor(request)
    response.headers["Cache-Control"] = "no-store"
    return _envelope(sch.SupportSessionView.model_validate(view).model_dump())


@router.get(
    "/support-auth/csrf",
    response_model=SingleEnvelope[sch.CsrfView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(S_SESSION)],
)
def support_csrf(request: Request, response: Response):
    # S 的非业务只读例外（契约 §1）：token 由当前 S 会话标识 + 服务端密钥 HMAC 派生，
    # 与 M/P /csrf 同款无状态绑定；S 没有自己的登录面，凭据只来自 P 换发
    _, session_id = _support_actor(request)
    response.headers["Cache-Control"] = "no-store"
    return _envelope(
        {"token": sec.csrf_token(session_id, request.app.state.settings.signing_secret)}
    )


@router.delete(
    "/support-sessions/{id}",
    status_code=204,
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(S_SESSION)],
)
def delete_support_session(id: UUID, request: Request, response: Response):
    # 退出自身（契约"只撤自身"）：S 身份 → Origin/CSRF（写守卫与 M/P 同源）→ 比对
    # 路径 id 与会话自身——不匹配 403，且不查他行：无论他行存在与否都同码，防枚举
    view, session_id = _support_actor(request)
    check_csrf(request, session_id)
    if str(id) != session_id:
        raise ServiceError(FORBIDDEN, "只能退出自身支持会话", status_code=403)
    # 单行 CAS 置 revoked（行保留供审计）；撤销后视图立失效，浏览器侧同步清 Cookie
    support_sessions.revoke_support_session(
        tenant_id=str(view["tenant_id"]), support_session_id=session_id
    )
    clear_support_cookie(response)


@router.get(
    "/support/members",
    response_model=ListEnvelope[sch.SupportMemberView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(S_SESSION)],
)
def support_list_members(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    # S 注册表读（members.read）：只读不校验 CSRF；范围过滤/脱敏见 _registry_read
    return _registry_read(request, "members.read", limit=limit, cursor=cursor)


@router.get(
    "/support/organizations",
    response_model=ListEnvelope[sch.SupportOrganizationView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(S_SESSION)],
)
def support_list_organizations(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    # S 注册表读（organizations.read）：与成员面同一分发与拒绝口径
    return _registry_read(request, "organizations.read", limit=limit, cursor=cursor)
