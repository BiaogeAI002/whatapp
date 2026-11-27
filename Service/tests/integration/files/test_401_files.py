"""401 未认证必拒：files 5 格（M 面会话，v8 口径）。

用例对象来自扫描器 `401.missing`（基线 24cdae8，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    GET    /api/v1/files
    GET    /api/v1/files/{param}
    DELETE /api/v1/files/{param}
    POST   /api/v1/files/{param}/complete
    POST   /api/v1/files/{param}/download-tickets

判据：无 M 会话 Cookie → 401 + `AUTH_REQUIRED` + 无 `data`、`details is None`。

写法约束：
- 5 个 handler 的 `dependencies=[Depends(M_SESSION)]` 是 `auto_error=False`，
  401 来自 handler 第一句 `_guard()` → `_actor()`（`identity/api.py:245`）。
  所以请求体必须形状合法、路径参数合法 UUID——否则 FastAPI 的 422 会先于 handler 返回。
- `If-Match` / `Idempotency-Key` 在 handler 内读取（`_guard` 之后），不是 FastAPI 校验；
  仍按正向形状带上，确保负向只落「未认证」这一道门。
- URL 与方法写在调用点（f-string 只放裸变量），`status_code` 断言在用例体内。
"""

import uuid

FILE_ID = str(uuid.uuid4())
HEX64 = "b" * 64


def _assert_auth_body(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_list_files_requires_session(client):
    response = client.get("/api/v1/files")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_get_file_requires_session(client):
    response = client.get(f"/api/v1/files/{FILE_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_delete_file_requires_session(client):
    response = client.delete(
        f"/api/v1/files/{FILE_ID}",
        headers={
            "If-Match": '"1"',
            "Idempotency-Key": f"qa2-unauth-{uuid.uuid4().hex}",
        },
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_complete_file_requires_session(client):
    response = client.post(
        f"/api/v1/files/{FILE_ID}/complete",
        json={"sha256": HEX64},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_create_file_download_ticket_requires_session(client):
    response = client.post(f"/api/v1/files/{FILE_ID}/download-tickets")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)
