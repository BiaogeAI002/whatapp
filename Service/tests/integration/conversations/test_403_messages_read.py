"""403 权限门：messages 两格（`messages.read`，同一道权限门、两个不同 handler）。

门清单（§7.4，逐道读过 handler）：

  GET  /api/v1/conversations/{id}/reply-bases        conversations/api.py:279-295
  POST /api/v1/messages/{id}/attachment-tickets      conversations/api.py:369-390
    两格第一句都是 `_guard(request, "messages.read", ...)`：
      `_actor`（缺会话 → 401）→ `_require_permission`（缺码 → 403「权限不足」，
      identity/api.py:175-179）→ 仅 attachment-tickets 有 `check_csrf`（mutation）。
    权限门在 CSRF 与资源查找之前，所以负向用例不会因为缺 CSRF 而 403——但本文件
    仍带合法 Origin + 会话 `X-CSRF-Token`，把「CSRF 失败」这条同码 403 排除掉。

本文件绕开的门：
  * 401：负向 actor 与正向对照都在**同一租户**、都是真实成员，登录 200
    （`files.read` / `messages.read` 都不含 `ADMIN_PERMISSIONS`，不需要 TOTP）。
  * 422：`id` 都是合法 UUID；两格都没有请求体。
  * 404：reply-bases 的正向对照用**真实会话**（由持码成员现建）→ 200；
    attachment-tickets 的正向对照故意用不存在的消息 id → 404「消息不存在」，
    用来证明「持码成员越过了权限门」，而不是拿 200 冒充。

判据：403 + `code == "FORBIDDEN"` + `message == "权限不足"` + `details is None`。

负向 actor 持一个**不相干码** `files.read`（不是零权限）：这样 403 证明的是
「缺的是 `messages.read`」——零权限 actor 只能证明「什么码都没有就 403」，
证明不了这一层（2026-11-28 测试QA 的强度核对意见）。正向对照持且仅持
`messages.read`，两项合起来把「必要」与「充分」都盖住。

注：`reply-bases` 同一端点已有 404 用例（`test_404_conversations.py`），那篇验的是
取行层级；本篇只验权限门，两篇的 RED 锚点不同（前者摘取行判断、后者摘权限码）。
"""

import uuid

from tests.integration.conversations.conftest import ORIGIN

DENIED_MESSAGE = "权限不足"


def _ensure_conversation(client, setup: dict) -> dict:
    response = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": setup["connection_id"],
            "contact_id": setup["contact_id"],
        },
        headers={
            **ORIGIN,
            "X-CSRF-Token": setup["csrf"],
            "Idempotency-Key": "conversation-403-123456",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_reply_bases_without_messages_read_is_forbidden(
    client, conversation_setup, login_in_tenant
):
    setup = conversation_setup
    conversation = _ensure_conversation(client, setup)

    # 负向：同租户、真实会话、只持不相干码 `files.read`（缺 `messages.read`）
    # → 权限门先于取行，403；这样 403 才证明缺的是 `messages.read`。
    login_in_tenant(setup["tenant"], codes=("files.read",))
    response = client.get(
        f"/api/v1/conversations/{conversation['id']}/reply-bases"
    )
    assert response.status_code == 403, response.text
    payload = response.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["message"] == DENIED_MESSAGE, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：同租户、同一真实会话，只多 `messages.read` → 200。
    login_in_tenant(setup["tenant"], codes=("messages.read",))
    allowed = client.get(
        f"/api/v1/conversations/{conversation['id']}/reply-bases"
    )
    assert allowed.status_code == 200, allowed.text
    assert isinstance(allowed.json()["data"], dict), allowed.text


def test_attachment_tickets_without_messages_read_is_forbidden(
    client, conversation_setup, login_in_tenant
):
    setup = conversation_setup
    message_id = uuid.uuid4()

    # 负向：同租户、合法 UUID、只持不相干码 `files.read`（缺 `messages.read`）
    # + 合法 CSRF → 403 来自权限门，且能证明缺的就是 `messages.read`。
    denied = login_in_tenant(setup["tenant"], codes=("files.read",))
    response = client.post(
        f"/api/v1/messages/{message_id}/attachment-tickets",
        headers={**ORIGIN, "X-CSRF-Token": denied["csrf"]},
    )
    assert response.status_code == 403, response.text
    payload = response.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["message"] == DENIED_MESSAGE, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：同租户、同一请求，只多 `messages.read` → 越过权限门，
    # 落到「消息不存在」的 404 RESOURCE_NOT_FOUND（证明 403 是缺码而不是路径问题）。
    allowed_actor = login_in_tenant(setup["tenant"], codes=("messages.read",))
    allowed = client.post(
        f"/api/v1/messages/{message_id}/attachment-tickets",
        headers={**ORIGIN, "X-CSRF-Token": allowed_actor["csrf"]},
    )
    assert allowed.status_code == 404, allowed.text
    assert allowed.json()["error"]["code"] == "RESOURCE_NOT_FOUND", allowed.text
