"""401 未认证必拒：developer 制品 2 格（M 面会话，v8 口径）。

用例对象来自扫描器 `401.missing`（基线 2b3293f，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    GET /api/v1/developer/specification
    GET /api/v1/developer/demo

判据：无 M 会话 Cookie → 401 + `AUTH_REQUIRED` + 无 `data`、`details is None`。

写法约束：
- 两个 handler 的 `dependencies=[Depends(M_SESSION)]` 是 `auto_error=False`，
  401 来自 handler 第一句 `_guard()` → identity 的 `_actor()`（`identity/api.py:245`）。
- 两个端点的响应体是文件（`Response`），401 时仍是标准错误信封。
"""


def _assert_auth_body(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_download_developer_specification_requires_session(client):
    response = client.get("/api/v1/developer/specification")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_download_developer_demo_requires_session(client):
    response = client.get("/api/v1/developer/demo")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)
