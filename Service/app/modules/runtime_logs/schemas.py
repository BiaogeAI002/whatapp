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
