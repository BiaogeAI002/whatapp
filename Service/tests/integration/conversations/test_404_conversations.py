"""F11/T04-A 会话 —— 404 两格：未知 id 的 PATCH 与 reply-bases。

出口层级（L2 资源取行）：
  * `service.patch_conversation` 按 `(tenant_id, id)` 取行，`None` → 404「会话不存在」
    （`app/modules/conversations/service.py:42/389`）；
  * `outbound.list_reply_bases` 走同一个 `_conversation_row`，`None` → 404「会话不存在」
    （`app/modules/conversations/outbound.py:66`）。

门清单（§7.4，逐门说明是被绕开还是被前置返回挡住）：
  1. `dependencies=[Depends(M_SESSION)]` → 401；本用例带完整会话。
     `conversations.update` / `messages.read` 都不属 `ADMIN_PERMISSIONS`，所以直接 200 登录
     （不需要 TOTP；见 §7.5）。
  2. `_guard(request, "conversations.update" / "messages.read", mutation=...)` → 缺权限 403；
     actor 持 `CONVERSATION_PERMISSIONS` 全套，这道门走不到；PATCH 的 mutation=True 还含 CSRF，
     本用例带 Origin + 会话 X-CSRF-Token。
  3. `_if_match_version(request)`（仅 PATCH）→ 缺头 428、非法 400；带合法 `If-Match: "1"`。
  4. 422 参数门：`id` 用合法 UUID；PATCH body 只带白名单字段 `{"starred": True}`
     （minProperties=1）。
  取行之后的版本门 409 只对已存在的行生效，所以不存在 id 必然先落 404。

两个用例都带正向对照（同一 actor、同一请求头，目标换成刚 ensure 出来的真实会话），
确保 404 来自取行而不是别的门。
"""

import uuid

_ORIGIN = {"Origin": "http://testserver"}
_NOT_FOUND = "会话不存在"


def _headers(csrf: str, *, key: str | None = None, version: int | None = None) -> dict:
    value = {**_ORIGIN, "X-CSRF-Token": csrf}
    if key is not None:
        value["Idempotency-Key"] = key
    if version is not None:
        value["If-Match"] = f'"{version}"'
    return value


def _ensure_conversation(client, setup: dict) -> dict:
    response = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": setup["connection_id"],
            "contact_id": setup["contact_id"],
        },
        headers=_headers(setup["csrf"], key="conversation-404-123456"),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_patch_unknown_conversation_returns_not_found(client, conversation_setup):
    setup = conversation_setup

    response = client.patch(
        f"/api/v1/conversations/{uuid.uuid4()}",
        json={"starred": True},
        headers=_headers(setup["csrf"], version=1),
    )
    assert response.status_code == 404, response.text
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == _NOT_FOUND, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：同一 actor、同一套请求头，目标换成刚 ensure 的真实会话（version=1）→ 200。
    conversation = _ensure_conversation(client, setup)
    allowed = client.patch(
        f"/api/v1/conversations/{conversation['id']}",
        json={"starred": True},
        headers=_headers(setup["csrf"], version=conversation["version"]),
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["version"] == 2


def test_reply_bases_for_unknown_conversation_returns_not_found(
    client, conversation_setup
):
    setup = conversation_setup

    response = client.get(f"/api/v1/conversations/{uuid.uuid4()}/reply-bases")
    assert response.status_code == 404, response.text
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == _NOT_FOUND, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：真实会话尚无入站消息 → 200，依据列表为空。
    conversation = _ensure_conversation(client, setup)
    allowed = client.get(f"/api/v1/conversations/{conversation['id']}/reply-bases")
    assert allowed.status_code == 200, allowed.text
    body = allowed.json()["data"]
    assert body["conversation_id"] == conversation["id"]
    assert body["bases"] == []
