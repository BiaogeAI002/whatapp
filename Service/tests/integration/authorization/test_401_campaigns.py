"""401 未认证必拒：campaigns 6 格（v8 口径）。

用例对象来自扫描器 `401.missing`（main b9f5e18，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    POST /api/v1/campaigns
    GET  /api/v1/campaigns/{param}
    PATCH /api/v1/campaigns/{param}
    POST /api/v1/campaigns/{param}/validate
    GET  /api/v1/campaigns/{param}/validations/{param}
    GET  /api/v1/campaigns/{param}/recipient-previews

判据：无会话 → 401 + `AUTH_REQUIRED` + 无 `data`、`details is None`。

写法约束：
- 6 个 handler 都先 `_actor(request)`（`_member_context` / 直接调用），权限、CSRF、
  If-Match、Idempotency-Key 都在它之后；缺会话时只可能是 401。
- 请求体用合法形状、路径参数用合法 UUID——否则 422 会先于鉴权返回：
  `recipient_filter` 至少给一个非空的 `contact_ids`，`variable_bindings` 可为空。
- URL 与方法写在调用点（f-string 只放裸变量），`status_code` 断言在用例体内。
"""

import uuid

CAMPAIGN_ID = str(uuid.uuid4())
VALIDATION_ID = str(uuid.uuid4())


def _assert_auth_body(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_create_campaign_requires_session(client):
    response = client.post(
        "/api/v1/campaigns",
        json={
            "name": "未认证活动",
            "connection_id": str(uuid.uuid4()),
            "message_template_id": str(uuid.uuid4()),
            "locale": "zh-CN",
            "variable_bindings": {},
            "recipient_filter": {"contact_ids": [str(uuid.uuid4())]},
        },
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_get_campaign_requires_session(client):
    response = client.get(f"/api/v1/campaigns/{CAMPAIGN_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_patch_campaign_requires_session(client):
    response = client.patch(
        f"/api/v1/campaigns/{CAMPAIGN_ID}",
        json={"name": "未认证改名"},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_validate_campaign_requires_session(client):
    response = client.post(f"/api/v1/campaigns/{CAMPAIGN_ID}/validate")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_get_validation_requires_session(client):
    response = client.get(
        f"/api/v1/campaigns/{CAMPAIGN_ID}/validations/{VALIDATION_ID}"
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_recipient_previews_requires_session(client):
    response = client.get(f"/api/v1/campaigns/{CAMPAIGN_ID}/recipient-previews")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)
