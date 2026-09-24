"""S 面支持会话路由（API03）：独立 wa_support_session Cookie 与非业务写例外。

S 是只读身份：本文件承载契约明示的两类非业务写例外——取得 CSRF token（GET
/support-auth/csrf，token 绑定当前 S 会话）与退出自身支持会话（DELETE
/support-sessions/{id}，只撤自身）。白名单读路由（support_registry 注册表）随后续
任务挂载，未注册动作默认拒绝。M Cookie（wa_session）/P Cookie（wa_platform_session）
不被 _support_actor 识别 → 401，三 audience 互斥（SM01 三种独立会话表）。
Origin/CSRF 守卫从 api.py 单源 import（check_csrf 内含 same_origin），不复制实现。
"""

from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import APIKeyCookie

from app.contracts.schemas import SingleEnvelope
from app.core.errors import AUTH_REQUIRED, FORBIDDEN
from app.modules.identity import schemas as sch
from app.modules.identity import security as sec
from app.modules.identity.api import AUTH_ERROR_RESPONSES, _envelope, check_csrf
from app.modules.identity.services import support_sessions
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
