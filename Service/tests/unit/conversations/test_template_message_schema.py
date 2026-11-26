"""F06.02C 模板发送 DTO 边界与变量规范化（P0 冻结稿 §1）。"""

from uuid import uuid4

import pytest
from pydantic import TypeAdapter, ValidationError

from app.modules.conversations.outbound import _canonical_variables
from app.modules.conversations.schemas import SendMessageRequest

_adapter = TypeAdapter(SendMessageRequest)


def _payload(**overrides):
    payload = {
        "client_message_id": str(uuid4()),
        "kind": "template",
        "message_template_id": str(uuid4()),
        "locale": "zh_CN",
        "variables": {"name": "张三"},
        "purpose": "service",
        "business_basis": {"type": "inbound_reply", "id": str(uuid4())},
    }
    payload.update(overrides)
    return payload


def test_service_template_accepts_inbound_reply():
    message = _adapter.validate_python(_payload())

    assert message.kind == "template"
    assert message.variables == {"name": "张三"}


def test_marketing_template_accepts_consent_basis():
    message = _adapter.validate_python(
        _payload(
            purpose="marketing",
            business_basis={"type": "marketing_consent", "id": str(uuid4())},
        )
    )

    assert message.purpose == "marketing"


@pytest.mark.parametrize(
    ("purpose", "basis_type"),
    [("service", "marketing_consent"), ("marketing", "inbound_reply")],
)
def test_basis_must_match_purpose(purpose, basis_type):
    with pytest.raises(ValidationError):
        _adapter.validate_python(
            _payload(
                purpose=purpose,
                business_basis={"type": basis_type, "id": str(uuid4())},
            )
        )


def test_unknown_field_is_rejected():
    with pytest.raises(ValidationError):
        _adapter.validate_python(_payload(tenant="other"))


@pytest.mark.parametrize("locale", ["", " yue", "yue ", "   "])
def test_locale_must_be_exact_and_non_blank(locale):
    with pytest.raises(ValidationError):
        _adapter.validate_python(_payload(locale=locale))


def test_variable_count_is_bounded():
    with pytest.raises(ValidationError):
        _adapter.validate_python(
            _payload(variables={f"k{index}": "v" for index in range(33)})
        )


def test_variable_key_length_is_bounded():
    with pytest.raises(ValidationError):
        _adapter.validate_python(_payload(variables={"k" * 81: "v"}))


def test_variable_value_is_non_blank_and_bounded():
    with pytest.raises(ValidationError):
        _adapter.validate_python(_payload(variables={"name": "  "}))
    with pytest.raises(ValidationError):
        _adapter.validate_python(_payload(variables={"name": "v" * 1025}))


def test_canonical_payload_is_bounded():
    # 20 个 1024 字符值：单键/单值都在界内，但紧凑 JSON 超过 16 KiB。
    big = {f"k{index}": "v" * 1024 for index in range(20)}
    with pytest.raises(ValidationError):
        _adapter.validate_python(_payload(variables=big))


def test_canonical_variables_are_order_independent_and_unescaped():
    first = {"b": "二", "a": "一"}
    second = {"a": "一", "b": "二"}

    canonical = _canonical_variables(first)

    assert _canonical_variables(second) == canonical
    assert "二" in canonical and "\\u" not in canonical
    assert canonical == '{"a":"一","b":"二"}'
