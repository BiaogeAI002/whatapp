"""422 负向覆盖：conversations 8 格 —— 请求参数校验失败（VALIDATION_FAILED）。

    GET  /conversations                    ?limit=101    query limit        api.py:91
    POST /conversations                    body 缺 contact_id                api.py:142
    GET  /conversations/{id}               id 非 UUID    path               api.py:161
    PATCH /conversations/{id}              id 非 UUID    path               api.py:191
    POST /conversations/{id}/assign        id 非 UUID    path               api.py:221
    POST /conversations/{id}/read          id 非 UUID    path               api.py:241
    GET  /conversations/{id}/messages      id 非 UUID    path               api.py:258
    GET  /conversations/{id}/reply-bases   id 非 UUID    path               api.py:285

八格的 422 都在进入 handler 之前；`GET /conversations/{id}` 与 `messages` 走
`resolve_message_reader` 依赖，依赖本身先过（有效会话），随后才是路径校验。
正向对照：列表/详情/消息 200，创建 201，改属性与指派 200，读回执与 reply-bases
落门后业务码（会话不存在/无消息）。
"""

import uuid

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, **extra: str) -> dict:
    return {**ORIGIN, "X-CSRF-Token": csrf, **extra}


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def _create_conversation(client, setup) -> dict:
    created = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": str(setup["connection_id"]),
            "contact_id": str(setup["contact_id"]),
        },
        headers=_headers(
            setup["csrf"],
            **{"Idempotency-Key": f"conv422-create-{uuid.uuid4().hex}"},
        ),
    )
    assert created.status_code in (200, 201), created.text
    return created.json()["data"]


def test_conversation_list_rejects_out_of_range_limit(client, conversation_setup):
    denied = client.get("/api/v1/conversations", params={"limit": 101}, headers=ORIGIN)
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/conversations", params={"limit": 1}, headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_conversation_create_rejects_missing_contact_id(client, conversation_setup):
    denied = client.post(
        "/api/v1/conversations",
        json={"connection_id": str(conversation_setup["connection_id"])},
        headers=_headers(
            conversation_setup["csrf"],
            **{"Idempotency-Key": "conv422-create-denied-0001"},
        ),
    )
    _assert_validation(denied, "contact_id")

    allowed = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": str(conversation_setup["connection_id"]),
            "contact_id": str(conversation_setup["contact_id"]),
        },
        headers=_headers(
            conversation_setup["csrf"],
            **{"Idempotency-Key": "conv422-create-0001"},
        ),
    )
    assert allowed.status_code in (200, 201), allowed.text


def test_conversation_detail_rejects_malformed_id(client, conversation_setup):
    conversation = _create_conversation(client, conversation_setup)

    denied = client.get("/api/v1/conversations/not-a-uuid", headers=ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.get(
        f"/api/v1/conversations/{conversation['id']}",
        headers=ORIGIN,
    )
    assert allowed.status_code == 200, allowed.text


def test_conversation_patch_rejects_malformed_id(client, conversation_setup):
    conversation = _create_conversation(client, conversation_setup)

    denied = client.patch(
        "/api/v1/conversations/not-a-uuid",
        json={"archived": True},
        headers=_headers(conversation_setup["csrf"]),
    )
    _assert_validation(denied, "id")

    detail = client.get(
        f"/api/v1/conversations/{conversation['id']}",
        headers=ORIGIN,
    )
    assert detail.status_code == 200, detail.text
    version = detail.json()["data"]["version"]
    allowed = client.patch(
        f"/api/v1/conversations/{conversation['id']}",
        json={"archived": True},
        headers=_headers(conversation_setup["csrf"], **{"If-Match": f'"{version}"'}),
    )
    assert allowed.status_code == 200, allowed.text


def test_conversation_assign_rejects_malformed_id(client, conversation_setup):
    conversation = _create_conversation(client, conversation_setup)
    body = {"membership_id": str(conversation_setup["assignee_id"])}

    denied = client.post(
        "/api/v1/conversations/not-a-uuid/assign",
        json=body,
        headers=_headers(conversation_setup["csrf"]),
    )
    _assert_validation(denied, "id")

    detail = client.get(
        f"/api/v1/conversations/{conversation['id']}",
        headers=ORIGIN,
    )
    assert detail.status_code == 200, detail.text
    version = detail.json()["data"]["version"]
    allowed = client.post(
        f"/api/v1/conversations/{conversation['id']}/assign",
        json=body,
        headers=_headers(conversation_setup["csrf"], **{"If-Match": f'"{version}"'}),
    )
    assert allowed.status_code == 200, allowed.text


def test_conversation_read_rejects_malformed_id(client, conversation_setup):
    conversation = _create_conversation(client, conversation_setup)

    denied = client.post(
        "/api/v1/conversations/not-a-uuid/read",
        json={"last_message_id": str(uuid.uuid4())},
        headers=_headers(conversation_setup["csrf"]),
    )
    _assert_validation(denied, "id")

    allowed = client.post(
        f"/api/v1/conversations/{conversation['id']}/read",
        json={"last_message_id": str(uuid.uuid4())},
        headers=_headers(conversation_setup["csrf"]),
    )
    assert allowed.status_code == 404, allowed.text
    assert allowed.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_conversation_messages_rejects_malformed_id(client, conversation_setup):
    conversation = _create_conversation(client, conversation_setup)

    denied = client.get("/api/v1/conversations/not-a-uuid/messages", headers=ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.get(
        f"/api/v1/conversations/{conversation['id']}/messages",
        headers=ORIGIN,
    )
    assert allowed.status_code == 200, allowed.text


def test_conversation_reply_bases_rejects_malformed_id(client, conversation_setup):
    conversation = _create_conversation(client, conversation_setup)

    denied = client.get("/api/v1/conversations/not-a-uuid/reply-bases", headers=ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.get(
        f"/api/v1/conversations/{conversation['id']}/reply-bases",
        headers=ORIGIN,
    )
    assert allowed.status_code == 200, allowed.text
