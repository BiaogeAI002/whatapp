"""401 未认证必拒：auth 会话/切租户/步进验证 3 格（v8 口径）。

用例对象来自扫描器 `401.missing`（基线 2b3293f，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    GET  /api/v1/auth/sessions
    POST /api/v1/auth/switch-tenant
    POST /api/v1/auth/mfa/step-up

判据：无 M 会话 Cookie → 401 + `AUTH_REQUIRED` + 无 `data`、`details is None`。

门清单（按 7.4：负向必须绕开目标门之外的门）：
- 三道都是 `M_SESSION`（`auto_error=False`）+ handler 第一句 `_actor(request)` →
  `identity/api.py:245`，这是目标门，也是 RED 锚点。
- `switch-tenant` / `mfa/step-up` 在 `_actor` 之后还有 Origin/CSRF 双守卫；无 Cookie
  时到不了那道门，但请求体仍按正向形状给（`tenant_code`、`code`），避免 422 抢在 401 前。
- `GET /auth/sessions` 只读、不校验 CSRF，无请求体。
"""


def _assert_auth_body(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_list_auth_sessions_requires_session(client):
    response = client.get("/api/v1/auth/sessions")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_switch_tenant_requires_session(client):
    response = client.post(
        "/api/v1/auth/switch-tenant",
        json={"tenant_code": "qa2-unauth"},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_mfa_step_up_requires_session(client):
    response = client.post(
        "/api/v1/auth/mfa/step-up",
        json={"code": "123456"},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)
