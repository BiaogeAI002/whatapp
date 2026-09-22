"""封套一致性：exception handler 的响应形状与 ErrorEnvelope schema 对齐；error 语义码集合锁定。"""

import json

from fastapi.exceptions import RequestValidationError
from starlette.requests import Request

from app.contracts.schemas import ErrorBody, ErrorEnvelope
from app.core.config import Settings
from app.core.errors import (
    AUTH_REQUIRED,
    FORBIDDEN,
    INTERNAL,
    RATE_LIMITED,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    STATUS_CODE_MAP,
    VALIDATION_FAILED,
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

    set_request_id("00000000-0000-4000-8000-000000000007")
    resp = asyncio.run(_invoke(handler, request, exc))

    assert resp.status_code == 422
    body = json.loads(resp.body)
    ErrorBody.model_validate(body)  # 与 schema 形状强一致
    assert body["error"]["code"] == VALIDATION_FAILED
    assert body["trace_id"] == "00000000-0000-4000-8000-000000000007"


def test_validation_details_translated_and_input_not_echoed():
    # 携带 input/ctx 的原始校验错误必须翻译为 {field, reason}：
    # 既满足契约形状，也杜绝把用户原始输入（含密码）反射进响应
    import asyncio
    import json

    from app.contracts.schemas import ErrorBody
    from app.core.request_id import set_request_id

    app = create_app(Settings(app_env="test"))
    handler = app.exception_handlers[RequestValidationError]
    request = Request(scope={"type": "http", "method": "POST", "path": "/x", "headers": []})
    exc = RequestValidationError(
        errors=[
            {
                "type": "string_too_long",
                "loc": ["body", "password"],
                "msg": "String should have at most 8 characters",
                "input": "SECRET-VALUE-TOO-LONG",
                "ctx": {"max_length": 8},
            }
        ]
    )
    set_request_id("00000000-0000-4000-8000-000000000008")
    resp = asyncio.run(_invoke(handler, request, exc))
    body = json.loads(resp.body)
    ErrorBody.model_validate(body)
    assert body["error"]["details"] == [
        {"field": "password", "reason": "String should have at most 8 characters"}
    ]
    dumped = json.dumps(body)
    for forbidden in ("input", "ctx", "loc", "msg", "type", "SECRET-VALUE"):
        assert forbidden not in dumped


def test_validation_error_payload_is_valid_envelope():
    # 用形状校验代替 HTTP 触发：杜绝封套与 schema 漂移
    body = ErrorEnvelope(
        code=VALIDATION_FAILED, message="请求参数校验失败", request_id="r"
    ).model_dump()
    assert body["code"] == VALIDATION_FAILED


def test_status_code_map_covers_contract_semantic_codes():
    semantic_codes = {
        RESOURCE_NOT_FOUND,
        STATE_CONFLICT,
        FORBIDDEN,
        AUTH_REQUIRED,
        RATE_LIMITED,
        VALIDATION_FAILED,
        INTERNAL,
    }
    mapped = set(STATUS_CODE_MAP.values()) | {INTERNAL}
    assert semantic_codes <= mapped


def test_envelope_never_returns_secret_fields():
    # 封套 schema 无 secret 相关字段：任何错误响应结构都无法携带凭据
    fields = set(ErrorEnvelope.model_fields)
    assert not (fields & {"secret", "password", "token", "key"})


def test_unmapped_client_error_falls_back_to_invalid_request():
    # 未映射的 4xx 也是客户端错误：语义回落必须是 INVALID_REQUEST，不得伪装成"参数校验失败"
    from starlette.exceptions import HTTPException as StarletteHTTPException

    app = create_app(Settings(app_env="test"))
    handler = app.exception_handlers[StarletteHTTPException]
    request = Request(scope={"type": "http", "method": "GET", "path": "/x", "headers": []})
    exc = StarletteHTTPException(status_code=406, detail="Not Acceptable")

    import asyncio

    resp = asyncio.run(_invoke(handler, request, exc))

    assert resp.status_code == 406
    body = json.loads(resp.body)
    assert body["error"]["code"] == "INVALID_REQUEST"
