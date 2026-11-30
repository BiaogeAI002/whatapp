"""F17.01-A quota read snapshot DTO."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class QuotaView(BaseModel):
    """本租户当前周期配额快照；只含计数，不含金额/账单/预留明细。"""

    model_config = ConfigDict(extra="forbid")

    metric: Literal["messages"]
    period_start: str
    configured: bool
    limit: int | None
    reserved: int
    consumed: int
    remaining: int | None
