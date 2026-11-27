"""401 未认证必拒：workspace 2 格（M 会话，v8 口径）。

用例对象来自扫描器 `401.missing`（基线 2b3293f，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    GET /api/v1/dashboard
    GET /api/v1/products

判据：无 M 会话 Cookie → 401 + `AUTH_REQUIRED` + 无 `data`、`details is None`。

写法约束：
- 这两个 handler 没有 `dependencies=[Depends(M_SESSION)]`，401 来自 handler 第一句
  `_actor(request)`（`workspace/api.py:25-29`，模块自己的同口径实现；缺 Cookie 即 401）。
  因此 RED 的锚点在 workspace 自己的抛点，不在 `identity/api.py`。
- 无请求体与路径参数，负向不需要绕门；`tenant.read` 的 403 在 `_actor` 之后。
"""


def _assert_auth_body(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_dashboard_requires_session(client):
    response = client.get("/api/v1/dashboard")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_products_require_session(client):
    response = client.get("/api/v1/products")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)
