"""401 未认证必拒：扫描器余下 12 格（M/P/S 三面会话，v8 口径）。

用例对象来自扫描器 `401.missing`（基线 main 64c17557；脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

M 面（identity ``_actor``，``identity/api.py:245``）9 格：
    PUT    /api/v1/file-uploads/{token}
    GET    /api/v1/message-attachments
    POST   /api/v1/message-templates/sync
    GET    /api/v1/message-templates/{id}
    POST   /api/v1/messages/{id}/attachment-tickets
    GET    /api/v1/notification-logs/{id}
    POST   /api/v1/notification-logs/{id}/retry
    DELETE /api/v1/support-access-grants/{id}
    GET    /api/v1/members/invitations/{id}

P 面（``identity/platform_api.py:32``）2 格：
    GET /api/v1/platform-jobs/{id}
    GET /api/v1/platform-runtime-logs

S 面（``identity/support_api.py:65``）1 格：
    GET /api/v1/support-auth/me

判据：不带任何会话 Cookie → 401 + `AUTH_REQUIRED` + 无 `data`、`details is None`。
不接受只断状态码：`code` 是这三道门唯一稳定的身份信号。

门清单（§7.4），每道端点先列目标门之前/之后还会响应的门并逐道绕开：
- 路径形状门：`{id}` 一律给合法 UUID，避免 422 抢先。
- 请求体门：`/message-templates/sync` 的 `SyncMessageTemplatesRequest` 只收
  `connection_id`，给合法 UUID、不加额外字段（`extra="forbid"`）；其余 POST 无体。
- 查询门：`/message-attachments` 限额与游标均可缺省；`/platform-runtime-logs`
  全部过滤参数可缺省，其余端点无查询参数。
- 头部门：`/notification-logs/{id}/retry` 的 `If-Match`/`Idempotency-Key`、
  `/message-templates/sync` 的 `Idempotency-Key` 都在 handler 内、`_actor()` 之后
  才校验，无 Cookie 时到不了；`/support-access-grants/{id}` 的 Origin/CSRF
  同样在 `_actor()` 之后。
- 因此 12 格在构造上都只落到「目标认证门」这一道，没有第二道门替代它返回 4xx。
"""

import uuid

FILE_UPLOAD_TOKEN = f"qa2-unauth-upload-{uuid.uuid4().hex}"
MESSAGE_ID = str(uuid.uuid4())
TEMPLATE_ID = str(uuid.uuid4())
NOTIFICATION_ID = str(uuid.uuid4())
PLATFORM_JOB_ID = str(uuid.uuid4())
SUPPORT_GRANT_ID = str(uuid.uuid4())
INVITATION_ID = str(uuid.uuid4())


def _assert_auth_body(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_upload_private_file_requires_session(client):
    response = client.put(f"/api/v1/file-uploads/{FILE_UPLOAD_TOKEN}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_list_message_attachments_requires_session(client):
    response = client.get("/api/v1/message-attachments")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_sync_message_templates_requires_session(client):
    response = client.post(
        "/api/v1/message-templates/sync",
        json={"connection_id": str(uuid.uuid4())},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_get_message_template_requires_session(client):
    response = client.get(f"/api/v1/message-templates/{TEMPLATE_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_create_message_attachment_ticket_requires_session(client):
    response = client.post(f"/api/v1/messages/{MESSAGE_ID}/attachment-tickets")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_get_notification_log_requires_session(client):
    response = client.get(f"/api/v1/notification-logs/{NOTIFICATION_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_retry_notification_log_requires_session(client):
    response = client.post(f"/api/v1/notification-logs/{NOTIFICATION_ID}/retry")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_revoke_support_access_grant_requires_session(client):
    response = client.delete(f"/api/v1/support-access-grants/{SUPPORT_GRANT_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_get_member_invitation_requires_session(client):
    response = client.get(f"/api/v1/members/invitations/{INVITATION_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_get_platform_job_requires_platform_session(client):
    response = client.get(f"/api/v1/platform-jobs/{PLATFORM_JOB_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_list_platform_runtime_logs_requires_platform_session(client):
    response = client.get("/api/v1/platform-runtime-logs")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_support_me_requires_support_session(client):
    response = client.get("/api/v1/support-auth/me")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)
