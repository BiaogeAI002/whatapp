"""API04 契约 DTO：工作台聚合与产品目录白名单（OPENAPI-31 DashboardView / ProductCatalogItem）。

T10 指标数据源落地前 dashboard 固定 status=partial 并带三类 SOURCE_NOT_READY；
不伪造 KPI、不用零填补（AC04.03）。目录可用性只反映后端实际接入状态，
未验证能力不得返回 supported（AC04.02，DEC04/DEC12）。
"""

from typing import Literal

from pydantic import BaseModel, Field


class DashboardSourceError(BaseModel):
    """单一数据源未就绪/失败记录；source 与 code 均为封闭枚举，新增数据源需同步契约。"""

    source: Literal["metrics", "recent_conversations", "rankings"]
    code: Literal["SOURCE_NOT_READY", "SOURCE_FAILED"]


class DashboardMetrics(BaseModel):
    """T10 前的空载荷：指标字段结构随 KPI 定义一并冻结，当前禁止预填占位数值。"""


class DashboardConversationRef(BaseModel):
    """最近会话最小引用；T10 接入时按 API06 Conversation 视图扩展白名单字段。"""

    conversation_id: str
    last_message_at: str | None = None


class DashboardRanking(BaseModel):
    dimension: str
    label: str
    value: int


class DashboardView(BaseModel):
    status: Literal["ok", "partial"]
    metrics: DashboardMetrics | None
    recent_conversations: list[DashboardConversationRef]
    rankings: list[DashboardRanking]
    errors: list[DashboardSourceError]


class ProductCatalogItem(BaseModel):
    code: str = Field(max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    name: str = Field(max_length=80)
    availability: Literal["supported", "unsupported", "unverified"]
    reason_code: (
        Literal["CAPABILITY_UNVERIFIED", "CHANNEL_UNSUPPORTED", "NOT_CONNECTED"] | None
    ) = None
