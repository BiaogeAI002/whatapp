"""401 未认证必拒：exports 2 格 + file-downloads 2 格（M 面会话，v8 口径）。

用例对象来自扫描器 `401.missing`（基线 6c4a2d2，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    GET  /api/v1/exports/{param}
    POST /api/v1/exports/{param}/download-tickets
    GET  /api/v1/file-downloads/{param}
    HEAD /api/v1/file-downloads/{param}

判据：无 M 会话 Cookie → 401 + `AUTH_REQUIRED` + 无 `data`、`details is None`。

门清单（§7.4）：
- 四道都是 `M_SESSION`（`auto_error=False`）+ handler 第一句取会话：
  exports 走 `_guard()`、file-downloads 走 `_download_private_file()` 的 `_actor()`，
  最终都落到 identity `_actor()`（`identity/api.py:245`），这是目标门与 RED 锚点。
- exports 的 `{id}` 是 UUID、file-downloads 的 `{ticket}` 是不透明串；两者都按正向形状给。
- 四道之后才是权限/CSRF/ticket 校验；无 Cookie 时到不了，构造上不需要额外绕门。
"""

import uuid

EXPORT_ID = str(uuid.uuid4())
TICKET = f"qa2-unauth-ticket-{uuid.uuid4().hex}"


def _assert_auth_body(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_get_export_requires_session(client):
    response = client.get(f"/api/v1/exports/{EXPORT_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_create_export_download_ticket_requires_session(client):
    response = client.post(f"/api/v1/exports/{EXPORT_ID}/download-tickets")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_download_private_file_requires_session(client):
    response = client.get(f"/api/v1/file-downloads/{TICKET}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_head_private_file_requires_session(client):
    response = client.head(f"/api/v1/file-downloads/{TICKET}")
    assert response.status_code == 401, response.text
    # HEAD 按 HTTP 语义无实体：只能断「401 + 空体」。这比信封断言弱一层
    # （拿不到 code/message），但它是该端点能给出的全部可观测信号，故单独写明。
    assert response.content == b"", response.content
