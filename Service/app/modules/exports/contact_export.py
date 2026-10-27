"""Bounded tenant contact projection used by the export worker."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select

from app import db
from app.modules.contacts.service import mask_phone
from app.modules.conversations.models import Contact
from app.modules.exports import schemas as export_sch
from app.modules.exports.csv_export import encode_csv
from app.modules.identity.services.common import ServiceError, iso

MAX_CONTACT_EXPORT_ROWS = 10_000
MAX_CONTACT_EXPORT_BYTES = 10 * 1024 * 1024


@dataclass(frozen=True)
class ContactExportRow:
    contact_id: str
    phone: str | None
    phone_masked: str | None
    display_name: str | None
    tags: list[str]
    source: str
    suppressed: bool
    version: int
    created_at: datetime


def list_contact_export_rows(
    tenant_id: str,
    filters: export_sch.ContactsExportFilters,
    *,
    include_full_phone: bool,
) -> list[ContactExportRow]:
    # 租户边界和擦除排除不参与调用方筛选；任何导出都必须始终附加。
    conditions = [
        Contact.tenant_id == tenant_id,
        Contact.erased_at.is_(None),
    ]
    if filters.tag is not None:
        conditions.append(
            func.json_contains(Contact.tags, json.dumps(filters.tag)) == 1
        )
    if filters.source is not None:
        conditions.append(Contact.source == filters.source)
    if filters.suppressed is not None:
        conditions.append(Contact.suppressed == filters.suppressed)

    with db.session() as session:
        rows = list(
            session.execute(
                select(Contact)
                .where(*conditions)
                .order_by(Contact.created_at, Contact.id)
                .limit(MAX_CONTACT_EXPORT_ROWS + 1)
            ).scalars()
        )
    if len(rows) > MAX_CONTACT_EXPORT_ROWS:
        raise ServiceError(
            "EXPORT_ROW_LIMIT",
            "联系人超过 10000 行，请缩小导出条件",
            status_code=422,
        )
    return [
        ContactExportRow(
            contact_id=row.id,
            phone=(
                row.phone_e164
                if include_full_phone
                else mask_phone(row.phone_e164)
            ),
            phone_masked=mask_phone(row.phone_e164),
            display_name=row.display_name,
            tags=row.tags,
            source=row.source,
            suppressed=row.suppressed,
            version=row.version,
            created_at=row.created_at,
        )
        for row in rows
    ]


def _canonical_fields(fields: Sequence[str]) -> list[str]:
    selected = set(fields)
    return [
        field
        for field in export_sch.CONTACT_EXPORT_FIELDS
        if field in selected
    ]


def _row_values(row: ContactExportRow) -> dict[str, object]:
    return {
        "contact_id": row.contact_id,
        "phone": row.phone,
        "phone_masked": row.phone_masked,
        "display_name": row.display_name,
        "tags": json.dumps(
            row.tags,
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        "source": row.source,
        "suppressed": row.suppressed,
        "version": row.version,
        "created_at": iso(row.created_at),
    }


def export_contact_csv(
    rows: Sequence[ContactExportRow],
    fields: Sequence[str],
) -> bytes:
    return encode_csv(
        _canonical_fields(fields),
        (_row_values(row) for row in rows),
        max_rows=MAX_CONTACT_EXPORT_ROWS,
        max_bytes=MAX_CONTACT_EXPORT_BYTES,
        row_error="联系人超过 10000 行，请缩小导出条件",
        size_error="联系人导出超过 10 MiB，请缩小导出条件",
    )
