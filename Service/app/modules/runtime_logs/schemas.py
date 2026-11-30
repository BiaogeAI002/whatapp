"""Runtime log read DTO."""

from typing import Literal

from pydantic import BaseModel, Field


class RuntimeLogView(BaseModel):
    occurred_at: str
    level: Literal["info", "warning", "error"]
    event: str
    component: str
    request_id: str | None
    summary: str
    metadata: dict[str, str | int | float | bool] = Field(default_factory=dict)
    # F21.01-H 恒返键：服务端 bootstrap 生成的实例 UUID 与来源流。
    instance_id: str
    stream: Literal["app", "error"]
