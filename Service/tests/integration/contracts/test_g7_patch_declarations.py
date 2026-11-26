"""G7：七份 PATCH 的「至少一项」「基础字段不得显式 null」必须同时出现在锁与手写 OpenAPI。

只锁声明层，不改运行时：空对象 / 显式 null 现在就是 422，本批只是把已有语义写进
机读契约。允许 null 的字段（`expires_at`、`category`、连接 note/name、会话布尔）
不得被误标 not-null，否则会收紧对外契约。
"""

import json
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parents[3]
LOCK_PATH = SERVICE_ROOT / "contracts" / "openapi.lock.json"
HANDWRITTEN_PATH = SERVICE_ROOT.parent / "docs" / "api" / "OPENAPI-31.json"

PATCH_SCHEMAS = (
    "PatchAnnouncementRequest",
    "PatchConnectionRequest",
    "ContentPresetPatchRequest",
    "PatchConversationRequest",
    "PatchDictionaryValueRequest",
    "PatchKeywordRuleRequest",
    "PatchQuickReplyRequest",
)

NULL_FORBIDDEN = {
    "PatchAnnouncementRequest": {"title", "body", "organization_ids", "published"},
    "ContentPresetPatchRequest": {"name", "body", "locale", "variable_keys"},
    "PatchDictionaryValueRequest": {"label", "enabled"},
    "PatchKeywordRuleRequest": {"phrase", "mode", "enabled"},
    "PatchQuickReplyRequest": {"title", "body", "enabled"},
}

# 运行时允许显式 null（或未禁止）的字段，声明层不得收紧。
NULL_ALLOWED = {
    "PatchAnnouncementRequest": {"expires_at"},
    "PatchQuickReplyRequest": {"category"},
}


def _documents() -> tuple[dict, dict]:
    return (
        json.loads(LOCK_PATH.read_text(encoding="utf-8")),
        json.loads(HANDWRITTEN_PATH.read_text(encoding="utf-8")),
    )


def test_all_patch_requests_declare_min_properties():
    for document in _documents():
        for name in PATCH_SCHEMAS:
            assert document["components"]["schemas"][name].get("minProperties") == 1, name


def test_null_forbidden_fields_are_declared():
    for document in _documents():
        for name, forbidden in NULL_FORBIDDEN.items():
            schema = document["components"]["schemas"][name]
            declared = {
                field
                for field, prop in schema["properties"].items()
                if isinstance(prop, dict) and prop.get("not") == {"type": "null"}
            }
            assert declared == forbidden, (name, declared)
            for field in NULL_ALLOWED.get(name, set()):
                assert "not" not in schema["properties"][field], (name, field)


def test_patch_requests_without_null_rules_stay_unconstrained():
    """connections/conversations 运行时只要求「至少一项」，声明层不得多标 not。"""
    for document in _documents():
        for name in ("PatchConnectionRequest", "PatchConversationRequest"):
            schema = document["components"]["schemas"][name]
            assert schema["properties"], name
            assert all(
                "not" not in prop
                for prop in schema["properties"].values()
                if isinstance(prop, dict)
            ), name
