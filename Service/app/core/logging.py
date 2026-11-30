"""JSON 日志白名单：不渲染任意消息、参数、异常文本或源代码行。"""

import json
import logging
import os
import sys
import traceback
import uuid
from collections import deque
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TYPE_CHECKING

from starlette.types import Scope

from app.core.request_id import get_request_id

if TYPE_CHECKING:
    from app.core.config import Settings

_configured = False
_EVENTS = {
    "http_access": "HTTP request finished",
    "business_error": "Business request rejected",
    "validation_error": "Request validation failed",
    "http_error": "HTTP request rejected",
    "unhandled_error": "Unhandled request failure",
    "media_attachment": "Inbound media lifecycle changed",
    "worker_started": "Worker started",
    "worker_config_invalid": "Worker configuration is invalid",
    "worker_db_unavailable": "Worker cannot reach the database",
    "worker_singleton_waiting": "Worker waiting for the singleton lock",
    "worker_singleton_blocked": "Worker singleton lock not acquired",
    "worker_singleton_acquired": "Worker singleton lock acquired after waiting",
    "worker_iteration_failed": "Worker iteration failed",
    "worker_exiting": "Worker exiting after failure",
    "campaign_validation_slow": "Campaign validation exceeded half lease",
    "worker_lease_renewed": "Campaign validation lease renewed",
    "worker_lease_renewal_failed": "Campaign validation lease renewal failed",
    "worker_lease_lost": "Campaign validation lost its job lease",
}
_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "TRACE", "CONNECT"}
_STRUCTURED_LOGGERS = {
    "app.core.errors",
    "app.core.request_logging",
    "app.modules.conversations.media",
    "app.modules.conversations.service",
    "app.modules.campaigns.validation",
    "app.workers.campaign_worker",
}
_OWNED_HANDLER = "_wa_log_owned"
# F21.01-H：进程启动时由 logging bootstrap 生成的不可反查 UUIDv4，进程内恒定；
# 不取自 hostname/pid/容器名，也没有任何请求注入点。
_instance_id: str | None = None


def instance_id() -> str:
    global _instance_id
    if _instance_id is None:
        _instance_id = str(uuid.uuid4())
    return _instance_id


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
            "instance_id": instance_id(),
            "level": record.levelname,
            "logger": record.name if record.name in _STRUCTURED_LOGGERS else "external",
            "msg": _EVENTS[event] if trusted else "Unstructured log message omitted",
            "request_id": getattr(record, "request_id", get_request_id()) if trusted
            else get_request_id(),
        }
        if trusted:
            payload["event"] = event
            for key in (
                "method",
                "path",
                "status",
                "duration_ms",
                "code",
                "completed",
                "tenant_id",
                "message_id",
                "attachment_id",
                "media_state",
                "error_code",
                "worker",
                "interval_seconds",
                "consecutive_failures",
                "attempt",
                "backoff_seconds",
                "lock_timeout_seconds",
                "job_id",
                "campaign_id",
                "elapsed_seconds",
                "lease_seconds",
                "lease_generation",
                "lease_stage",
            ):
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


class _SecureRotatingFileHandler(RotatingFileHandler):
    def _open(self):
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
        descriptor = os.open(self.baseFilename, flags, 0o600)
        return os.fdopen(descriptor, self.mode, encoding=self.encoding, errors=self.errors)

    def doRollover(self):
        super().doRollover()
        for index in range(1, self.backupCount + 1):
            rotated = Path(f"{self.baseFilename}.{index}")
            if rotated.exists():
                os.chmod(rotated, 0o600)


def reset_logging_for_tests() -> None:
    global _configured
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, _OWNED_HANDLER, False):
            root.removeHandler(handler)
            handler.close()
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        server = logging.getLogger(name)
        server.handlers.clear()
        server.propagate = False
        server.disabled = False
    global _instance_id
    _instance_id = None
    _configured = False


def _file_handler(path: Path, *, level: int, max_bytes: int, backup_count: int) -> logging.Handler:
    created = not path.parent.exists()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if created:
        os.chmod(path.parent, 0o700)
    handler = _SecureRotatingFileHandler(
        path, maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8", delay=True
    )
    handler.setLevel(level)
    handler.setFormatter(JsonFormatter())
    setattr(handler, _OWNED_HANDLER, True)
    return handler


def configure_logging(settings: "Settings | str | None" = None) -> None:
    global _configured
    if isinstance(settings, str):
        from app.core.config import Settings

        settings = Settings(log_level=settings)
    if settings is None:
        from app.core.config import Settings

        settings = Settings()
    root = logging.getLogger()
    if not _configured:
        handlers: list[logging.Handler] = []
        if "stdout" in settings.log_output:
            handler = logging.StreamHandler(sys.stdout)
            handler.setFormatter(JsonFormatter())
            setattr(handler, _OWNED_HANDLER, True)
            handlers.append(handler)
        if "file" in settings.log_output:
            log_dir = Path(settings.log_dir)
            # 旧 app.jsonl/error.jsonl 不再写入：升级后只产生逐实例文件。
            current_instance = instance_id()
            handlers.append(
                _file_handler(
                    log_dir / f"app-{current_instance}.jsonl",
                    level=logging.NOTSET,
                    max_bytes=settings.log_max_bytes,
                    backup_count=settings.log_backup_count,
                )
            )
            handlers.append(
                _file_handler(
                    log_dir / f"error-{current_instance}.jsonl",
                    level=logging.WARNING,
                    max_bytes=settings.log_max_bytes,
                    backup_count=settings.log_backup_count,
                )
            )
        for existing in list(root.handlers):
            if getattr(existing, _OWNED_HANDLER, False):
                root.removeHandler(existing)
                existing.close()
        for owned_handler in handlers:
            root.addHandler(owned_handler)
        _configured = True
    root.setLevel(settings.log_level)
    # Uvicorn 的自身 handler 不经 root；移除文本出口，统一通过受控 JSON handler。
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        server = logging.getLogger(name)
        server.handlers.clear()
        server.propagate = True
        server.setLevel(settings.log_level)
    # HTTP 访问由请求中间件记录一次，避免默认 access log 暴露原始路径/query。
    logging.getLogger("uvicorn.access").disabled = True
