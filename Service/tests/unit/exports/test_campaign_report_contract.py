"""F11.03-B 活动报告导出 DTO 与授权策略（无库）。"""

import uuid

import pytest
from pydantic import ValidationError

from app.modules.exports import schemas as sch
from app.modules.exports.policy import export_operation, required_export_permissions


def _request(**overrides):
    body = {
        "dataset": "campaign_report",
        "filters": {"campaign_id": str(uuid.uuid4())},
    }
    body.update(overrides)
    return sch.CampaignReportExportRequest.model_validate(body)


def test_default_fields_are_whitelist_and_canonical_order():
    body = _request()
    assert body.fields == list(sch.CAMPAIGN_REPORT_FIELDS)
    assert set(body.fields) == {
        "contact_display_name",
        "phone_masked",
        "step",
        "status",
        "reason_code",
        "occurred_at",
        "message_id",
    }


def test_fields_are_deduplicated_and_reordered_to_whitelist():
    body = _request(
        fields=["message_id", "status", "message_id", "contact_display_name"]
    )
    assert body.fields == ["contact_display_name", "status", "message_id"]


def test_full_phone_option_and_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        _request(include_full_phone=True)
    with pytest.raises(ValidationError):
        _request(fields=["contact_id"])
    with pytest.raises(ValidationError):
        _request(filters={"campaign_id": str(uuid.uuid4()), "unknown": True})


def test_status_filter_uses_report_enum_only():
    body = _request(
        filters={"campaign_id": str(uuid.uuid4()), "status": "delivered"}
    )
    assert body.filters.status == "delivered"
    with pytest.raises(ValidationError):
        _request(filters={"campaign_id": str(uuid.uuid4()), "status": "sent"})


def test_policy_requires_both_read_permissions_and_shared_operation_name():
    assert required_export_permissions("campaign_report") == (
        "campaigns.read",
        "contacts.read",
    )
    assert export_operation("campaign_report") == "export.create.campaign_report"
    assert sch.ExportDataset is not None
