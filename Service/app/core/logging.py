"""JSON 日志白名单：不渲染任意消息、参数、异常文本或源代码行。"""

import json
import logging
import sys
import traceback
from collections import deque
from pathlib import Path

from starlette.types import Scope

from app.core.request_id import get_request_id

_configured = False
_EVENTS = {
    "http_access": "HTTP request finished",
    "business_error": "Business request rejected",
    "validation_error": "Request validation failed",
    "http_error": "HTTP request rejected",
    "unhandled_error": "Unhandled request failure",
}
_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "TRACE", "CONNECT"}
_STRUCTURED_LOGGERS = {"app.core.errors", "app.core.request_logging"}


def request_fields(scope: Scope) -> dict[str, object]:
    """路径只使用框架匹配的路由模板；未知路径不得回显用户 URL。"""
    route = scope.get("route")
    path = getattr(route, "path", "<unmatched>")
    method = scope.get("method", "UNKNOWN")
    return {
        "request_id": scope.get("wa_request_id", get_request_id()),
        "method": method if method in _METHODS else "UNKNOWN",
        "path": path,
    }


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        event = getattr(record, "event", None)
        if not isinstance(event, str):
            event = ""
        trusted = record.name in _STRUCTURED_LOGGERS and event in _EVENTS
        payload: dict[str, object] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name if record.name in _STRUCTURED_LOGGERS else "external",
            "msg": _EVENTS[event] if trusted else "Unstructured log message omitted",
            "request_id": getattr(record, "request_id", get_request_id()) if trusted
            else get_request_id(),
        }
        if trusted:
            payload["event"] = event
            for key in ("method", "path", "status", "duration_ms", "code", "completed"):
                if hasattr(record, key):
                    payload[key] = getattr(record, key)
        if record.exc_info:
            exc_type, _, tb = record.exc_info
            payload["exc"] = {
                "type": exc_type.__name__ if exc_type else "UnknownError",
                "frames": [
                    {"file": Path(frame.f_code.co_filename).name,
                     "line": line, "function": frame.f_code.co_name}
                    for frame, line in deque(traceback.walk_tb(tb), maxlen=20)
                ],
            }
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    global _configured
    root = logging.getLogger()
    if not _configured:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        root.handlers.clear()
        root.addHandler(handler)
        _configured = True
    root.setLevel(level)
    # Uvicorn 的自身 handler 不经 root；移除文本出口，统一通过受控 JSON handler。
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        server = logging.getLogger(name)
        server.handlers.clear()
        server.propagate = True
        server.setLevel(level)
    # HTTP 访问由请求中间件记录一次，避免默认 access log 暴露原始路径/query。
    logging.getLogger("uvicorn.access").disabled = True
