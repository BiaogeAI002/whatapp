"""Platform P-face authentication endpoints (API01); independent cookie and audience."""

from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import APIKeyCookie

from app.contracts.schemas import SingleEnvelope
from app.core.errors import AUTH_REQUIRED, FORBIDDEN, INVALID_REQUEST
from app.core.request_id import get_request_id
from app.modules.identity import schemas as sch
from app.modules.identity import security as sec
from app.modules.identity import service
from app.modules.identity.api import AUTH_ERROR_RESPONSES, check_csrf, same_origin
from app.modules.identity.services import platform_auth
from app.modules.identity.services.common import ServiceError, iso

router = APIRouter(prefix="/platform-auth", tags=["identity-platform"])
PLATFORM_SESSION_COOKIE = "wa_platform_session"
P_SESSION = APIKeyCookie(name=PLATFORM_SESSION_COOKIE, scheme_name="P", auto_error=False)


def _envelope(data: object) -> dict[str, object]:
    return SingleEnvelope(data=data, trace_id=get_request_id()).model_dump()


def _actor(request: Request) -> tuple[dict[str, object], str]:
    # 只读独立 P Cookie：M Cookie（wa_session）不被识别，换不来 P 会话
    token = request.cookies.get(PLATFORM_SESSION_COOKIE)
    if not token:
        raise ServiceError(AUTH_REQUIRED, "未认证", status_code=401)
    view = platform_auth.platform_session_view(token)
    if view is None:
        raise ServiceError(AUTH_REQUIRED, "会话无效或已过期", status_code=401)
    session_id = str(view.pop("_session_id"))
    return view, session_id


def _set_cookie(response: Response, request: Request, token: str) -> None:
    production = request.app.state.settings.app_env == "production"
    response.set_cookie(
        PLATFORM_SESSION_COOKIE,
        token,
        httponly=True,
        secure=production,
        samesite="lax",
        path="/",
        max_age=86400,
    )


@router.post(
    "/login",
    # status_code=202 让 FastAPI 以 202 为默认响应：只写 responses[202] 会额外补一个
    # 运行时不可达的 200 "Successful Response" 进 lock/TS，契约必须只声明真实存在的 202
    status_code=202,
    responses={
        202: {"model": SingleEnvelope[sch.ChallengeView]},
        **cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    },
)
def login(body: sch.PlatformLoginRequest, request: Request, response: Response):
    if not same_origin(request):
        raise ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    if body.captcha is not None:
        raise ServiceError(INVALID_REQUEST, "图形验证码暂未启用", status_code=400)
    # P 恒返回挑战（已绑 MFA → login 挑战，未绑 → enrollment 挑战），不直接发会话
    outcome = platform_auth.platform_login(body.email, body.password)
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
        200: {"model": SingleEnvelope[sch.PlatformSessionView]},
        **cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    },
)
def mfa_verify(body: sch.MfaVerifyRequest, request: Request, response: Response):
    if not same_origin(request):
        raise ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    # audience=platform 的 login 挑战才能换 P 会话；tenant 挑战在此被拒绝
    result = platform_auth.verify_platform_mfa(
        str(body.challenge_id), body.code, settings=request.app.state.settings
    )
    _set_cookie(response, request, str(result["token"]))
    view = dict(cast(dict[str, object], result["view"]))
    view.pop("_session_id", None)
    response.headers["Cache-Control"] = "no-store"
    return _envelope(view)


@router.get(
    "/me",
    response_model=SingleEnvelope[sch.PlatformSessionView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(P_SESSION)],
)
def me(request: Request, response: Response):
    view, _ = _actor(request)
    response.headers["Cache-Control"] = "no-store"
    return _envelope(view)


@router.get(
    "/csrf",
    response_model=SingleEnvelope[sch.CsrfView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(P_SESSION)],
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
    dependencies=[Depends(P_SESSION)],
)
def logout(request: Request, response: Response):
    _, session_id = _actor(request)
    # Origin+CSRF 守卫与 tenant 完全同源（复用 api.check_csrf，不复制实现）
    check_csrf(request, session_id)
    platform_auth.platform_logout(request.cookies.get(PLATFORM_SESSION_COOKIE) or "")
    response.delete_cookie(
        PLATFORM_SESSION_COOKIE, path="/", httponly=True, samesite="lax"
    )


@router.post(
    "/mfa/enrollments",
    status_code=201,
    response_model=SingleEnvelope[sch.EnrollmentView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
    openapi_extra={"security": []},
)
def start_enrollment(
    body: sch.EnrollmentStartRequest, request: Request, response: Response
):
    if not same_origin(request):
        raise ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    if body.challenge_id:
        # 已绑定 MFA 的改绑/再验证不在本任务范围：与 tenant 同口径返回 STATE_CONFLICT
        raise ServiceError(
            sec.STATE_CONFLICT, "已绑定 MFA 的变更需要独立的再验证流程", status_code=409
        )
    # platform enrollment challenge 只能走 platform 受众，不与 tenant 挑战互换
    result = service.start_mfa_enrollment(
        str(body.enrollment_challenge_id),
        settings=request.app.state.settings,
        audience="platform",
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
        raise ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)
    service.confirm_mfa_enrollment(
        str(enrollment_id),
        body.code,
        settings=request.app.state.settings,
        audience="platform",
    )
    response.headers["Cache-Control"] = "no-store"
