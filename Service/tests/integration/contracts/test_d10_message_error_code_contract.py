"""D10：`MessageView.error_code` 可选可空、maxLength=80、不闭集。"""

import json
import re
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parents[3]
LOCK_PATH = SERVICE_ROOT / "contracts" / "openapi.lock.json"
HANDWRITTEN_PATH = SERVICE_ROOT.parent / "docs" / "api" / "OPENAPI-31.json"
API_CONTRACT_PATH = SERVICE_ROOT.parent / "docs" / "api" / "API-CONTRACT.md"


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


def test_markdown_message_view_documents_error_code_and_keeps_k_view_closed():
    contract = API_CONTRACT_PATH.read_text(encoding="utf-8")
    start = contract.index("T04-A 机读冻结：")
    end = contract.index("\n\n", start)
    paragraph = contract[start:end]
    fields_match = re.search(r"MessageView=\{([^}]*)\}", paragraph)
    assert fields_match is not None
    field_names = {
        field.strip().split(":", maxsplit=1)[0]
        for field in fields_match.group(1).split(",")
    }
    assert "error_code?" in field_names

    semantics_match = re.search(r"`error_code\?`([^。]+)", paragraph)
    assert semantics_match is not None
    semantics = semantics_match.group(1)
    assert "可缺省且值可为 null" in semantics
    assert "最大长度 80" in semantics
    assert "值域不闭集" in semantics
    assert "不枚举固定错误码" in semantics

    k_exclusion_match = re.search(r"K `ApiMessageView` 不得暴露([^。]+)", paragraph)
    assert k_exclusion_match is not None
    assert "`error_code`" in k_exclusion_match.group(1)
