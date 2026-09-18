"""全局契约 DTO：所有接口共用错误封套/分页/版本形状，是契约锁定工件的内容源。"""

from typing import Any, Generic, TypeVar

from pydantic import BaseModel

IDEMPOTENCY_KEY_HEADER = "Idempotency-Key"

T = TypeVar("T")


class ErrorEnvelope(BaseModel):
    """所有非 2xx 响应的统一封套；message 用户可读且永不回显 secret。"""

    code: str
    message: str
    details: Any | None = None
    request_id: str


class Page(BaseModel, Generic[T]):
    """列表分页形状；骨架期先定契约，首个分页端点接入时自动进入锁定工件。"""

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


# 业务错误体：外层 error 包裹语义码与可读信息，不回显 secret
class ContractErrorBody(BaseModel):
    error: ErrorEnvelope
    trace_id: str


class SingleEnvelope(BaseModel, Generic[T]):
    """单资源成功包装：data + trace_id。"""

    data: T
    trace_id: str


class ListEnvelope(BaseModel, Generic[T]):
    """列表成功包装：data + 分页 + trace_id。"""

    data: list[T]
    page: Page[Any] | dict[str, Any] | None = None
    trace_id: str
