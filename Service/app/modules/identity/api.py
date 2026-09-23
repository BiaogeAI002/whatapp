"""Tenant M-face authentication endpoints (API01); P and S remain separate scopes."""

import hmac
from typing import Any, cast
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import APIKeyCookie

from app.contracts.schemas import ErrorBody, SingleEnvelope
from app.core.errors import AUTH_REQUIRED, FORBIDDEN, INVALID_REQUEST
from app.core.request_id import get_request_id
from app.modules.identity import schemas as sch
from app.modules.identity import security as sec
from app.modules.identity import service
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


def _trace() -> str:
    return get_request_id()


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
