"""401 未认证必拒：privacy-requests 8 格（v8 口径）。

用例对象来自扫描器 `401.missing`（main 3e8a6b2，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    GET  /api/v1/privacy-requests
    POST /api/v1/privacy-requests
    GET  /api/v1/privacy-requests/{param}
    POST /api/v1/privacy-requests/{param}/approve
    POST /api/v1/privacy-requests/{param}/download-tickets
    GET  /api/v1/privacy-requests/{param}/erase
    GET  /api/v1/privacy-requests/{param}/export
    POST /api/v1/privacy-requests/{param}/reject

判据：无会话 → 401 + `AUTH_REQUIRED` + 无 `data`、`details is None`。

写法约束：
- 请求体用合法形状（`subject_type` / `action` 枚举、`reason` 够长）；
  路径参数用合法 UUID——否则 FastAPI 会先返回 422，走不到 `_actor`。
- 8 个 handler 都是先 `_actor(request)` 再权限 / CSRF / `If-Match`，
  所以缺会话时只可能是 401，不会先被 403 / 409 / 428 抢。
- URL 与方法写在调用点（f-string 只放裸变量），`status_code` 断言在用例体内。
"""

import uuid

ORIGIN = {"Origin": "http://testserver"}
REQUEST_ID = str(uuid.uuid4())


def _assert_auth_body(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_list_privacy_requests_requires_session(client):
    response = client.get("/api/v1/privacy-requests")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_create_privacy_request_requires_session(client):
    response = client.post(
        "/api/v1/privacy-requests",
        json={
            "subject_type": "contact",
            "subject_id": str(uuid.uuid4()),
            "action": "export",
            "reason": "未认证会话不得创建隐私请求",
        },
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_get_privacy_request_requires_session(client):
    response = client.get(f"/api/v1/privacy-requests/{REQUEST_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_approve_privacy_request_requires_session(client):
    response = client.post(f"/api/v1/privacy-requests/{REQUEST_ID}/approve")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_download_ticket_requires_session(client):
    response = client.post(
        f"/api/v1/privacy-requests/{REQUEST_ID}/download-tickets"
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_get_privacy_erase_requires_session(client):
    response = client.get(f"/api/v1/privacy-requests/{REQUEST_ID}/erase")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_get_privacy_export_requires_session(client):
    response = client.get(f"/api/v1/privacy-requests/{REQUEST_ID}/export")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_reject_privacy_request_requires_session(client):
    response = client.post(
        f"/api/v1/privacy-requests/{REQUEST_ID}/reject",
        json={"reason": "未认证会话不得拒绝隐私请求"},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)
