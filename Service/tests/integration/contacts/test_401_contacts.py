"""401 未认证必拒：contacts 6 格（M 面会话，v8 口径）。

用例对象来自扫描器 `401.missing`（基线 24cdae8，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    POST /api/v1/contacts
    GET  /api/v1/contacts/{param}
    PATCH /api/v1/contacts/{param}
    GET  /api/v1/contacts/{param}/consents
    POST /api/v1/contacts/{param}/consents
    POST /api/v1/contacts/{param}/opt-out

判据：无 M 会话 Cookie → 401 + `AUTH_REQUIRED` + 无 `data`、`details is None`。

写法约束：
- 这 6 个 handler 的 `dependencies=[Depends(M_SESSION)]` 是 `auto_error=False`，
  缺 Cookie 不抛；401 来自 handler 第一句 `_guard()` → `_actor()`（`identity/api.py:245`）。
  因此请求体必须形状合法、路径参数合法 UUID——否则 FastAPI 的 422 会先于 handler 返回。
- URL 与方法写在调用点（f-string 只放裸变量），`status_code` 断言在用例体内。
"""

import uuid

CONTACT_ID = str(uuid.uuid4())
OCCURRED_AT = "2026-11-27T18:00:00"


def _assert_auth_body(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_create_contact_requires_session(client):
    response = client.post(
        "/api/v1/contacts",
        json={
            "phone": "+8613800138009",
            "default_region": "CN",
            "display_name": "未认证联系人",
            "source": "manual",
            "tags": ["lead"],
        },
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_get_contact_requires_session(client):
    response = client.get(f"/api/v1/contacts/{CONTACT_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_patch_contact_requires_session(client):
    response = client.patch(
        f"/api/v1/contacts/{CONTACT_ID}",
        json={"display_name": "未认证改名"},
        headers={"If-Match": '"1"'},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_list_contact_consents_requires_session(client):
    response = client.get(f"/api/v1/contacts/{CONTACT_ID}/consents")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_create_contact_consent_requires_session(client):
    response = client.post(
        f"/api/v1/contacts/{CONTACT_ID}/consents",
        json={
            "channel": "whatsapp",
            "purpose": "service",
            "action": "grant",
            "source": "signed_form",
            "evidence_ref": "evidence-unauth",
            "policy_version": "v1",
            "occurred_at": OCCURRED_AT,
        },
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_contact_opt_out_requires_session(client):
    response = client.post(
        f"/api/v1/contacts/{CONTACT_ID}/opt-out",
        json={"channel": "whatsapp", "reason": "未认证退订"},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)
