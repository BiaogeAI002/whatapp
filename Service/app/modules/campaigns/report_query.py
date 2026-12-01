"""F11.03 活动报告派生规则。

报告计数、明细分页与 CSV 导出共用这一份状态派生与连接语义，避免三处各写一遍后
对不上账：同一活动、同一时点，`/report` 的桶计数、`/recipients` 的行状态和导出
CSV 的 `status` 必须一致。
"""

from typing import Any

from sqlalchemy import and_, case, select

from app.modules.campaigns.models import CampaignRecipient
from app.modules.conversations.models import Message

REPORT_BUCKETS = (
    "queued",
    "submitting",
    "retry_wait",
    "accepted",
    "delivered",
    "read",
    "failed",
    "unknown",
    "cancelled",
)
# message.status 落在除 queued 外的八桶时直接采用；其余（NULL/未知值）归 unknown。
REPORT_MESSAGE_STATUSES = frozenset(REPORT_BUCKETS) - {"queued"}


def recipient_status_expression() -> Any:
    """明细/计数/导出的唯一状态派生规则（API11 F11.03 段逐字实现）。"""

    return case(
        (CampaignRecipient.eligibility == "pending", "pending"),
        (CampaignRecipient.eligibility == "suppressed", "suppressed"),
        (CampaignRecipient.message_id.is_(None), "queued"),
        (Message.id.is_(None), "queued"),
        (Message.status == "queued", "queued"),
        (Message.status.in_(tuple(REPORT_MESSAGE_STATUSES)), Message.status),
        else_="unknown",
    )


def recipient_report_statement(*entities: Any) -> Any:
    """收件人行 LEFT JOIN 消息：message_id 为空或消息缺失的行都不许被丢。"""

    return (
        select(*entities)
        .select_from(CampaignRecipient)
        .outerjoin(
            Message,
            and_(
                Message.tenant_id == CampaignRecipient.tenant_id,
                Message.id == CampaignRecipient.message_id,
            ),
        )
    )


def recipient_report_view(
    recipient: CampaignRecipient,
    message: Message | None,
    status: str,
) -> dict[str, Any]:
    """一行收件人的对外字段；导出侧只从中取白名单列。"""

    if message is not None and message.error_code:
        reason_code: str | None = message.error_code
    else:
        reason_code = recipient.reason_code
    return {
        "contact_id": recipient.contact_id,
        "step": recipient.step,
        "eligibility": recipient.eligibility,
        "status": status,
        "reason_code": reason_code,
        "message_id": recipient.message_id,
        "occurred_at": message.occurred_at if message is not None else None,
        "status_updated_at": message.updated_at if message is not None else None,
    }
