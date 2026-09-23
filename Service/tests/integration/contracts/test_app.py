import json

import httpx

from app.core import request_id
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
    assert body["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert body["trace_id"] == resp.headers["X-Request-ID"]


def test_request_id_header_injected_when_missing():
    _, client = make_client()
    resp = client.get("/health")
    assert resp.headers["X-Request-ID"]  # 成功响应不包封套，但 header 一定带回


def test_request_id_header_echoed_when_valid_uuid_is_provided():
    _, client = make_client()
    request_id = "00000000-0000-4000-8000-000000000009"
    resp = client.get("/health", headers={"X-Request-ID": request_id})
    assert resp.headers["X-Request-ID"] == request_id


def test_invalid_request_id_is_replaced_by_uuid():
    import uuid

    _, client = make_client()
    resp = client.get("/health", headers={"X-Request-ID": "trace-9"})
    assert str(uuid.UUID(resp.headers["X-Request-ID"])) == resp.headers["X-Request-ID"]


def test_app_error_handler_returns_envelope():
    app, _ = make_client()
    handler = app.exception_handlers[AppError]
    from starlette.requests import Request

    req = Request(scope={"type": "http", "method": "GET", "path": "/", "headers": []})

    async def call():
        return await handler(
            req, AppError(code="STATE_CONFLICT", message="资源冲突", status_code=409)
        )

    import asyncio

    resp = asyncio.run(call())
    assert resp.status_code == 409
    assert json.loads(resp.body)["error"]["code"] == "STATE_CONFLICT"


async def test_request_id_context_restored_after_response():
    # 请求结束后 contextvar 必须回滚：泄漏会让同 context 的后续任务读到上一条请求的 ID
    app = create_app(Settings(app_env="test"))
    token = request_id.request_id_var.set("outer-value")
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            resp = await client.get("/health")
        assert resp.status_code == 200
        assert request_id.request_id_var.get() == "outer-value"
    finally:
        request_id.request_id_var.reset(token)


def test_app_error_headers_reach_response():
    # 429 类业务错误必须能把 Retry-After 透传到响应头（契约 §1）
    from starlette.requests import Request

    from app.core.errors import RATE_LIMITED

    app = create_app(Settings(app_env="test"))
    handler = app.exception_handlers[AppError]

    async def call():
        req = Request(scope={"type": "http", "method": "GET", "path": "/x", "headers": []})
        return await handler(
            req,
            AppError(RATE_LIMITED, "过频", status_code=429, headers={"Retry-After": "900"}),
        )

    import asyncio

    resp = asyncio.run(call())
    assert resp.status_code == 429
    assert resp.headers["retry-after"] == "900"
    assert json.loads(resp.body)["error"]["code"] == "RATE_LIMITED"
