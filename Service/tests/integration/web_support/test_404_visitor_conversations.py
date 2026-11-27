"""404 资源不存在：visitor-conversations 三格（v8 口径）。

用例对象来自扫描器 `404.missing`（main da3ebdf，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    GET  /api/v1/visitor-conversations/{param}/messages
    POST /api/v1/visitor-conversations/{param}/read
    POST /api/v1/visitor-conversations/{param}/resolve

判据：有效会话 + 该 op 权限 + 合法 CSRF/If-Match/body，**只让会话不存在**
→ 404 `RESOURCE_NOT_FOUND`、`message="网站客服会话不存在"`、无 `data`、`details is None`。

404 出处：`app/modules/web_support/service.py:432` 的 `_row()`（按
`tenant_id + id` 查不到即抛）。三格的链序分别是：

* messages：`_guard(read)` → `list_messages` → `_row`；
* read：`_guard(read, csrf)` → `mark_read` → `_row`；
* resolve：`_guard(write, csrf)` → `_if_match_version` → `transition_conversation`
  → `_row`；`_row` 在 `_expect_version` / `_expect_assignee` 之前，所以版本/归属
  返回的 409 不会抢在 404 前面。

写法约束：URL 与方法写在调用点（f-string 只放裸变量），`status_code` 断言在用例体内。
"""

import uuid

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, *, version: int | None = None) -> dict:
    value = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if version is not None:
        value["If-Match"] = f'"{version}"'
    return value


def _assert_not_found(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == "网站客服会话不存在", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_list_messages_absent_conversation_is_404(client, web_support_setup):
    actor = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    existing_id = web_support_setup["conversations"][0]

    allowed = client.get(
        f"/api/v1/visitor-conversations/{existing_id}/messages",
        headers=_headers(actor),
    )
    assert allowed.status_code == 200, allowed.text

    absent_id = str(uuid.uuid4())
    missing = client.get(
        f"/api/v1/visitor-conversations/{absent_id}/messages",
        headers=_headers(actor),
    )
    assert missing.status_code == 404, missing.text
    _assert_not_found(missing)


def test_mark_read_absent_conversation_is_404(client, web_support_setup):
    actor = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    existing_id = web_support_setup["conversations"][0]

    allowed = client.post(
        f"/api/v1/visitor-conversations/{existing_id}/read",
        json={"message_id": web_support_setup["messages"][0]},
        headers=_headers(actor),
    )
    assert allowed.status_code == 200, allowed.text

    absent_id = str(uuid.uuid4())
    missing = client.post(
        f"/api/v1/visitor-conversations/{absent_id}/read",
        json={"message_id": str(uuid.uuid4())},
        headers=_headers(actor),
    )
    assert missing.status_code == 404, missing.text
    _assert_not_found(missing)


def test_resolve_absent_conversation_is_404(client, web_support_setup):
    actor = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    existing_id = web_support_setup["conversations"][1]

    claimed = client.post(
        f"/api/v1/visitor-conversations/{existing_id}/claim",
        headers=_headers(actor, version=1),
    )
    assert claimed.status_code == 200, claimed.text
    version = claimed.json()["data"]["version"]

    resolved = client.post(
        f"/api/v1/visitor-conversations/{existing_id}/resolve",
        headers=_headers(actor, version=version),
    )
    assert resolved.status_code == 200, resolved.text

    absent_id = str(uuid.uuid4())
    missing = client.post(
        f"/api/v1/visitor-conversations/{absent_id}/resolve",
        headers=_headers(actor, version=1),
    )
    assert missing.status_code == 404, missing.text
    _assert_not_found(missing)
