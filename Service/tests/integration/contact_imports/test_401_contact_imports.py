"""401 未认证必拒：contact-imports 5 格（M 面会话，v8 口径）。

用例对象来自扫描器 `401.missing`（基线 24cdae8，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    GET   /api/v1/contact-imports/files/{param}/columns
    GET   /api/v1/contact-imports/{param}
    GET   /api/v1/contact-imports/{param}/rows
    PATCH /api/v1/contact-imports/{param}/row-resolutions
    POST  /api/v1/contact-imports/{param}/confirm

判据：无 M 会话 Cookie → 401 + `AUTH_REQUIRED` + 无 `data`、`details is None`。

写法约束：
- 5 个 handler 的 `dependencies=[Depends(M_SESSION)]` 是 `auto_error=False`，
  401 来自 handler 第一句 `_guard()` / `_file_guard()` → `_actor()`（`identity/api.py:245`）。
  所以请求体必须形状合法、路径参数合法 UUID——否则 FastAPI 的 422，
  或 `list_contact_import_rows` 体内先于 `_guard` 的 `disposition` 400，会抢先返回。
- `If-Match` / `Idempotency-Key` 在 handler 内读取（`_guard` 之后），不是 FastAPI 校验；
  仍按正向形状带上，确保负向只落「未认证」这一道门。
- URL 与方法写在调用点（f-string 只放裸变量），`status_code` 断言在用例体内。
"""

import uuid

FILE_ID = str(uuid.uuid4())
IMPORT_ID = str(uuid.uuid4())
ROW_ID = str(uuid.uuid4())
HEX64 = "a" * 64


def _assert_auth_body(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_inspect_import_file_columns_requires_session(client):
    response = client.get(f"/api/v1/contact-imports/files/{FILE_ID}/columns")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_get_contact_import_requires_session(client):
    response = client.get(f"/api/v1/contact-imports/{IMPORT_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_list_contact_import_rows_requires_session(client):
    response = client.get(f"/api/v1/contact-imports/{IMPORT_ID}/rows")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_resolve_contact_import_rows_requires_session(client):
    response = client.patch(
        f"/api/v1/contact-imports/{IMPORT_ID}/row-resolutions",
        json={
            "choices": [
                {"normalized_contact_ref": HEX64, "row_id": ROW_ID},
            ],
        },
        headers={"If-Match": '"1"'},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_confirm_contact_import_requires_session(client):
    response = client.post(
        f"/api/v1/contact-imports/{IMPORT_ID}/confirm",
        json={"source_hash": HEX64, "config_hash": HEX64},
        headers={
            "If-Match": '"1"',
            "Idempotency-Key": f"qa2-unauth-{uuid.uuid4().hex}",
        },
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)
