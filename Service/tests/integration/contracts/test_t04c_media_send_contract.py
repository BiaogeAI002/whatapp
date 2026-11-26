"""T04-C T3：媒体发送请求 oneOf、四个媒体错误码、MessageView 零变更。"""

import json
from pathlib import Path

from app.core import errors

SERVICE_ROOT = Path(__file__).resolve().parents[3]
LOCK_PATH = SERVICE_ROOT / "contracts" / "openapi.lock.json"

MEDIA_CODES = {
    "MEDIA_FILE_NOT_READY": 409,
    "MEDIA_TYPE_UNSUPPORTED": 422,
    "MEDIA_TOO_LARGE": 422,
    "PROVIDER_CAPABILITY_UNSUPPORTED": 409,
}
MESSAGE_VIEW_FIELDS = {
    "id",
    "conversation_id",
    "connection_id",
    "direction",
    "kind",
    "body",
    "caption",
    "file_id",
    "external_message_id",
    "message_template_id",
    "template_version",
    "locale",
    "occurred_at",
    "status",
    "error_code",
    "version",
    "reconciliation_required",
    "attachment",
}


def _lock() -> dict:
    return json.loads(LOCK_PATH.read_text(encoding="utf-8"))


def _send_operation() -> dict:
    paths = _lock()["paths"]
    matches = [
        operations["post"]
        for path, operations in paths.items()
        if path.endswith("/conversations/{id}/messages") and "post" in operations
    ]
    assert len(matches) == 1, len(matches)
    return matches[0]


def _resolve(schema: dict) -> dict:
    """把 `{"$ref": ...}` 解到 components.schemas。"""
    lock = _lock()
    while "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        schema = lock["components"]["schemas"][name]
    return schema


def test_media_request_schema_shape():
    body = _send_operation()["requestBody"]["content"]["application/json"]["schema"]
    media_variant = None
    for candidate in body.get("oneOf", []):
        resolved = _resolve(candidate)
        if resolved.get("properties", {}).get("kind", {}).get("const") == "media":
            media_variant = resolved
    assert media_variant is not None, body
    assert body.get("discriminator", {}).get("propertyName") == "kind"

    assert set(media_variant["required"]) == {
        "client_message_id",
        "kind",
        "file_id",
        "purpose",
        "business_basis",
    }
    assert media_variant.get("additionalProperties") is False
    caption = media_variant["properties"]["caption"]
    assert {option.get("type") for option in caption["anyOf"]} == {"string", "null"}
    string_branch = next(
        option for option in caption["anyOf"] if option.get("type") == "string"
    )
    assert string_branch["minLength"] == 1
    assert string_branch["maxLength"] == 1024
    # 媒体不带 text/body/filename/mime/size：这些从 File 读。
    assert not {
        "text",
        "body",
        "filename",
        "mime",
        "size_bytes",
    } & set(media_variant["properties"])


def test_media_error_codes_declared():
    for code, expected_status in MEDIA_CODES.items():
        assert hasattr(errors, code), code
        assert getattr(errors, code) == code
        # 四个业务码复用既有状态映射，不新增 4xx 状态语义。
        assert errors.STATUS_CODE_MAP[expected_status] in {
            errors.STATE_CONFLICT,
            errors.VALIDATION_FAILED,
        }
    responses = _send_operation()["responses"]
    assert "409" in responses and "422" in responses
    assert errors.RESOURCE_NOT_FOUND == "RESOURCE_NOT_FOUND"


def test_message_view_fields_are_pinned():
    view = _lock()["components"]["schemas"]["MessageView"]
    assert set(view["properties"]) == MESSAGE_VIEW_FIELDS
