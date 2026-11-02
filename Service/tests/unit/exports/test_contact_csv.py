"""Pure F10.03-A contact CSV formatting."""

import csv
import io
from datetime import datetime

import pytest

from app.modules.exports.contact_export import (
    ContactExportRow,
    export_contact_csv,
)
from app.modules.identity.services.common import ServiceError


def test_contact_csv_masks_or_reveals_phone_and_protects_formulas():
    rows = [
        ContactExportRow(
            contact_id="11111111-1111-4111-8111-111111111111",
            phone="+8613800138000",
            phone_masked="+86****8000",
            display_name="=SUM(1,1)",
            tags=["vip", "=unsafe"],
            source="manual",
            suppressed=False,
            version=2,
            created_at=datetime(2026, 10, 26, 12, 0, 0),
        )
    ]
    content = export_contact_csv(
        rows,
        [
            "contact_id",
            "phone",
            "phone_masked",
            "display_name",
            "tags",
            "source",
            "suppressed",
            "version",
            "created_at",
        ],
    )
    decoded = content.decode("utf-8-sig")
    parsed = next(csv.DictReader(io.StringIO(decoded)))
    assert "'+8613800138000" in decoded
    assert "'+86****8000" in decoded
    assert "'=SUM(1,1)" in decoded
    assert parsed["tags"] == '["vip","=unsafe"]'
    assert "2026-10-26T12:00:00" in decoded


def test_contact_csv_rejects_rows_over_configured_limit(monkeypatch):
    from app.modules.exports import contact_export

    monkeypatch.setattr(contact_export, "MAX_CONTACT_EXPORT_ROWS", 1)
    rows = [
        ContactExportRow(
            contact_id=f"contact-{index}",
            phone=None,
            phone_masked=None,
            display_name=None,
            tags=[],
            source="manual",
            suppressed=False,
            version=1,
            created_at=datetime(2026, 10, 26, 12, 0, 0),
        )
        for index in range(2)
    ]

    with pytest.raises(ServiceError) as exc:
        export_contact_csv(rows, ["contact_id"])

    assert exc.value.code == "EXPORT_ROW_LIMIT"
