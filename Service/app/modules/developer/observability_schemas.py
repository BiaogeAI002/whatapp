"""T05-B API 请求明细与观测指标 DTO。"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ApiRequestView(BaseModel):
    id: UUID
    api_key_id: UUID | None
    actor_id: UUID
    route: str
    method: str
    status_code: int
    duration_ms: int
    trace_id: str
    created_at: datetime


class ApiUsageTotals(BaseModel):
    request_count: int
    success_count: int
    client_error_count: int
    server_error_count: int
    other_count: int
    success_rate: float | None
    average_duration_ms: int | None
    max_duration_ms: int | None


class ApiUsageGroup(ApiUsageTotals):
    group_key: str


class ApiUsageView(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_at: datetime = Field(alias="from")
    to: datetime
    group_by: Literal["actor", "route"]
    totals: ApiUsageTotals
    groups: list[ApiUsageGroup]
