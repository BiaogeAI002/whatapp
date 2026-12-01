"""F11.03-B 活动报告 CSV 行集。

行状态、原因码和发生时间全部走 `campaigns.report_query`，与
`GET /campaigns/{id}/report`、`/recipients` 共用同一份 SQL 派生；本模块只负责
补联系人展示字段、白名单投影和有界编码。已擦除联系人的行保留，但展示字段为空。
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, func
from sqlalchemy.orm import Session

from app import db
from app.modules.campaigns import report_query
from app.modules.campaigns.models import CampaignRecipient
from app.modules.contacts.service import mask_phone
from app.modules.conversations.models import Contact, Message
from app.modules.exports import schemas as sch
from app.modules.exports.csv_export import encode_csv
from app.modules.identity.services.common import ServiceError, iso

MAX_CAMPAIGN_REPORT_ROWS = 10_000
MAX_CAMPAIGN_REPORT_BYTES = 10 * 1024 * 1024


@dataclass(frozen=True)
class CampaignReportRow:
    contact_display_name: str | None
    phone_masked: str | None
    step: int
    status: str
    reason_code: str | None
    occurred_at: datetime | None
    message_id: str | None


def _row_conditions(tenant_id: str, filters: sch.CampaignReportFilters) -> list:
    conditions = [
        CampaignRecipient.tenant_id == tenant_id,
        CampaignRecipient.campaign_id == str(filters.campaign_id),
    ]
    if filters.status is not None:
        conditions.append(
            report_query.recipient_status_expression() == filters.status
        )
    return conditions


def count_campaign_report_rows(
    tenant_id: str,
    filters: sch.CampaignReportFilters,
    *,
    session: Session | None = None,
) -> int:
    """创建时预检用；与导出共用同一派生，避免预检放行后生成才发现超限。"""

    if session is None:
        with db.session() as own_session:
            return count_campaign_report_rows(tenant_id, filters, session=own_session)
    return int(
        session.execute(
            report_query.recipient_report_statement(func.count())
            .where(*_row_conditions(tenant_id, filters))
        ).scalar_one()
    )


def list_campaign_report_rows(
    tenant_id: str,
    filters: sch.CampaignReportFilters,
) -> list[CampaignReportRow]:
    bucket = report_query.recipient_status_expression()
    statement = (
        report_query.recipient_report_statement(
            CampaignRecipient,
            Message,
            bucket,
        )
        .add_columns(Contact.display_name, Contact.phone_e164, Contact.erased_at)
        .outerjoin(
            Contact,
            and_(
                Contact.tenant_id == CampaignRecipient.tenant_id,
                Contact.id == CampaignRecipient.contact_id,
            ),
        )
        .where(*_row_conditions(tenant_id, filters))
        .order_by(CampaignRecipient.contact_id, CampaignRecipient.step)
        # 多取一行只用于判定越限，绝不截断输出。
        .limit(MAX_CAMPAIGN_REPORT_ROWS + 1)
    )
    with db.session() as session:
        records = session.execute(statement).all()
    if len(records) > MAX_CAMPAIGN_REPORT_ROWS:
        raise ServiceError(
            "EXPORT_ROW_LIMIT",
            "活动报告超过 10000 行，请缩窄状态或活动范围",
            status_code=422,
        )
    rows: list[CampaignReportRow] = []
    for recipient, message, status, display_name, phone, erased_at in records:
        view = report_query.recipient_report_view(
            recipient,
            message,
            str(status),
        )
        if erased_at is not None:
            # 擦除语义优先于派生字段：不因历史数据未清空而漏出姓名或号码。
            display_name = None
            phone = None
        rows.append(
            CampaignReportRow(
                contact_display_name=display_name,
                phone_masked=mask_phone(phone),
                step=int(view["step"]),
                status=str(view["status"]),
                reason_code=view["reason_code"],
                occurred_at=view["occurred_at"],
                message_id=view["message_id"],
            )
        )
    return rows


def _canonical_fields(fields: Sequence[str]) -> list[str]:
    selected = set(fields)
    return [
        field
        for field in sch.CAMPAIGN_REPORT_FIELDS
        if field in selected
    ]


def _row_values(row: CampaignReportRow) -> dict[str, object]:
    return {
        "contact_display_name": row.contact_display_name,
        "phone_masked": row.phone_masked,
        "step": row.step,
        "status": row.status,
        "reason_code": row.reason_code,
        "occurred_at": iso(row.occurred_at) if row.occurred_at is not None else None,
        "message_id": row.message_id,
    }


def export_campaign_report_csv(
    rows: Sequence[CampaignReportRow],
    fields: Sequence[str],
) -> bytes:
    return encode_csv(
        _canonical_fields(fields),
        (_row_values(row) for row in rows),
        max_rows=MAX_CAMPAIGN_REPORT_ROWS,
        max_bytes=MAX_CAMPAIGN_REPORT_BYTES,
        row_error="活动报告超过 10000 行，请缩窄状态或活动范围",
        size_error="活动报告导出超过 10 MiB，请缩窄状态或活动范围",
    )
