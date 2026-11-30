"""统一异常出口：AppError + 各类异常的封套响应。通用错误码与 API-CONTRACT §1 错误表逐项对齐。"""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.contracts.schemas import ErrorDetail, ErrorEnvelope
from app.core.logging import request_fields

logger = logging.getLogger(__name__)

INVALID_REQUEST = "INVALID_REQUEST"
AUTH_REQUIRED = "AUTH_REQUIRED"
FORBIDDEN = "FORBIDDEN"
RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
STATE_CONFLICT = "STATE_CONFLICT"
IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
# 乐观并发与引用冲突（§1 错误表）：If-Match 版本不符回 VERSION_CONFLICT；
# 被子组织/成员挂靠的组织停用回 RESOURCE_IN_USE；缺 If-Match 回 PRECONDITION_REQUIRED
VERSION_CONFLICT = "VERSION_CONFLICT"
RESOURCE_IN_USE = "RESOURCE_IN_USE"
PRECONDITION_REQUIRED = "PRECONDITION_REQUIRED"
# 一次性能力失效（§1 错误表 410 行定名 TOKEN_EXPIRED）：邀请令牌过期回本码，
# 已消费（重放）回 409 STATE_CONFLICT——两类失败分开报，客户端处理路径不同
TOKEN_EXPIRED = "TOKEN_EXPIRED"
# T04-C 媒体外发四码：file 未就绪/能力未验证走 409，类型/大小走 422
MEDIA_FILE_NOT_READY = "MEDIA_FILE_NOT_READY"
MEDIA_TYPE_UNSUPPORTED = "MEDIA_TYPE_UNSUPPORTED"
MEDIA_TOO_LARGE = "MEDIA_TOO_LARGE"
PROVIDER_CAPABILITY_UNSUPPORTED = "PROVIDER_CAPABILITY_UNSUPPORTED"
# F07.03：未配置正规翻译供应商时能力不启用（409），不得回 500。
TRANSLATION_PROVIDER_UNAVAILABLE = "TRANSLATION_PROVIDER_UNAVAILABLE"
TRANSLATION_PROVIDER_ERROR = "TRANSLATION_PROVIDER_ERROR"
TRANSLATION_TIMEOUT = "TRANSLATION_TIMEOUT"
VALIDATION_FAILED = "VALIDATION_FAILED"
# F06.02C 单条模板发送（P0 冻结稿）：同意缺失与服务窗关闭是状态冲突 409；
# 模板审批/可发送性属于资源语义 422，和 P0 §3 错误表逐项对应。
CONSENT_MISSING = "CONSENT_MISSING"
SERVICE_WINDOW_CLOSED = "SERVICE_WINDOW_CLOSED"
TEMPLATE_NOT_APPROVED = "TEMPLATE_NOT_APPROVED"
TEMPLATE_NOT_SENDABLE = "TEMPLATE_NOT_SENDABLE"
RATE_LIMITED = "RATE_LIMITED"
INTERNAL = "INTERNAL"

_STATUS_CODE_MAP = {
    400: INVALID_REQUEST,
    401: AUTH_REQUIRED,
    403: FORBIDDEN,
    404: RESOURCE_NOT_FOUND,
    405: METHOD_NOT_ALLOWED,
    409: STATE_CONFLICT,
    422: VALIDATION_FAILED,
    429: RATE_LIMITED,
}

STATUS_CODE_MAP = _STATUS_CODE_MAP  # 测试与契约文档引用用公开别名


class AppError(Exception):
    """业务错误：code 为锁定机器码，message 用户可读（不含 secret）；
    headers 携带契约要求的响应头（如 429 RATE_LIMITED 的 Retry-After）。"""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details=None,
        headers: dict[str, str] | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details
        self.headers = headers


def _envelope(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details=None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    # 错误一律契约形状：外层 error + trace_id（trace_id 与 X-Request-ID 同源）
    inner = ErrorEnvelope(
        code=code, message=message, details=details,
        request_id=str(request_fields(request.scope)["request_id"])
    ).model_dump()
    body = {
        "error": {k: inner[k] for k in ("code", "message", "details")},
        "trace_id": inner["request_id"],
    }
    response_headers = dict(headers or {})
    response_headers["X-Request-ID"] = inner["request_id"]
    return JSONResponse(status_code=status_code, content=body, headers=response_headers)


def install_exception_handlers(app: FastAPI) -> None:
    # 类型桩的逆变限制：handler 接收异常子类型在运行时正确，
    # 桩声明为 Exception，行为已由 404/直调用测试证明
    app.add_exception_handler(AppError, _app_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _validation_handler)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, _http_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, _unhandled_handler)


async def _app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    logger.log(
        logging.ERROR if exc.status_code >= 500 else logging.WARNING,
        "business_error",
        extra={"event": "business_error", **request_fields(request.scope),
               "status": exc.status_code, "code": exc.code},
    )
    return _envelope(
        request, exc.status_code, exc.code, exc.message, exc.details, exc.headers
    )


async def _validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # 请求参数校验失败；细节翻译成契约形状 {field, reason}：loc 去掉首段来源前缀拼点路径。
    # pydantic 原生 errors() 携带 input/ctx，会把用户原始输入（含密码）回显到响应，必须整体丢弃
    details = [
        ErrorDetail(
            field=".".join(str(p) for p in err.get("loc", ())[1:]),
            reason=str(err.get("msg")),
        )
        for err in exc.errors()
    ]
    logger.warning(
        "validation_error", extra={"event": "validation_error", **request_fields(request.scope),
                                   "status": 422, "code": VALIDATION_FAILED},
    )
    return _envelope(request, 422, VALIDATION_FAILED, "请求参数校验失败", details=details)


async def _http_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    # 未映射的状态码按类别兜底：5xx 统一 INTERNAL；4xx 统一客户端错误 INVALID_REQUEST。
    # 只有 422 才是"参数校验失败"，其他客户端错误（如 406/410/413/415）不得伪装成校验类语义
    code = _STATUS_CODE_MAP.get(
        exc.status_code, INTERNAL if exc.status_code >= 500 else INVALID_REQUEST
    )
    message = str(exc.detail) if isinstance(exc.detail, str) else "请求处理失败"
    logger.log(
        logging.ERROR if exc.status_code >= 500 else logging.WARNING,
        "http_error", extra={"event": "http_error", **request_fields(request.scope),
                             "status": exc.status_code, "code": code},
    )
    return _envelope(request, exc.status_code, code, message)


async def _unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error(
        "unhandled_error", exc_info=exc,
        extra={"event": "unhandled_error", **request_fields(request.scope),
               "status": 500, "code": INTERNAL},
    )
    return _envelope(request, 500, INTERNAL, "内部错误")
