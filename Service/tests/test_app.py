import json

from app.core.config import Settings
from app.core.errors import AppError
from app.main import create_app


def make_client():
    app = create_app(Settings(app_env="test"))
    from starlette.testclient import TestClient

    return app, TestClient(app)


def test_404_uses_envelope():
    _, client = make_client()
    resp = client.get("/no-such-route")
    assert resp.status_code == 404
    body = resp.json()
    assert body["code"] == "not_found"
    assert body["request_id"] == resp.headers["X-Request-ID"]


def test_request_id_header_injected_when_missing():
    _, client = make_client()
    resp = client.get("/health")
    assert resp.headers["X-Request-ID"]  # 成功响应不包封套，但 header 一定带回


def test_request_id_header_echoed_when_provided():
    _, client = make_client()
    resp = client.get("/health", headers={"X-Request-ID": "trace-9"})
    assert resp.headers["X-Request-ID"] == "trace-9"


def test_app_error_handler_returns_envelope():
    app, _ = make_client()
    handler = app.exception_handlers[AppError]
    from starlette.requests import Request

    req = Request(scope={"type": "http", "method": "GET", "path": "/", "headers": []})

    async def call():
        return await handler(req, AppError(code="conflict", message="资源冲突", status_code=409))

    import asyncio

    resp = asyncio.run(call())
    assert resp.status_code == 409
    assert json.loads(resp.body)["code"] == "conflict"
