"""401 未认证必拒：tenants 7 格（P 面独立 Cookie，v8 口径）。

用例对象来自扫描器 `401.missing`（main e23d7bf，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    POST /api/v1/tenants
    GET  /api/v1/tenants/{param}
    PATCH /api/v1/tenants/{param}
    GET  /api/v1/tenants/{param}/domains
    POST /api/v1/tenants/{param}/domains
    POST /api/v1/tenants/{param}/domains/{param}/verify
    GET  /api/v1/tenants/{param}/support-access-requests

判据：无 P 会话 → 401 + `AUTH_REQUIRED` + 无 `data`、`details is None`。

写法约束：
- 这 7 个 handler 的第一句都是 `p_actor(request)`（`platform_api.py:28-32`，
  缺 `PLATFORM_SESSION_COOKIE` 即 401），权限 / CSRF / If-Match 都在它之后。
- 请求体用合法形状、路径参数用合法 UUID——否则 422 会先于鉴权返回。
- URL 与方法写在调用点（f-string 只放裸变量），`status_code` 断言在用例体内。
"""

import uuid

TENANT_ID = str(uuid.uuid4())
DOMAIN_ID = str(uuid.uuid4())


def _assert_auth_body(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_create_tenant_requires_platform_session(client):
    response = client.post(
        "/api/v1/tenants",
        json={
            "code": "qa2-unauth",
            "name": "未认证租户",
            "timezone": "Asia/Shanghai",
            "plan_id": str(uuid.uuid4()),
            "admin_email": "qa2@example.com",
        },
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_get_tenant_requires_platform_session(client):
    response = client.get(f"/api/v1/tenants/{TENANT_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_patch_tenant_requires_platform_session(client):
    response = client.patch(
        f"/api/v1/tenants/{TENANT_ID}",
        json={"name": "未认证改名"},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_list_tenant_domains_requires_platform_session(client):
    response = client.get(f"/api/v1/tenants/{TENANT_ID}/domains")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_create_tenant_domain_requires_platform_session(client):
    response = client.post(
        f"/api/v1/tenants/{TENANT_ID}/domains",
        json={"host": "qa2.example.test"},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_verify_tenant_domain_requires_platform_session(client):
    response = client.post(
        f"/api/v1/tenants/{TENANT_ID}/domains/{DOMAIN_ID}/verify"
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_list_support_access_requests_requires_platform_session(client):
    response = client.get(
        f"/api/v1/tenants/{TENANT_ID}/support-access-requests"
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)
