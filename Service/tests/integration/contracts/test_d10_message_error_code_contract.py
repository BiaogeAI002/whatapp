"""D10：`MessageView.error_code` 可选可空、maxLength=80、不闭集。"""

import json
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parents[3]
LOCK_PATH = SERVICE_ROOT / "contracts" / "openapi.lock.json"
HANDWRITTEN_PATH = SERVICE_ROOT.parent / "docs" / "api" / "OPENAPI-31.json"


def _lock() -> dict:
    return json.loads(LOCK_PATH.read_text(encoding="utf-8"))


def _handwritten() -> dict:
    return json.loads(HANDWRITTEN_PATH.read_text(encoding="utf-8"))


def _branches(prop: dict) -> list[dict]:
    """兼容两种 3.1 表达：`anyOf: [{type: string}, {type: null}]` 或 `type: [...]`。"""

    if "anyOf" in prop:
        return prop["anyOf"]
    assert isinstance(prop.get("type"), list), prop
    common = {key: value for key, value in prop.items() if key != "type"}
    return [{"type": kind, **common} for kind in prop["type"]]


def _assert_optional_string_80(prop: dict) -> None:
    branches = _branches(prop)
    assert {branch.get("type") for branch in branches} == {"string", "null"}
    string_branch = next(b for b in branches if b.get("type") == "string")
    assert string_branch["maxLength"] == 80
    # 值域含 provider 透传码与既有 snake_case 业务码，不做闭集。
    for branch in branches:
        assert "enum" not in branch


def test_lock_message_view_exposes_optional_error_code():
    view = _lock()["components"]["schemas"]["MessageView"]
    assert "error_code" in view["properties"]
    assert "error_code" not in view["required"]
    _assert_optional_string_80(view["properties"]["error_code"])


def test_handwritten_message_view_matches_lock_field():
    view = _handwritten()["components"]["schemas"]["MessageView"]
    assert "error_code" in view["properties"]
    assert "error_code" not in view["required"]
    _assert_optional_string_80(view["properties"]["error_code"])
