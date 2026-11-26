"""D1 声明层：运行时语义必须同时出现在锁与手写 OpenAPI。

本批只验证“契约说了运行时已经在做的事”，不改变运行时行为：
- VariableBinding.source 的三选一形态；
- recipient_filter 至少一个非空选择器、tag 1–40 字符；
- CampaignPatchRequest 至少一项、基础字段不得显式 null、预设字段成对。
"""

import json
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parents[3]
LOCK_PATH = SERVICE_ROOT / "contracts" / "openapi.lock.json"
HANDWRITTEN_PATH = SERVICE_ROOT.parent / "docs" / "api" / "OPENAPI-31.json"

SOURCE_PATTERN = (
    r"^(recipient\.display_name|recipient\.phone_masked|"
    r"recipient\.variables\.[a-z][a-z0-9_]{0,31})$"
)

PRESET_PAIR = {
    "content_preset_id": ["content_preset_version"],
    "content_preset_version": ["content_preset_id"],
}

BASE_PATCH_FIELDS = (
    "name",
    "connection_id",
    "message_template_id",
    "locale",
    "variable_bindings",
    "recipient_filter",
)


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_variable_binding_source_publishes_runtime_pattern():
    for document in (_load(LOCK_PATH), _load(HANDWRITTEN_PATH)):
        source = document["components"]["schemas"]["VariableBinding"]["properties"]["source"]
        assert source.get("pattern") == SOURCE_PATTERN


def test_recipient_filter_publishes_selector_and_tag_bounds():
    expected_not = {
        "properties": {
            "tags": {"maxItems": 0},
            "contact_ids": {"maxItems": 0},
            "import_id": {"type": "null"},
        }
    }
    lock = _load(LOCK_PATH)["components"]["schemas"]["RecipientFilter"]
    handwritten = _load(HANDWRITTEN_PATH)["components"]["schemas"]["RecipientFilter"]
    for schema in (lock, handwritten):
        assert schema.get("not") == expected_not
        tag_items = schema["properties"]["tags"]["items"]
        assert tag_items["minLength"] == 1
        assert tag_items["maxLength"] == 40


def test_campaign_patch_requires_one_field_and_rejects_null_basics():
    for document in (_load(LOCK_PATH), _load(HANDWRITTEN_PATH)):
        patch = document["components"]["schemas"]["CampaignPatchRequest"]
        assert patch.get("minProperties") == 1
        # 与 require_change 的“预设字段成对变更”同源：声明层只描述，不改运行时。
        assert patch.get("dependentRequired") == PRESET_PAIR
        for field in BASE_PATCH_FIELDS:
            assert patch["properties"][field].get("not") == {"type": "null"}
