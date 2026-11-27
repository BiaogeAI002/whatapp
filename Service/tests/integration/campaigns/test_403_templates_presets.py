"""403 权限不足必拒：message-templates 两格 + content-presets 一格（perm 单来源）。

403 出处：
- message-templates：`app/modules/message_templates/api.py:37-47` 的 `_member_context`
  → `_require_permission(actor, permission)`（`identity/api.py:178-179` 抛 FORBIDDEN/403）。
- content-presets：`app/modules/content_presets/api.py:32-41` 的 `_member_context`
  → `_require_permission(actor, "campaigns.edit")`，同一行也是该模块唯一 403 来源。
反证：同 path、同请求形状，换带权 actor → 200 / 201。
负向请求带该会话自己的正确 CSRF，只让权限码缺失。

写法约束：URL 与方法写在调用点；status_code 断言在测试函数体内。

此处依赖用户可见文案：本文件只断言 `code == "FORBIDDEN"`，不依赖 message。
"""

import uuid

from app.modules.identity import security as sec
from tests.integration.campaigns.conftest import _seed_role

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "campaign-password-123"


def _headers(actor: dict, *, key: str | None = None) -> dict:
    value = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if key is not None:
        value["Idempotency-Key"] = key
    return value


def _zero_permission_actor(db_engine, make_user, make_membership, setup: dict) -> dict:
    user = make_user(password_hash=sec.hash_password(PASSWORD))
    member = make_membership(
        tenant_id=setup["tenant"]["id"],
        user_id=user["id"],
        login_name=f"tm-denied-{uuid.uuid4().hex[:8]}",
        display_name="tm-denied",
        status="active",
    )
    _seed_role(db_engine, setup["tenant"]["id"], member_id=member["id"], codes=())
    return member


def test_list_message_templates_forbidden_without_read_permission(
    client, campaign_setup, db_engine, make_user, make_membership
):
    denied_actor = campaign_setup["switch"](
        _zero_permission_actor(db_engine, make_user, make_membership, campaign_setup)
    )
    denied = client.get("/api/v1/message-templates", headers=ORIGIN)
    assert denied.status_code == 403, denied.text
    payload = denied.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["details"] is None, payload

    campaign_setup["switch"](campaign_setup["editor"])
    allowed = client.get("/api/v1/message-templates", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_message_template_detail_forbidden_without_read_permission(
    client, campaign_setup, db_engine, make_user, make_membership
):
    template_id = campaign_setup["approved_template"]
    denied_actor = campaign_setup["switch"](
        _zero_permission_actor(db_engine, make_user, make_membership, campaign_setup)
    )
    denied = client.get(f"/api/v1/message-templates/{template_id}", headers=ORIGIN)
    assert denied.status_code == 403, denied.text
    payload = denied.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["details"] is None, payload

    campaign_setup["switch"](campaign_setup["editor"])
    allowed = client.get(f"/api/v1/message-templates/{template_id}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_content_preset_detail_forbidden_without_edit_permission(
    client, campaign_setup, db_engine, make_user, make_membership
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    created = client.post(
        "/api/v1/content-presets",
        json={
            "name": "403 样板预设",
            "body": "你好 {{name}}",
            "locale": "zh-CN",
            "variable_keys": ["name"],
        },
        headers=_headers(editor),
    )
    assert created.status_code == 201, created.text
    preset_id = created.json()["data"]["id"]

    denied_actor = campaign_setup["switch"](
        _zero_permission_actor(db_engine, make_user, make_membership, campaign_setup)
    )
    denied = client.get(f"/api/v1/content-presets/{preset_id}", headers=ORIGIN)
    assert denied.status_code == 403, denied.text
    payload = denied.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["details"] is None, payload

    campaign_setup["switch"](campaign_setup["editor"])
    allowed = client.get(f"/api/v1/content-presets/{preset_id}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text
