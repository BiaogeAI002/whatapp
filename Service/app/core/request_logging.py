"""请求关联与结构化访问日志；纯 ASGI 中间件覆盖响应和异常路径。"""

import logging
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import request_fields
from app.core.request_id import request_id_var, set_request_id

logger = logging.getLogger(__name__)


class RequestLoggingMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        supplied = Headers(scope=scope).get("X-Request-ID")
        try:
            rid = str(uuid.UUID(supplied)) if supplied else str(uuid.uuid4())
        except ValueError:
            rid = str(uuid.uuid4())
        scope["wa_request_id"] = rid
        token = set_request_id(rid)
        started = time.perf_counter()
        status = 500
        completed = False
        terminal_body_sent = False
        client_disconnected = False

        async def send_with_id(message: Message) -> None:
            nonlocal status, terminal_body_sent
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = rid
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                terminal_body_sent = True

        async def receive_with_disconnect() -> Message:
            nonlocal client_disconnected
            message = await receive()
            if message["type"] == "http.disconnect":
                client_disconnected = True
            return message

        try:
            await self.app(scope, receive_with_disconnect, send_with_id)
            completed = terminal_body_sent and not client_disconnected
        finally:
            try:
                logger.log(
                    logging.ERROR if status >= 500 or not completed else logging.WARNING
                    if status >= 400
                    else logging.INFO,
                    "http_access",
                    extra={"event": "http_access", **request_fields(scope), "status": status,
                           "duration_ms": round((time.perf_counter() - started) * 1000, 3),
                           "completed": completed},
                )
            finally:
                request_id_var.reset(token)
