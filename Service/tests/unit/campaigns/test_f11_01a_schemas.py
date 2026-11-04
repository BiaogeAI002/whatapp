"""F11.01-A request DTO validation without a database."""

import pytest
from pydantic import ValidationError

from app.modules.campaigns.schemas import (
    CampaignPatchRequest,
    CampaignWriteRequest,
    RecipientFilter,
    VariableBinding,
)


def _valid_payload():
    return {
        "name": "Spring campaign",
        "connection_id": "00000000-0000-4000-8000-000000000001",
        "message_template_id": "00000000-0000-4000-8000-000000000002",
        "locale": "zh-CN",
        "variable_bindings": {
            "first_name": {
                "source": "recipient.variables.first_name",
                "fallback": "customer",
            }
        },
        "recipient_filter": {
            "tags": ["vip"],
        },
    }


def test_campaign_write_rejects_unknown_fields():
    payload = _valid_payload()
    payload["scheduled_at"] = "2026-11-03T00:00:00Z"
    with pytest.raises(ValidationError):
        CampaignWriteRequest(**payload)


def test_recipient_filter_requires_one_selector():
    with pytest.raises(ValidationError):
        RecipientFilter()


def test_variable_binding_source_must_be_allowed():
    with pytest.raises(ValidationError):
        VariableBinding(source="recipient.phone_e164")


def test_patch_rejects_explicit_null():
    with pytest.raises(ValidationError):
        CampaignPatchRequest(name=None)
