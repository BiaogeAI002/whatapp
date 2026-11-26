"""全局契约 DTO：所有接口共用错误封套/分页/版本形状，是契约锁定工件的内容源。"""

from typing import Any, Generic, TypeVar
from uuid import UUID

from pydantic import BaseModel, Field

IDEMPOTENCY_KEY_HEADER = "Idempotency-Key"
# 运行时 identity/api.py::_require_idempotency_key 的等价机读声明：
# 16-128 位 ASCII（U+0000-U+007F）。用 (?![\s\S]) 严格锚定整串末尾，避免
# ECMA-262 `$` 在末尾换行前提前匹配；该边界只影响声明，不改运行时校验。
IDEMPOTENCY_KEY_PATTERN = r"^[\u0000-\u007F]{16,128}(?![\s\S])"

T = TypeVar("T")


class ErrorEnvelope(BaseModel):
    """所有非 2xx 响应的统一封套；message 用户可读且永不回显 secret。"""

    code: str
    message: str
    details: Any | None = None
    request_id: str


class Page(BaseModel, Generic[T]):
    """T01 骨架遗留的偏移分页形状；未被任何路由引用，仅为既有测试保留。
    契约游标分页以 PageMeta 为准，勿在新端点使用。"""

    items: list[T]
    total: int
    page: int
    page_size: int


# API 版本单一来源：main.py 的 OpenAPI info.version 与 /version 响应的 api_version 都取这里
API_VERSION = "0.3.0"


class VersionInfo(BaseModel):
    service_version: str = "0.1.0"
    api_version: str = API_VERSION


class HealthStatus(BaseModel):
    status: str = "ok"


class ErrorDetail(BaseModel):
    """字段级错误细节：field 定位、reason 业务原因。"""

    field: str
    reason: str | None = None


class Error(BaseModel):
    """传输层错误体：request_id 以顶层 trace_id 出现，不在 error 内重复。"""

    code: str
    message: str
    details: list[ErrorDetail] | None = None


# 业务错误体：外层 error + trace_id，不回显 secret
class ErrorBody(BaseModel):
    error: Error
    trace_id: UUID


class SingleEnvelope(BaseModel, Generic[T]):
    """单资源成功包装：data + trace_id。"""

    data: T
    trace_id: str


class PageMeta(BaseModel):
    """游标分页元数据：limit 1-100，next_cursor 为空表示没有下一页。"""

    limit: int = Field(ge=1, le=100)
    next_cursor: str | None = None


class ListEnvelope(BaseModel, Generic[T]):
    """列表成功包装：data + 分页 + trace_id。"""

    data: list[T]
    page: PageMeta
    trace_id: str
