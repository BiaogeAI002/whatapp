"""401 未认证必拒：settings（v8 口径，方法逐条对 lock）。

用例表来自扫描器 `401.missing`（main 03110e7，脚本 sha256 0512cacad5…）：
   GET  /settings/{param}
   PUT  /settings/{param}/{param}
   GET  /settings/{param}/revisions
   GET  /settings/{param}/revisions/{param}
   POST /settings/{param}/validate
   POST /settings/{param}/activate
   POST /settings/branding/defaults
   POST /settings/{param}/rollback

判据：401 + `AUTH_REQUIRED` + 无 `data`、`details is None`。
namespace 用合法的 `branding`、`candidate_version` 给合法整数、请求体保持合法形状——
形状非法会先返回 422，走不到 `_actor`（鉴权在 handler 内）。
响应先赋值给变量、`status_code` 断言写在用例体内（扫描器按数据流绑定）。
"""

NAMESPACE = "branding"


def _assert_auth_error_body(response, method: str, path: str) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", (method, path, payload)
    assert "data" not in payload, (method, path, payload)
    assert payload["error"]["details"] is None, (method, path, payload)


def test_get_namespace_requires_session(client):
    path = f"/api/v1/settings/{NAMESPACE}"
    response = client.get(path)
    assert response.status_code == 401, ("GET", path, response.text)
    _assert_auth_error_body(response, "GET", path)


def test_put_key_requires_session(client):
    path = f"/api/v1/settings/{NAMESPACE}/title"
    response = client.put(path, json={"value": "未认证写入"})
    assert response.status_code == 401, ("PUT", path, response.text)
    _assert_auth_error_body(response, "PUT", path)


def test_list_revisions_requires_session(client):
    path = f"/api/v1/settings/{NAMESPACE}/revisions"
    response = client.get(path)
    assert response.status_code == 401, ("GET", path, response.text)
    _assert_auth_error_body(response, "GET", path)


def test_get_revision_requires_session(client):
    path = f"/api/v1/settings/{NAMESPACE}/revisions/1"
    response = client.get(path)
    assert response.status_code == 401, ("GET", path, response.text)
    _assert_auth_error_body(response, "GET", path)


def test_validate_requires_session(client):
    path = f"/api/v1/settings/{NAMESPACE}/validate"
    response = client.post(path, json={"candidate_version": 1})
    assert response.status_code == 401, ("POST", path, response.text)
    _assert_auth_error_body(response, "POST", path)


def test_activate_requires_session(client):
    path = f"/api/v1/settings/{NAMESPACE}/activate"
    response = client.post(path, json={"candidate_version": 1})
    assert response.status_code == 401, ("POST", path, response.text)
    _assert_auth_error_body(response, "POST", path)


def test_restore_branding_defaults_requires_session(client):
    path = "/api/v1/settings/branding/defaults"
    response = client.post(path)
    assert response.status_code == 401, ("POST", path, response.text)
    _assert_auth_error_body(response, "POST", path)


def test_rollback_requires_session(client):
    path = f"/api/v1/settings/{NAMESPACE}/rollback"
    response = client.post(path, json={"target_version": 1})
    assert response.status_code == 401, ("POST", path, response.text)
    _assert_auth_error_body(response, "POST", path)
