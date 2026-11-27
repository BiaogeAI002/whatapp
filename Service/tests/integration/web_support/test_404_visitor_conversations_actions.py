"""404 资源不存在：visitor-conversations 六个动作格（v8 口径）。

用例对象来自扫描器 `404.missing`（绿基线 24cdae8）：

    POST /api/v1/visitor-conversations/{param}/claim
    POST /api/v1/visitor-conversations/{param}/close
    POST /api/v1/visitor-conversations/{param}/hide-before
    POST /api/v1/visitor-conversations/{param}/messages
    POST /api/v1/visitor-conversations/{param}/transfer
    POST /api/v1/visitor-conversations/{param}/wait

判据：有效会话 + 该 op 权限 + 合法 CSRF/If-Match/body，**只让会话不存在**
→ 404 `RESOURCE_NOT_FOUND`、`message="网站客服会话不存在"`、无 `data`、`details is None`。

404 出处：全部落在 `app/modules/web_support/service.py:432` 的 `_row()`（按
`tenant_id + id` 查不到即抛），且 `_row` 都在 `_expect_version` / `_expect_assignee` /
状态门之前——所以版本 409、归属 409、状态 409 都不会抢在 404 前面：

* claim     ：`_guard(write, csrf)` → `_if_match_version` → `claim_conversation` → `_row`；
* transfer  ：`_guard(assign, csrf)` → `_if_match_version` → `transfer_conversation` → `_row`；
* wait/close：`_transition(...)` → `transition_conversation` → `_row` → 版本 → 归属 → 状态；
* messages  ：`_guard(write, csrf)` → `create_member_message` → `_row` → 归属 → 关闭态；
* hide-before：`_guard(read, csrf)` → `hide_before` → `_row` → `_message`。

每格配存在性反证：同 path、同请求形状，把路径 UUID 换成真实会话 → 2xx
（claim/transfer/wait/close 200、messages 201、hide-before 204）。

写法约束：URL 与方法写在调用点（f-string 只放裸变量），`status_code` 断言在用例体内。
注：本文件的 404 断言同时校验 `message == "网站客服会话不存在"`——**此处依赖用户可见文案，
改文案时同步改这里**。
"""

import uuid

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, *, version: int | None = None) -> dict:
    value = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if version is not None:
        value["If-Match"] = f'"{version}"'
    return value


def _assert_not_found(response) -> None:
    assert response.status_code == 404, response.text
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == "网站客服会话不存在", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def _claimed(client, setup, actor, conversation_id: str) -> int:
    claimed = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/claim",
        headers=_headers(actor, version=1),
    )
    assert claimed.status_code == 200, claimed.text
    return claimed.json()["data"]["version"]


def test_claim_absent_conversation_is_404(client, web_support_setup):
    actor = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    existing_id = web_support_setup["conversations"][1]
    _claimed(client, web_support_setup, actor, existing_id)

    absent_id = str(uuid.uuid4())
    missing = client.post(
        f"/api/v1/visitor-conversations/{absent_id}/claim",
        headers=_headers(actor, version=1),
    )
    _assert_not_found(missing)


def test_close_absent_conversation_is_404(client, web_support_setup):
    actor = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    existing_id = web_support_setup["conversations"][1]
    version = _claimed(client, web_support_setup, actor, existing_id)

    closed = client.post(
        f"/api/v1/visitor-conversations/{existing_id}/close",
        headers=_headers(actor, version=version),
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["data"]["status"] == "closed"

    absent_id = str(uuid.uuid4())
    missing = client.post(
        f"/api/v1/visitor-conversations/{absent_id}/close",
        headers=_headers(actor, version=1),
    )
    _assert_not_found(missing)


def test_wait_absent_conversation_is_404(client, web_support_setup):
    actor = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    existing_id = web_support_setup["conversations"][1]
    version = _claimed(client, web_support_setup, actor, existing_id)

    waited = client.post(
        f"/api/v1/visitor-conversations/{existing_id}/wait",
        headers=_headers(actor, version=version),
    )
    assert waited.status_code == 200, waited.text
    assert waited.json()["data"]["status"] == "waiting"

    absent_id = str(uuid.uuid4())
    missing = client.post(
        f"/api/v1/visitor-conversations/{absent_id}/wait",
        headers=_headers(actor, version=1),
    )
    _assert_not_found(missing)


def test_transfer_absent_conversation_is_404(client, web_support_setup):
    actor = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    target = web_support_setup["actors"]["member_b"]["member_id"]
    existing_id = web_support_setup["conversations"][1]
    version = _claimed(client, web_support_setup, actor, existing_id)
    body = {"membership_id": target}

    transferred = client.post(
        f"/api/v1/visitor-conversations/{existing_id}/transfer",
        json=body,
        headers=_headers(actor, version=version),
    )
    assert transferred.status_code == 200, transferred.text

    absent_id = str(uuid.uuid4())
    missing = client.post(
        f"/api/v1/visitor-conversations/{absent_id}/transfer",
        json=body,
        headers=_headers(actor, version=1),
    )
    _assert_not_found(missing)


def test_send_message_to_absent_conversation_is_404(client, web_support_setup):
    actor = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    existing_id = web_support_setup["conversations"][1]
    _claimed(client, web_support_setup, actor, existing_id)
    body = {"client_message_id": str(uuid.uuid4()), "text": "404 合成回复"}

    sent = client.post(
        f"/api/v1/visitor-conversations/{existing_id}/messages",
        json=body,
        headers=_headers(actor),
    )
    assert sent.status_code == 201, sent.text

    absent_id = str(uuid.uuid4())
    missing = client.post(
        f"/api/v1/visitor-conversations/{absent_id}/messages",
        json={"client_message_id": str(uuid.uuid4()), "text": "404 合成回复"},
        headers=_headers(actor),
    )
    _assert_not_found(missing)


def test_hide_before_absent_conversation_is_404(client, web_support_setup):
    actor = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    existing_id = web_support_setup["conversations"][0]
    body = {"message_id": web_support_setup["messages"][0]}

    hidden = client.post(
        f"/api/v1/visitor-conversations/{existing_id}/hide-before",
        json=body,
        headers=_headers(actor),
    )
    assert hidden.status_code == 204, hidden.text

    absent_id = str(uuid.uuid4())
    missing = client.post(
        f"/api/v1/visitor-conversations/{absent_id}/hide-before",
        json=body,
        headers=_headers(actor),
    )
    _assert_not_found(missing)
