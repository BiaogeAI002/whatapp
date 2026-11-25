"""LOG01: real HTTP errors/access logs with correlated IDs and no secret values."""

import json
import logging
import sys

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from starlette.testclient import TestClient

from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import JsonFormatter
from app.core.request_id import get_request_id
from app.main import create_app

RID = "00000000-0000-4000-8000-000000000055"
SECRET = "SENTINEL_password_token_body_query"


class Collect(logging.Handler):
    def __init__(self):
        super().__init__()
        self.payloads = []

    def emit(self, record):
        self.payloads.append(json.loads(JsonFormatter().format(record)))


@pytest.fixture()
def observed_app():
    app = create_app(Settings(app_env="test"))
    collected = Collect()
    root = logging.getLogger()
    root.addHandler(collected)
    try:
        yield app, TestClient(app, raise_server_exceptions=False), collected.payloads
    finally:
        root.removeHandler(collected)


@pytest.mark.parametrize("status", [401, 403, 429, 503])
def test_business_errors_log_code_status_and_same_trace_id_without_body(observed_app, status):
    app, client, logs = observed_app

    @app.post("/observed/{item}")
    def rejected(item: str):
        raise AppError("AUTH_REQUIRED", SECRET, status_code=status, details={"token": SECRET})

    response = client.post(
        f"/observed/{SECRET}?token={SECRET}",
        json={"password": SECRET},
        headers={"X-Request-ID": RID, "Authorization": f"Bearer {SECRET}", "Cookie": SECRET},
    )
    assert response.status_code == status
    assert response.json()["trace_id"] == response.headers["X-Request-ID"] == RID
    access = [p for p in logs if p.get("event") == "http_access"]
    errors = [p for p in logs if p.get("event") == "business_error"]
    assert len(access) == len(errors) == 1
    assert access[0]["path"] == errors[0]["path"] == "/observed/{item}"
    assert access[0]["request_id"] == errors[0]["request_id"] == RID
    assert errors[0]["code"] == "AUTH_REQUIRED"
    assert errors[0]["status"] == access[0]["status"] == status
    assert errors[0]["level"] == ("ERROR" if status >= 500 else "WARNING")
    assert access[0]["duration_ms"] >= 0
    assert SECRET not in json.dumps(logs)


def test_unhandled_error_correlates_response_access_and_error_without_exception_args(observed_app):
    app, client, logs = observed_app

    @app.get("/explode/{item}")
    def explode(item: str):
        raise RuntimeError(SECRET)

    response = client.get(f"/explode/{SECRET}", headers={"X-Request-ID": RID})
    assert response.status_code == 500
    assert response.json()["trace_id"] == response.headers["X-Request-ID"] == RID
    access = next(p for p in logs if p.get("event") == "http_access")
    error = next(p for p in logs if p.get("event") == "unhandled_error")
    assert access["request_id"] == error["request_id"] == RID
    assert access["status"] == error["status"] == 500
    assert error["exc"]["type"] == "RuntimeError"
    assert any(frame["function"] == "explode" for frame in error["exc"]["frames"])
    assert SECRET not in json.dumps(logs)
    assert get_request_id() != RID


def test_success_and_unmatched_route_log_once_without_user_path(observed_app):
    _, client, logs = observed_app
    assert client.get("/health", headers={"X-Request-ID": RID}).status_code == 200
    response = client.get(f"/{SECRET}?token={SECRET}")
    assert response.status_code == 404
    access = [p for p in logs if p.get("event") == "http_access"]
    assert [p["path"] for p in access] == ["/health", "<unmatched>"]
    assert access[0]["request_id"] == RID
    assert access[1]["request_id"] != RID
    assert SECRET not in json.dumps(logs)


def test_validation_and_http_errors_do_not_record_detail_or_input(observed_app):
    app, client, logs = observed_app

    @app.get("/number/{value}")
    def number(value: int):
        return value

    @app.get("/http-error")
    def http_error():
        raise HTTPException(status_code=403, detail=SECRET)

    assert client.get(f"/number/{SECRET}").status_code == 422
    assert client.get("/http-error").status_code == 403
    assert {p.get("event") for p in logs} >= {"validation_error", "http_error", "http_access"}
    assert SECRET not in json.dumps(logs)


def test_formatter_drops_external_text_args_extra_and_exception_message():
    try:
        raise ValueError(SECRET)
    except ValueError:
        record = logging.LogRecord(
            "httpx", logging.ERROR, "external.py", 1, "%s", (SECRET,), sys.exc_info()
        )
    record.password = SECRET
    payload = json.loads(JsonFormatter().format(record))
    assert SECRET not in json.dumps(payload)
    assert payload["exc"]["type"] == "ValueError"


