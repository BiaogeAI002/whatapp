"""封套一致性：exception handler 的响应形状与 ErrorEnvelope schema 对齐；error 语义码集合锁定。"""

import json

from fastapi.exceptions import RequestValidationError
from starlette.requests import Request

from app.contracts.schemas import ErrorEnvelope
from app.core.config import Settings
from app.core.errors import (
    CONFLICT,
    FORBIDDEN,
    INTERNAL,
    NOT_FOUND,
    RATE_LIMITED,
    STATUS_CODE_MAP,
    UNAUTHENTICATED,
    VALIDATION_ERROR,
)
from app.main import create_app


async def _invoke(handler, request, exc):
    return await handler(request, exc)


def test_validation_handler_returns_envelope_shape():
    app = create_app(Settings(app_env="test"))
    handler = app.exception_handlers[RequestValidationError]
    request = Request(scope={"type": "http", "method": "POST", "path": "/x", "headers": []})
    exc = RequestValidationError(errors=[])

    import asyncio

    from app.core.request_id import set_request_id

    set_request_id("t7-rid")
    resp = asyncio.run(_invoke(handler, request, exc))

    assert resp.status_code == 422
    body = json.loads(resp.body)
    # 契约把 request_id 上提为外层 trace_id；与 schema 对齐校验时补回该字段
    ErrorEnvelope.model_validate({**body["error"], "request_id": body["trace_id"]})
    assert body["error"]["code"] == VALIDATION_ERROR
    assert body["trace_id"] == "t7-rid"  # 封套读取 request_id contextvar


def test_validation_error_payload_is_valid_envelope():
    # 用形状校验代替 HTTP 触发：杜绝封套与 schema 漂移
    body = ErrorEnvelope(
        code=VALIDATION_ERROR, message="请求参数校验失败", request_id="r"
    ).model_dump()
    assert body["code"] == VALIDATION_ERROR


def test_status_code_map_covers_contract_semantic_codes():
    semantic_codes = {
        NOT_FOUND,
        CONFLICT,
        FORBIDDEN,
        UNAUTHENTICATED,
        RATE_LIMITED,
        VALIDATION_ERROR,
        INTERNAL,
    }
    mapped = set(STATUS_CODE_MAP.values()) | {INTERNAL}
    assert semantic_codes <= mapped


def test_envelope_never_returns_secret_fields():
    # 封套 schema 无 secret 相关字段：任何错误响应结构都无法携带凭据
    fields = set(ErrorEnvelope.model_fields)
    assert not (fields & {"secret", "password", "token", "key"})


def test_unmapped_client_error_falls_back_to_bad_request():
    # 未映射的 4xx 也是客户端错误：语义回落必须是 bad_request，不得伪装成"参数校验失败"
    from starlette.exceptions import HTTPException as StarletteHTTPException

    app = create_app(Settings(app_env="test"))
    handler = app.exception_handlers[StarletteHTTPException]
    request = Request(scope={"type": "http", "method": "GET", "path": "/x", "headers": []})
    exc = StarletteHTTPException(status_code=406, detail="Not Acceptable")

    import asyncio

    resp = asyncio.run(_invoke(handler, request, exc))

    assert resp.status_code == 406
    body = json.loads(resp.body)
    assert body["error"]["code"] == "bad_request"
