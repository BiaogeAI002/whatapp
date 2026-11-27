"""403 权限不足必拒：campaigns 五格（有效会话 + 缺该 op 的权限，perm 单来源）。

403 出处：`app/modules/campaigns/api.py:37-47` 的 `_member_context` →
`_require_permission`（`identity/api.py:178-179` 抛 FORBIDDEN/403），
排在 CSRF 与 If-Match 之前。本模块 grep `status_code=403` 只此一处来源。

每格配反证：同一 path / 同一请求形状，换带该 op 权限的 actor → 2xx。
负向请求带该会话自己的正确 CSRF 与合法 If-Match，只让权限码缺失。

写法约束：URL 与方法写在调用点；status_code 断言在测试函数体内。

此处依赖用户可见文案：本文件按 `code == "FORBIDDEN"` 断言，不依赖 message。
"""

import uuid

from app.modules.campaigns.validation import process_next_campaign_validation
from tests.integration.campaigns.conftest import _seed_role
from app.modules.identity import security as sec

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "campaign-password-123"


def _headers(actor: dict, *, key: str | None = None, version: int | None = None) -> dict:
    value = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if key is not None:
        value["Idempotency-Key"] = key
    if version is not None:
        value["If-Match"] = f'"{version}"'
    return value


def _campaign_body(setup: dict) -> dict:
    return {
        "name": "403 权限样板活动",
        "connection_id": setup["connection_id"],
        "message_template_id": setup["approved_template"],
        "locale": "zh-CN",
        "variable_bindings": {
            "first_name": {
                "source": "recipient.display_name",
                "fallback": "customer",
            }
        },
        "recipient_filter": {"tags": ["vip"]},
    }


def _create_campaign(client, actor: dict, setup: dict) -> dict:
    response = client.post(
        "/api/v1/campaigns",
        json=_campaign_body(setup),
        headers=_headers(actor, key=f"campaign-403-{uuid.uuid4().hex[:12]}"),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _zero_permission_actor(db_engine, make_user, make_membership, setup: dict, seed_role) -> dict:
    """同租户 active 成员、零权限码：有效会话但缺 campaigns.* 全部门。"""
    user = make_user(password_hash=sec.hash_password(PASSWORD))
    member = make_membership(
        tenant_id=setup["tenant"]["id"],
        user_id=user["id"],
        login_name=f"campaign-denied-{uuid.uuid4().hex[:8]}",
        display_name="campaign-denied",
        status="active",
    )
    seed_role(
        db_engine,
        setup["tenant"]["id"],
        member_id=member["id"],
        codes=(),
    )
    return member


def test_list_campaigns_forbidden_without_read_permission(
    client, campaign_setup, db_engine, make_user, make_membership
):
    denied_actor = campaign_setup["switch"](
        _zero_permission_actor(db_engine, make_user, make_membership, campaign_setup, _seed_role)
    )
    denied = client.get("/api/v1/campaigns", headers=ORIGIN)
    assert denied.status_code == 403, denied.text
    payload = denied.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["details"] is None, payload

    reader = campaign_setup["switch"](campaign_setup["reader"])
    assert reader["csrf"]
    allowed = client.get("/api/v1/campaigns", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_create_campaign_forbidden_without_edit_permission(
    client, campaign_setup, db_engine, make_user, make_membership
):
    denied_actor = campaign_setup["switch"](
        _zero_permission_actor(db_engine, make_user, make_membership, campaign_setup, _seed_role)
    )
    denied = client.post(
        "/api/v1/campaigns",
        json=_campaign_body(campaign_setup),
        headers=_headers(denied_actor, key=f"campaign-403-{uuid.uuid4().hex[:12]}"),
    )
    assert denied.status_code == 403, denied.text
    payload = denied.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["details"] is None, payload

    editor = campaign_setup["switch"](campaign_setup["editor"])
    allowed = client.post(
        "/api/v1/campaigns",
        json=_campaign_body(campaign_setup),
        headers=_headers(editor, key=f"campaign-403-{uuid.uuid4().hex[:12]}"),
    )
    assert allowed.status_code == 201, allowed.text


def test_get_campaign_forbidden_without_read_permission(
    client, campaign_setup, db_engine, make_user, make_membership
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup)

    denied_actor = campaign_setup["switch"](
        _zero_permission_actor(db_engine, make_user, make_membership, campaign_setup, _seed_role)
    )
    denied = client.get(f"/api/v1/campaigns/{campaign['id']}", headers=ORIGIN)
    assert denied.status_code == 403, denied.text
    payload = denied.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["details"] is None, payload

    campaign_setup["switch"](campaign_setup["reader"])
    allowed = client.get(f"/api/v1/campaigns/{campaign['id']}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_validation_result_forbidden_without_read_permission(
    client, campaign_setup, db_engine, make_user, make_membership
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup)
    queued = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor,
            key=f"campaign-403-validate-{uuid.uuid4().hex[:12]}",
            version=campaign["version"],
        ),
    )
    assert queued.status_code == 202, queued.text
    assert process_next_campaign_validation() is True
    job = client.get(queued.json()["data"]["status_url"], headers=ORIGIN).json()["data"]
    assert job["status"] == "succeeded", job
    # 扫描器只认调用点字面 URL：把 result.url 的最后一段取出，写成字面路径。
    validation_id = job["result_resource"]["url"].rstrip("/").rsplit("/", 1)[-1]

    denied_actor = campaign_setup["switch"](
        _zero_permission_actor(db_engine, make_user, make_membership, campaign_setup, _seed_role)
    )
    denied = client.get(
        f"/api/v1/campaigns/{campaign['id']}/validations/{validation_id}",
        headers=ORIGIN,
    )
    assert denied.status_code == 403, denied.text
    payload = denied.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["details"] is None, payload

    campaign_setup["switch"](campaign_setup["reader"])
    allowed = client.get(
        f"/api/v1/campaigns/{campaign['id']}/validations/{validation_id}",
        headers=ORIGIN,
    )
    assert allowed.status_code == 200, allowed.text


def test_patch_campaign_forbidden_without_edit_permission(
    client, campaign_setup, db_engine, make_user, make_membership
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup)

    denied_actor = campaign_setup["switch"](
        _zero_permission_actor(db_engine, make_user, make_membership, campaign_setup, _seed_role)
    )
    denied = client.patch(
        f"/api/v1/campaigns/{campaign['id']}",
        json={"name": "越权改名"},
        headers=_headers(denied_actor, version=campaign["version"]),
    )
    assert denied.status_code == 403, denied.text
    payload = denied.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["details"] is None, payload

    editor = campaign_setup["switch"](campaign_setup["editor"])
    allowed = client.patch(
        f"/api/v1/campaigns/{campaign['id']}",
        json={"name": "合法改名"},
        headers=_headers(editor, version=campaign["version"]),
    )
    assert allowed.status_code == 200, allowed.text
