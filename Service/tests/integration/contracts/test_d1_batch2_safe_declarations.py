"""D1 batch2-safe：结构化 validation errors 与具名 RecipientFilter 输出。

本批只改变声明层，不改运行时 payload：
- CampaignValidationView.errors 收成 CampaignValidationError，code 仍为 string；
- CampaignView.recipient_filter 从开放对象收成 RecipientFilterOutput 三键。
"""

import json
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parents[3]
LOCK_PATH = SERVICE_ROOT / "contracts" / "openapi.lock.json"
HANDWRITTEN_PATH = SERVICE_ROOT.parent / "docs" / "api" / "OPENAPI-31.json"

ERROR_FIELDS = {"code", "contact_id", "variables"}
OUTPUT_FIELDS = {"tags", "contact_ids", "import_id"}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _documents() -> tuple[dict, dict]:
    return _load(LOCK_PATH), _load(HANDWRITTEN_PATH)


def test_campaign_validation_errors_are_structured_without_enum():
    for document in _documents():
        schemas = document["components"]["schemas"]
        errors = schemas["CampaignValidationView"]["properties"]["errors"]
        assert errors == {
            "items": {"$ref": "#/components/schemas/CampaignValidationError"},
            "title": "Errors",
            "type": "array",
        }
        error = schemas["CampaignValidationError"]
        assert error.get("additionalProperties") is False
        assert set(error["required"]) == ERROR_FIELDS
        assert set(error["properties"]) == ERROR_FIELDS
        assert error["properties"]["code"]["type"] == "string"
        assert "enum" not in error["properties"]["code"]
        assert error["properties"]["contact_id"]["format"] == "uuid"
        assert error["properties"]["variables"]["items"] == {"type": "string"}


def test_campaign_view_publishes_named_recipient_filter_output():
    for document in _documents():
        schemas = document["components"]["schemas"]
        view_ref = schemas["CampaignView"]["properties"]["recipient_filter"]
        assert view_ref == {"$ref": "#/components/schemas/RecipientFilterOutput"}

        output = schemas["RecipientFilterOutput"]
        assert output.get("additionalProperties") is False
        assert set(output["properties"]) == OUTPUT_FIELDS
        assert "required" not in output
        for key in ("tags", "contact_ids"):
            assert output["properties"][key]["type"] == "array"
            assert output["properties"][key]["items"] == {"type": "string"}
        assert output["properties"]["import_id"]["anyOf"] == [
            {"type": "string"},
            {"type": "null"},
        ]


def test_write_and_patch_keep_the_input_filter_type():
    lock, handwritten = _documents()
    for document in (lock, handwritten):
        schemas = document["components"]["schemas"]
        write = schemas["CampaignWriteRequest"]["properties"]["recipient_filter"]
        assert write == {"$ref": "#/components/schemas/RecipientFilter"}
        patch = schemas["CampaignPatchRequest"]["properties"]["recipient_filter"]
        assert patch["anyOf"] == [
            {"$ref": "#/components/schemas/RecipientFilter"},
            {"type": "null"},
        ]
        assert patch["not"] == {"type": "null"}


def test_lock_no_longer_has_open_filter_output_or_input_aliases():
    lock = _load(LOCK_PATH)["components"]["schemas"]
    assert "RecipientFilter-Output" not in lock
    assert "RecipientFilter-Input" not in lock
    assert lock["RecipientFilter"]["additionalProperties"] is False
    assert "not" in lock["RecipientFilter"]
