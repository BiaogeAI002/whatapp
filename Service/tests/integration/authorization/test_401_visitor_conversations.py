"""401 未认证必拒：visitor-conversations 10 格（v8 口径）。

用例对象来自扫描器 `401.missing`（main 0bba395，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    GET  /api/v1/visitor-conversations
    GET  /api/v1/visitor-conversations/{param}
    POST /api/v1/visitor-conversations/{param}/claim
    POST /api/v1/visitor-conversations/{param}/close
    POST /api/v1/visitor-conversations/{param}/hide-before
    GET  /api/v1/visitor-conversations/{param}/messages
    POST /api/v1/visitor-conversations/{param}/messages
    POST /api/v1/visitor-conversations/{param}/read
    POST /api/v1/visitor-conversations/{param}/resolve
    POST /api/v1/visitor-conversations/{param}/transfer
    POST /api/v1/visitor-conversations/{param}/wait

判据：无会话 → 401 + `AUTH_REQUIRED` + 无 `data`、`details is None`。

写法约束：
- 这 10 个 handler 第一句都是 `_guard(...)` → `_actor(request)`（无会话即 401），
  权限 / CSRF / If-Match 都在它之后；所以缺会话时只可能是 401。
- 请求体用合法形状、路径参数用合法 UUID——否则 422 会先于鉴权返回；
  `close/resolve/wait` 的 If-Match 在 `_guard` 之后，匿名时不需要。
- URL 与方法写在调用点（f-string 只放裸变量），`status_code` 断言在用例体内。
"""

import uuid

CONVERSATION_ID = str(uuid.uuid4())


def _assert_auth_body(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_list_requires_session(client):
    response = client.get("/api/v1/visitor-conversations")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_detail_requires_session(client):
    response = client.get(f"/api/v1/visitor-conversations/{CONVERSATION_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_claim_requires_session(client):
    response = client.post(
        f"/api/v1/visitor-conversations/{CONVERSATION_ID}/claim"
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_close_requires_session(client):
    response = client.post(
        f"/api/v1/visitor-conversations/{CONVERSATION_ID}/close"
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_hide_before_requires_session(client):
    response = client.post(
        f"/api/v1/visitor-conversations/{CONVERSATION_ID}/hide-before",
        json={"message_id": str(uuid.uuid4())},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_list_messages_requires_session(client):
    response = client.get(
        f"/api/v1/visitor-conversations/{CONVERSATION_ID}/messages"
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_create_message_requires_session(client):
    response = client.post(
        f"/api/v1/visitor-conversations/{CONVERSATION_ID}/messages",
        json={
            "client_message_id": str(uuid.uuid4()),
            "text": "未认证会话不得发消息",
        },
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_mark_read_requires_session(client):
    response = client.post(
        f"/api/v1/visitor-conversations/{CONVERSATION_ID}/read",
        json={"message_id": str(uuid.uuid4())},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_resolve_requires_session(client):
    response = client.post(
        f"/api/v1/visitor-conversations/{CONVERSATION_ID}/resolve"
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_transfer_requires_session(client):
    response = client.post(
        f"/api/v1/visitor-conversations/{CONVERSATION_ID}/transfer",
        json={"membership_id": str(uuid.uuid4())},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_wait_requires_session(client):
    response = client.post(
        f"/api/v1/visitor-conversations/{CONVERSATION_ID}/wait"
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)
