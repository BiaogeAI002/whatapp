"""401 未认证必拒：developer api-key / 观测 5 格（M 面会话，v8 口径）。

用例对象来自扫描器 `401.missing`（基线 6c4a2d2，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    POST   /api/v1/api-keys/{param}/rotate
    DELETE /api/v1/api-keys/{param}
    GET    /api/v1/api-requests
    GET    /api/v1/api-usage
    POST   /api/v1/api-tests

判据：无 M 会话 Cookie → 401 + `AUTH_REQUIRED` + 无 `data`、`details is None`。

门清单（§7.4）：
- 5 个 handler 都是 `M_SESSION`（`auto_error=False`）+ 第一句 `_guard()` →
  identity `_actor()`（`identity/api.py:245`），这是目标门，也是 RED 锚点。
- rotate 的 `If-Match`/`Idempotency-Key`、api-tests 的 body 都按正向形状给，
  避免 422/400 抢在 401 前；`_require_permission`/`require_mfa_verified` 在 `_guard` 之后。
- `api-usage` 默认 `group_by=route`，负向不带 `key_id`/`actor_id`，不触发其后的 403。
"""

import uuid

KEY_ID = str(uuid.uuid4())
CONNECTION_ID = str(uuid.uuid4())


def _assert_auth_body(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_rotate_api_key_requires_session(client):
    response = client.post(
        f"/api/v1/api-keys/{KEY_ID}/rotate",
        headers={
            "If-Match": '"1"',
            "Idempotency-Key": f"qa2-unauth-{uuid.uuid4().hex}",
        },
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_revoke_api_key_requires_session(client):
    response = client.delete(f"/api/v1/api-keys/{KEY_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_list_api_requests_requires_session(client):
    response = client.get("/api/v1/api-requests")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_get_api_usage_requires_session(client):
    response = client.get("/api/v1/api-usage")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_create_api_test_requires_session(client):
    response = client.post(
        "/api/v1/api-tests",
        json={"connection_id": CONNECTION_ID, "scenario": "read_connection"},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)
