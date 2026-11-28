"""422 = 请求形状被校验（NEGATIVE-COVERAGE-STATUS-CRITERIA §2.6）。

判据：422 + error.code == VALIDATION_FAILED + details 里点名字段。
覆盖 lock 里 visitor-conversations 的 11 格 422。

本模块的权限检查在 handler 里（`_guard(...)` 在函数体内），请求形状校验先于它，
所以复用父目录 `validation/conftest.py` 注册的 `quick_reply_setup` 会话即可；
不需要 `visitor_conversations.*` 权限码。
"""

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, *, key: str | None = None) -> dict:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if key:
        headers["Idempotency-Key"] = key
    return headers


def _assert_validation_failed(response, *fields: str) -> None:
    assert response.status_code == 422, response.text
    payload = response.json()
    assert payload["error"]["code"] == "VALIDATION_FAILED", payload
    details = str(payload["error"].get("details"))
    for field in fields:
        assert field in details, (field, payload)


def test_list_rejects_out_of_range_limit(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    for limit in (0, 101):
        response = client.get(
            f"/api/v1/visitor-conversations?limit={limit}",
            headers=_headers(actor["csrf"]),
        )
        _assert_validation_failed(response, "limit")


def test_detail_id_must_be_uuid(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    response = client.get(
        "/api/v1/visitor-conversations/not-a-uuid",
        headers=_headers(actor["csrf"]),
    )
    _assert_validation_failed(response, "id")


def test_claim_id_must_be_uuid(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    response = client.post(
        "/api/v1/visitor-conversations/not-a-uuid/claim",
        json={},
        headers=_headers(actor["csrf"]),
    )
    _assert_validation_failed(response, "id")


def test_close_id_must_be_uuid(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    response = client.post(
        "/api/v1/visitor-conversations/not-a-uuid/close",
        json={},
        headers=_headers(actor["csrf"]),
    )
    _assert_validation_failed(response, "id")


def test_resolve_id_must_be_uuid(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    response = client.post(
        "/api/v1/visitor-conversations/not-a-uuid/resolve",
        json={},
        headers=_headers(actor["csrf"]),
    )
    _assert_validation_failed(response, "id")


def test_wait_id_must_be_uuid(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    response = client.post(
        "/api/v1/visitor-conversations/not-a-uuid/wait",
        json={},
        headers=_headers(actor["csrf"]),
    )
    _assert_validation_failed(response, "id")


def test_messages_list_rejects_bad_query(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    headers = _headers(actor["csrf"])
    response = client.get(
        "/api/v1/visitor-conversations/not-a-uuid/messages",
        headers=headers,
    )
    _assert_validation_failed(response, "id")
    for query, field in (
        ("limit=0", "limit"),
        ("limit=201", "limit"),
        ("after_seq=-1", "after_seq"),
    ):
        response = client.get(
            f"/api/v1/visitor-conversations/00000000-0000-4000-8000-000000000000/messages?{query}",
            headers=headers,
        )
        _assert_validation_failed(response, field)


def test_messages_create_rejects_bad_body(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    headers = _headers(actor["csrf"], key="validation-422-visitor-msg")
    base = "/api/v1/visitor-conversations/00000000-0000-4000-8000-000000000000/messages"
    for body, field in (
        ({"text": "x"}, "client_message_id"),
        ({"client_message_id": "m-1"}, "text"),
        (
            {"client_message_id": "m-1", "text": "x", "__unexpected_field__": 1},
            "__unexpected_field__",
        ),
    ):
        response = client.post(base, json=body, headers=headers)
        _assert_validation_failed(response, field)
    response = client.post(
        "/api/v1/visitor-conversations/not-a-uuid/messages",
        json={},
        headers=headers,
    )
    _assert_validation_failed(response, "id")


def test_read_requires_message_id(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    headers = _headers(actor["csrf"])
    base = "/api/v1/visitor-conversations/00000000-0000-4000-8000-000000000000/read"
    response = client.post(base, json={}, headers=headers)
    _assert_validation_failed(response, "message_id")
    response = client.post(
        base,
        json={"message_id": "x", "__unexpected_field__": 1},
        headers=headers,
    )
    _assert_validation_failed(response, "__unexpected_field__")
    response = client.post(
        "/api/v1/visitor-conversations/not-a-uuid/read",
        json={},
        headers=headers,
    )
    _assert_validation_failed(response, "id")


def test_hide_before_requires_message_id(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    headers = _headers(actor["csrf"])
    base = "/api/v1/visitor-conversations/00000000-0000-4000-8000-000000000000/hide-before"
    response = client.post(base, json={}, headers=headers)
    _assert_validation_failed(response, "message_id")
    response = client.post(
        base,
        json={"message_id": "x", "__unexpected_field__": 1},
        headers=headers,
    )
    _assert_validation_failed(response, "__unexpected_field__")
    response = client.post(
        "/api/v1/visitor-conversations/not-a-uuid/hide-before",
        json={},
        headers=headers,
    )
    _assert_validation_failed(response, "id")


def test_transfer_requires_membership_id(client, quick_reply_setup):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    headers = _headers(actor["csrf"])
    base = "/api/v1/visitor-conversations/00000000-0000-4000-8000-000000000000/transfer"
    response = client.post(base, json={}, headers=headers)
    _assert_validation_failed(response, "membership_id")
    response = client.post(
        base,
        json={"membership_id": "x", "__unexpected_field__": 1},
        headers=headers,
    )
    _assert_validation_failed(response, "__unexpected_field__")
    response = client.post(
        "/api/v1/visitor-conversations/not-a-uuid/transfer",
        json={},
        headers=headers,
    )
    _assert_validation_failed(response, "id")


def test_legal_shape_reaches_permission_layer_positive_control(client, quick_reply_setup):
    """正控：同一 actor 发**合法形状**请求 → 403 FORBIDDEN，而不是 422。

    这个文件没有正控断言，本条补的就是它，证两件事：
      ① 上面那些 422 确实来自**形状校验**，不是「路由不存在」或「权限先返回」；
      ② 合法形状能穿过参数校验层，到达 handler 体内的 `_guard(...)`。

    说明（避免被读成「端点 2xx 没人测」）：本夹具的 actor 只带 quick_replies 权限，
    不带 `visitor_conversations.*`，所以这里不可能出现 2xx；2xx 正控在
    `tests/integration/web_support/` 侧（`test_403_visitor_conversations_part2.py` 等
    有 200 断言），本文件只钉「形状层」这一段。
    """
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    headers = _headers(actor["csrf"])

    listed = client.get(
        "/api/v1/visitor-conversations?limit=20",
        headers=headers,
    )
    assert listed.status_code == 403, listed.text
    assert listed.json()["error"]["code"] == "FORBIDDEN", listed.text

    detail = client.get(
        "/api/v1/visitor-conversations/00000000-0000-4000-8000-000000000000",
        headers=headers,
    )
    assert detail.status_code == 403, detail.text
    assert detail.json()["error"]["code"] == "FORBIDDEN", detail.text
