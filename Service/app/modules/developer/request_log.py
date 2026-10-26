"""K request boundary guard and minimal durable request logging."""

import logging
import re
import time

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app import db
from app.core.errors import AUTH_REQUIRED
from app.core.logging import request_fields
from app.core.request_id import get_request_id
from app.modules.developer.models import ApiRequest

logger = logging.getLogger(__name__)
_SESSION_COOKIES = ("wa_session", "wa_platform_session", "wa_support_session")
_CONNECTION_DETAIL = re.compile(
    r"^/api/v1/connections/[0-9a-fA-F]{8}-[0-9a-fA-F-]{27}$"
)
_CONVERSATION_DETAIL = re.compile(
    r"^/api/v1/conversations/[0-9a-fA-F]{8}-[0-9a-fA-F-]{27}$"
)
_CONVERSATION_MESSAGES = re.compile(
    r"^/api/v1/conversations/[0-9a-fA-F]{8}-[0-9a-fA-F-]{27}/messages$"
)
_MESSAGE_DETAIL = re.compile(
    r"^/api/v1/messages/[0-9a-fA-F]{8}-[0-9a-fA-F-]{27}$"
)


def _allowed_k_route(method: str, path: str) -> bool:
    return method == "GET" and (
        path == "/api/v1/connections"
        or bool(_CONNECTION_DETAIL.fullmatch(path))
        or path == "/api/v1/conversations"
        or bool(_CONVERSATION_DETAIL.fullmatch(path))
        or bool(_CONVERSATION_MESSAGES.fullmatch(path))
        or bool(_MESSAGE_DETAIL.fullmatch(path))
    )


def _auth_error(request: Request) -> JSONResponse:
    request_id = str(request_fields(request.scope)["request_id"])
    return JSONResponse(
        status_code=401,
        content={
            "error": {
                "code": AUTH_REQUIRED,
                "message": "API key 无效或用于未授权路由",
                "details": None,
            },
            "trace_id": request_id,
        },
        headers={"X-Request-ID": request_id},
    )


class KRequestMiddleware(BaseHTTPMiddleware):
    """Validate K route isolation before body parsing, then persist valid calls."""

    def _record(
        self,
        request: Request,
        *,
        status_code: int,
        started: float,
    ) -> None:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        tenant_id = getattr(request.state, "api_key_tenant_id", None)
        api_key_id = getattr(request.state, "api_key_id", None)
        if tenant_id is None or api_key_id is None:
            return
        route = request.scope.get("route")
        candidate = str(getattr(route, "path", request.url.path))
        route_path = (
            candidate
            if candidate.startswith("/api/v1")
            else f"/api/v1{candidate}"
        )
        try:
            with db.session() as session:
                session.add(
                    ApiRequest(
                        tenant_id=tenant_id,
                        api_key_id=api_key_id,
                        actor_id=api_key_id,
                        route=route_path,
                        method=request.method,
                        status_code=status_code,
                        duration_ms=elapsed_ms,
                        trace_id=get_request_id(),
                    )
                )
                session.commit()
        except Exception:
            # 请求日志不能替换已完成的业务响应，也不记录原始 header 或错误正文。
            logger.exception("K request observation write failed")

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        raw_key = request.headers.get("x-api-key")
        if raw_key is None:
            return await call_next(request)
        if (
            not _allowed_k_route(request.method, request.url.path)
            # K 请求保持单一身份来源；M/P/S 任一会话 Cookie 都不能补充或
            # 混淆 API key 身份，即使该 Cookie 已过期或属于另一 audience。
            or any(request.cookies.get(name) for name in _SESSION_COOKIES)
        ):
            return _auth_error(request)

        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            self._record(request, status_code=500, started=started)
            raise
        self._record(request, status_code=response.status_code, started=started)
        return response
