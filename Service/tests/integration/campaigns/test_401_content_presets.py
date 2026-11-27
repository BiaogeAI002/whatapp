"""401 未认证必拒：content-presets 4 格（M 面会话，v8 口径）。

用例对象来自扫描器 `401.missing`（基线 24cdae8，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    POST   /api/v1/content-presets
    GET    /api/v1/content-presets/{param}
    PATCH  /api/v1/content-presets/{param}
    DELETE /api/v1/content-presets/{param}

判据：无 M 会话 Cookie → 401 + `AUTH_REQUIRED` + 无 `data`、`details is None`。

写法约束：
- 4 个 handler 的 `dependencies=[Depends(M_SESSION)]` 是 `auto_error=False`，
  401 来自 handler 第一句 `_member_context()` → `_actor()`（`identity/api.py:245`）。
  所以请求体必须形状合法、路径参数合法 UUID——否则 FastAPI 的 422 会先于 handler 返回。
- `PATCH` 的 body 有 `minProperties: 1`，空对象 `{}` 是 422；这里带一个合法字段。
- `If-Match` 在 handler 内读取（`_member_context` 之后），不是 FastAPI 校验；仍带上正向形状。
- URL 与方法写在调用点（f-string 只放裸变量），`status_code` 断言在用例体内。
"""

import uuid

PRESET_ID = str(uuid.uuid4())


def _assert_auth_body(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_create_content_preset_requires_session(client):
    response = client.post(
        "/api/v1/content-presets",
        json={
            "name": "未认证模板",
            "body": "你好 {{name}}",
            "locale": "zh-CN",
            "variable_keys": ["name"],
        },
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_get_content_preset_requires_session(client):
    response = client.get(f"/api/v1/content-presets/{PRESET_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_patch_content_preset_requires_session(client):
    response = client.patch(
        f"/api/v1/content-presets/{PRESET_ID}",
        json={"name": "未认证改名"},
        headers={"If-Match": '"1"'},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_delete_content_preset_requires_session(client):
    response = client.delete(f"/api/v1/content-presets/{PRESET_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)