def test_formatter_emits_whitelisted_media_lifecycle_fields_only():
    record = logging.LogRecord(
        "app.modules.conversations.media",
        logging.INFO,
        "media.py",
        1,
        "media_attachment",
        (),
        None,
    )
    record.event = "media_attachment"
    record.tenant_id = "tenant-1"
    record.message_id = "message-1"
    record.attachment_id = "attachment-1"
    record.media_state = "ready"
    record.error_code = None
    record.filename = SECRET
    record.storage_key = SECRET
    payload = json.loads(JsonFormatter().format(record))
    assert payload["event"] == "media_attachment"
    assert payload["tenant_id"] == "tenant-1"
    assert payload["message_id"] == "message-1"
    assert payload["attachment_id"] == "attachment-1"
    assert payload["media_state"] == "ready"
    assert payload["error_code"] is None
    assert SECRET not in json.dumps(payload)


@pytest.mark.parametrize("value", ["verbose", "off", "INFO\npassword", ""])
def test_log_level_rejects_unknown_configuration(value):
    with pytest.raises(ValidationError):
        Settings(app_env="test", log_level=value)


def test_log_level_is_environment_driven_and_normalized(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "debug")
    assert Settings(app_env="test").log_level == "DEBUG"


def test_uvicorn_handlers_are_routed_to_json_without_raw_access_logging(monkeypatch):
    from app.core.logging import configure_logging

    server = logging.getLogger("uvicorn")
    access = logging.getLogger("uvicorn.access")
    monkeypatch.setattr(server, "handlers", [logging.StreamHandler()])
    monkeypatch.setattr(server, "propagate", False)
    monkeypatch.setattr(access, "disabled", False)
    configure_logging()
    assert server.handlers == []
    assert server.propagate is True
    assert access.disabled is True


def test_level_change_applies_without_duplicate_stdout_handlers(monkeypatch):
    from app.core.logging import configure_logging

    root = logging.getLogger()
    monkeypatch.setattr(root, "level", root.level)
    configure_logging("WARNING")
    handlers = list(root.handlers)
    assert root.level == logging.WARNING
    configure_logging("INFO")
    assert root.level == logging.INFO
    assert root.handlers == handlers


def test_stream_failure_after_headers_is_logged_as_incomplete(observed_app):
    from starlette.responses import StreamingResponse

    app, client, logs = observed_app

    @app.get("/stream")
    def stream():
        async def chunks():
            yield b"first"
            raise RuntimeError(SECRET)

        return StreamingResponse(chunks())

    response = client.get("/stream", headers={"X-Request-ID": RID})
    assert response.status_code == 200  # Headers already sent cannot become 500.
    access = next(p for p in logs if p.get("event") == "http_access")
    assert access["status"] == 200
    assert access["completed"] is False
    assert access["level"] == "ERROR"
    assert access["request_id"] == RID
    assert SECRET not in json.dumps(logs)


@pytest.mark.parametrize("name", ["httpx", f"app.external.{SECRET}"])
def test_external_logger_cannot_inject_structured_fields(name):
    record = logging.LogRecord(name, logging.INFO, "external.py", 1, SECRET, (), None)
    record.event = "http_access"
    record.path = SECRET
    record.request_id = SECRET
    payload = json.loads(JsonFormatter().format(record))
    assert SECRET not in json.dumps(payload)


async def test_non_http_scope_passes_through_without_request_id_or_access_log():
    from app.core.request_logging import RequestLoggingMiddleware

    messages = []

    async def endpoint(scope, receive, send):
        assert scope["type"] == "lifespan"
        assert "wa_request_id" not in scope
        assert await receive() == {"type": "lifespan.startup"}
        await send({"type": "lifespan.startup.complete"})

    async def receive():
        return {"type": "lifespan.startup"}

    async def send(message):
        messages.append(message)

    await RequestLoggingMiddleware(endpoint)({"type": "lifespan"}, receive, send)
    assert messages == [{"type": "lifespan.startup.complete"}]


@pytest.mark.parametrize("use_streaming_response", [False, True])
async def test_client_disconnect_marks_stream_incomplete(use_streaming_response):
    import asyncio

    from starlette.responses import StreamingResponse

    from app.core.logging import configure_logging
    from app.core.request_logging import RequestLoggingMiddleware

    configure_logging()

    records = []
    first_chunk_sent = asyncio.Event()

    async def endpoint(scope, receive, send):
        if use_streaming_response:
            async def chunks():
                yield b"first"
                await asyncio.Event().wait()

            await StreamingResponse(chunks())(scope, receive, send)
            return
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"first", "more_body": True})
        assert await receive() == {"type": "http.disconnect"}

    async def receive():
        await first_chunk_sent.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        records.append(message)
        if message["type"] == "http.response.body":
            first_chunk_sent.set()

    handler = logging.getLogger()
    collected = Collect()
    handler.addHandler(collected)
    try:
        await RequestLoggingMiddleware(endpoint)(
            {"type": "http", "method": "GET", "path": "/stream", "headers": [],
             "asgi": {"spec_version": "2.3"}},
            receive,
            send,
        )
    finally:
        handler.removeHandler(collected)
    access = next(p for p in collected.payloads if p.get("event") == "http_access")
    assert access["status"] == 200
    assert access["completed"] is False
    assert access["level"] == "ERROR"
