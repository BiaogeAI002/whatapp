"""T04-A API06：会话 ensure、CAS、分配、消息读取和成员独立已读。"""

import uuid
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_app
from app.modules.conversations.models import Message, MessageAttachment

_PERMISSIONS = (
    "messages.read",
    "conversations.create",
    "conversations.update",
    "conversations.assign",
)
_UNKNOWN_ID = "00000000-0000-4000-8000-000000000999"
_ORIGIN = {"Origin": "http://testserver"}


def headers(csrf: str, key: str | None = None, **extra: str) -> dict[str, str]:
    result = {**_ORIGIN, "X-CSRF-Token": csrf, **extra}
    if key is not None:
        result["Idempotency-Key"] = key
    return result


def _operations() -> list[tuple[str, str, dict | None, bool]]:
    return [
        ("GET", "/api/v1/conversations", None, False),
        (
            "POST",
            "/api/v1/conversations",
            {"connection_id": _UNKNOWN_ID, "contact_id": _UNKNOWN_ID},
            True,
        ),
        ("GET", f"/api/v1/conversations/{_UNKNOWN_ID}", None, False),
        (
            "PATCH",
            f"/api/v1/conversations/{_UNKNOWN_ID}",
            {"archived": True},
            True,
        ),
        (
            "POST",
            f"/api/v1/conversations/{_UNKNOWN_ID}/assign",
            {"membership_id": _UNKNOWN_ID},
            True,
        ),
        (
            "POST",
            f"/api/v1/conversations/{_UNKNOWN_ID}/read",
            {"last_message_id": _UNKNOWN_ID},
            True,
        ),
        (
            "GET",
            f"/api/v1/conversations/{_UNKNOWN_ID}/messages",
            None,
            False,
        ),
        ("GET", f"/api/v1/messages/{_UNKNOWN_ID}", None, False),
    ]


def test_conversation_routes_require_m_session(client):
    response = client.get(
        "/api/v1/conversations",
        headers=None,
    )
    assert response.status_code == 401, (
        "GET",
        "/api/v1/conversations",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.post(
        "/api/v1/conversations",
        json={"connection_id": _UNKNOWN_ID, "contact_id": _UNKNOWN_ID},
        headers=headers("csrf", "conversation-auth-123456"),
    )
    assert response.status_code == 401, (
        "POST",
        "/api/v1/conversations",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.get(
        f"/api/v1/conversations/{_UNKNOWN_ID}",
        headers=None,
    )
    assert response.status_code == 401, (
        "GET",
        f"/api/v1/conversations/{_UNKNOWN_ID}",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.patch(
        f"/api/v1/conversations/{_UNKNOWN_ID}",
        json={"archived": True},
        headers=headers("csrf", "conversation-auth-123456"),
    )
    assert response.status_code == 401, (
        "PATCH",
        f"/api/v1/conversations/{_UNKNOWN_ID}",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.post(
        f"/api/v1/conversations/{_UNKNOWN_ID}/assign",
        json={"membership_id": _UNKNOWN_ID},
        headers=headers("csrf", "conversation-auth-123456"),
    )
    assert response.status_code == 401, (
        "POST",
        f"/api/v1/conversations/{_UNKNOWN_ID}/assign",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.post(
        f"/api/v1/conversations/{_UNKNOWN_ID}/read",
        json={"last_message_id": _UNKNOWN_ID},
        headers=headers("csrf", "conversation-auth-123456"),
    )
    assert response.status_code == 401, (
        "POST",
        f"/api/v1/conversations/{_UNKNOWN_ID}/read",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.get(
        f"/api/v1/conversations/{_UNKNOWN_ID}/messages",
        headers=None,
    )
    assert response.status_code == 401, (
        "GET",
        f"/api/v1/conversations/{_UNKNOWN_ID}/messages",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.get(
        f"/api/v1/messages/{_UNKNOWN_ID}",
        headers=None,
    )
    assert response.status_code == 401, (
        "GET",
        f"/api/v1/messages/{_UNKNOWN_ID}",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"



def test_conversation_routes_require_route_permission(client, seed_operator):
    actor = seed_operator(codes=("tenant.read",))
    response = client.get(
        "/api/v1/conversations",
        headers=None,
    )
    assert response.status_code == 403, (
        "GET",
        "/api/v1/conversations",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.post(
        "/api/v1/conversations",
        json={"connection_id": _UNKNOWN_ID, "contact_id": _UNKNOWN_ID},
        headers=headers(actor["csrf"], "conversation-perm-123456"),
    )
    assert response.status_code == 403, (
        "POST",
        "/api/v1/conversations",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.get(
        f"/api/v1/conversations/{_UNKNOWN_ID}",
        headers=None,
    )
    assert response.status_code == 403, (
        "GET",
        f"/api/v1/conversations/{_UNKNOWN_ID}",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.patch(
        f"/api/v1/conversations/{_UNKNOWN_ID}",
        json={"archived": True},
        headers=headers(actor["csrf"], "conversation-perm-123456"),
    )
    assert response.status_code == 403, (
        "PATCH",
        f"/api/v1/conversations/{_UNKNOWN_ID}",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.post(
        f"/api/v1/conversations/{_UNKNOWN_ID}/assign",
        json={"membership_id": _UNKNOWN_ID},
        headers=headers(actor["csrf"], "conversation-perm-123456"),
    )
    assert response.status_code == 403, (
        "POST",
        f"/api/v1/conversations/{_UNKNOWN_ID}/assign",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.post(
        f"/api/v1/conversations/{_UNKNOWN_ID}/read",
        json={"last_message_id": _UNKNOWN_ID},
        headers=headers(actor["csrf"], "conversation-perm-123456"),
    )
    assert response.status_code == 403, (
        "POST",
        f"/api/v1/conversations/{_UNKNOWN_ID}/read",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.get(
        f"/api/v1/conversations/{_UNKNOWN_ID}/messages",
        headers=None,
    )
    assert response.status_code == 403, (
        "GET",
        f"/api/v1/conversations/{_UNKNOWN_ID}/messages",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"

    response = client.get(
        f"/api/v1/messages/{_UNKNOWN_ID}",
        headers=None,
    )
    assert response.status_code == 403, (
        "GET",
        f"/api/v1/messages/{_UNKNOWN_ID}",
        response.text,
    )
    assert response.json()["error"]["code"] == "FORBIDDEN"



def test_conversation_openapi_reads_allow_m_or_k_and_writes_are_m_only():
    schema = create_app(Settings(app_env="test")).openapi()
    expected = {
        "/api/v1/conversations": {"get", "post"},
        "/api/v1/conversations/{id}": {"get", "patch"},
        "/api/v1/conversations/{id}/assign": {"post"},
        "/api/v1/conversations/{id}/read": {"post"},
        "/api/v1/conversations/{id}/messages": {"get"},
        "/api/v1/messages/{id}": {"get"},
    }
    for path, methods in expected.items():
        assert methods <= set(schema["paths"][path])
        for method in methods:
            security = schema["paths"][path][method]["security"]
            if method == "get" and path in {
                "/api/v1/conversations",
                "/api/v1/conversations/{id}",
                "/api/v1/conversations/{id}/messages",
                "/api/v1/messages/{id}",
            }:
                assert security == [{"M": []}, {"K": []}]
            else:
                assert security == [{"M": []}]
    for path in (
        "/api/v1/conversations/{id}",
        "/api/v1/conversations/{id}/assign",
    ):
        assert (
            "428"
            in schema["paths"][path]["patch" if path.endswith("{id}") else "post"]["responses"]
        )
    create_parameters = schema["paths"]["/api/v1/conversations"]["post"]["parameters"]
    idempotency = next(
        parameter for parameter in create_parameters if parameter["name"] == "Idempotency-Key"
    )
    assert idempotency["in"] == "header"
    assert idempotency["required"] is True


def test_ensure_conversation_is_idempotent_and_listable(client, conversation_setup):
    setup = conversation_setup
    body = {
        "connection_id": setup["connection_id"],
        "contact_id": setup["contact_id"],
    }
    first = client.post(
        "/api/v1/conversations",
        json=body,
        headers=headers(setup["csrf"], "conversation-create-123456"),
    )
    assert first.status_code == 201, first.text
    conversation = first.json()["data"]
    assert conversation["connection_id"] == setup["connection_id"]
    assert conversation["contact_id"] == setup["contact_id"]
    assert conversation["external_chat_id"] is None
    assert conversation["unread_count"] == 0
    assert conversation["version"] == 1

    second = client.post(
        "/api/v1/conversations",
        json=body,
        headers=headers(setup["csrf"], "conversation-create-123456"),
    )
    assert second.status_code == 200, second.text
    assert second.json()["data"]["id"] == conversation["id"]

    listed = client.get(
        "/api/v1/conversations",
        params={"connection_id": setup["connection_id"], "q": "合成"},
    )
    assert listed.status_code == 200, listed.text
    assert [row["id"] for row in listed.json()["data"]] == [conversation["id"]]
    assert listed.json()["data"][0]["phone_masked"].endswith(conversation["phone_masked"][-4:])

    detail = client.get(f"/api/v1/conversations/{conversation['id']}")
    assert detail.status_code == 200
    assert detail.json()["data"] == conversation


def test_ensure_requires_idempotency_key_and_same_tenant_resources(
    client, conversation_setup, make_tenant, make_conversation_assets
):
    setup = conversation_setup
    body = {
        "connection_id": setup["connection_id"],
        "contact_id": setup["contact_id"],
    }
    missing_key = client.post(
        "/api/v1/conversations",
        json=body,
        headers=headers(setup["csrf"]),
    )
    assert missing_key.status_code == 400
    assert missing_key.json()["error"]["code"] == "INVALID_REQUEST"

    other_contact = make_conversation_assets(make_tenant()["id"])["contact_id"]
    cross_contact = client.post(
        "/api/v1/conversations",
        json={"connection_id": setup["connection_id"], "contact_id": other_contact},
        headers=headers(setup["csrf"], "conversation-cross-contact"),
    )
    assert cross_contact.status_code == 404

    cross_connection = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": setup["other_connection_id"],
            "contact_id": setup["contact_id"],
        },
        headers=headers(setup["csrf"], "conversation-cross-connection"),
    )
    assert cross_connection.status_code == 404


def test_concurrent_ensure_creates_one_local_conversation(client, conversation_setup):
    setup = conversation_setup
    body = {
        "connection_id": setup["connection_id"],
        "contact_id": setup["contact_id"],
    }

    def _ensure() -> tuple[int, dict]:
        response = client.post(
            "/api/v1/conversations",
            json=body,
            headers=headers(setup["csrf"], "conversation-concurrent"),
        )
        assert response.status_code in {200, 201}, response.text
        return response.status_code, response.json()["data"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(lambda _: _ensure(), range(2)))
    assert sorted(status for status, _ in rows) == [200, 201]
    assert rows[0][1]["id"] == rows[1][1]["id"]
    assert rows[0][1]["external_chat_id"] is None


def test_conversation_patch_and_assign_use_cas(client, conversation_setup):
    setup = conversation_setup
    created = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": setup["connection_id"],
            "contact_id": setup["contact_id"],
        },
        headers=headers(setup["csrf"], "conversation-cas-create"),
    ).json()["data"]
    conversation_id = created["id"]

    missing_if_match = client.patch(
        f"/api/v1/conversations/{conversation_id}",
        json={"archived": True},
        headers=headers(setup["csrf"], "conversation-cas-missing"),
    )
    assert missing_if_match.status_code == 428

    updated = client.patch(
        f"/api/v1/conversations/{conversation_id}",
        json={"archived": True, "starred": True},
        headers=headers(
            setup["csrf"],
            "conversation-cas-update",
            **{"If-Match": '"1"'},
        ),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["archived"] is True
    assert updated.json()["data"]["starred"] is True
    assert updated.json()["data"]["version"] == 2

    stale = client.patch(
        f"/api/v1/conversations/{conversation_id}",
        json={"archived": False},
        headers=headers(
            setup["csrf"],
            "conversation-cas-stale",
            **{"If-Match": '"1"'},
        ),
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"

    assigned = client.post(
        f"/api/v1/conversations/{conversation_id}/assign",
        json={"membership_id": setup["assignee_id"]},
        headers=headers(
            setup["csrf"],
            "conversation-assign",
            **{"If-Match": '"2"'},
        ),
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["data"]["assigned_membership_id"] == setup["assignee_id"]
    assert assigned.json()["data"]["version"] == 3

    filtered = client.get(
        "/api/v1/conversations",
        params={"archived": True, "starred": True, "unread": False},
    )
    assert [row["id"] for row in filtered.json()["data"]] == [conversation_id]

    cross_member = client.post(
        f"/api/v1/conversations/{conversation_id}/assign",
        json={"membership_id": setup["other_member_id"]},
        headers=headers(
            setup["csrf"],
            "conversation-assign-cross",
            **{"If-Match": '"3"'},
        ),
    )
    assert cross_member.status_code == 404


def test_message_pagination_and_detail(client, conversation_setup, add_messages):
    setup = conversation_setup
    conversation = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": setup["connection_id"],
            "contact_id": setup["contact_id"],
        },
        headers=headers(setup["csrf"], "conversation-message-create"),
    ).json()["data"]
    messages = add_messages(
        tenant_id=setup["tenant"]["id"],
        conversation_id=conversation["id"],
        connection_id=setup["connection_id"],
        rows=[
            (1, "inbound", "first"),
            (2, "outbound", "second"),
            (3, "inbound", "third"),
        ],
    )

    first_page = client.get(
        f"/api/v1/conversations/{conversation['id']}/messages",
        params={"limit": 2},
    )
    assert first_page.status_code == 200, first_page.text
    assert [row["body"] for row in first_page.json()["data"]] == ["first", "second"]
    assert first_page.json()["page"]["next_cursor"] == messages[1]["id"]

    second_page = client.get(
        f"/api/v1/conversations/{conversation['id']}/messages",
        params={"limit": 2, "cursor": first_page.json()["page"]["next_cursor"]},
    )
    assert [row["body"] for row in second_page.json()["data"]] == ["third"]

    invalid_cursor = client.get(
        f"/api/v1/conversations/{conversation['id']}/messages",
        params={"cursor": _UNKNOWN_ID},
    )
    assert invalid_cursor.status_code == 400
    assert invalid_cursor.json()["error"]["code"] == "INVALID_REQUEST"

    detail = client.get(f"/api/v1/messages/{messages[0]['id']}")
    assert detail.status_code == 200
    assert detail.json()["data"]["body"] == "first"


def test_member_read_cursors_are_independent_and_monotonic(
    client,
    conversation_setup,
    add_messages,
    login_in_tenant,
):
    setup = conversation_setup
    conversation = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": setup["connection_id"],
            "contact_id": setup["contact_id"],
        },
        headers=headers(setup["csrf"], "conversation-read-create"),
    ).json()["data"]
    messages = add_messages(
        tenant_id=setup["tenant"]["id"],
        conversation_id=conversation["id"],
        connection_id=setup["connection_id"],
        rows=[
            (1, "inbound", "one"),
            (2, "outbound", "two"),
            (3, "inbound", "three"),
        ],
    )

    initial = client.get(f"/api/v1/conversations/{conversation['id']}")
    assert initial.json()["data"]["unread_count"] == 2
    assert [
        row["id"]
        for row in client.get("/api/v1/conversations", params={"unread": True}).json()["data"]
    ] == [conversation["id"]]

    second_conversation = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": setup["secondary_connection_id"],
            "contact_id": setup["secondary_contact_id"],
        },
        headers=headers(setup["csrf"], "conversation-read-secondary"),
    ).json()["data"]
    other_message = add_messages(
        tenant_id=setup["tenant"]["id"],
        conversation_id=second_conversation["id"],
        connection_id=setup["secondary_connection_id"],
        rows=[(1, "inbound", "other conversation")],
    )[0]
    outside = client.post(
        f"/api/v1/conversations/{conversation['id']}/read",
        json={"last_message_id": other_message["id"]},
        headers=headers(setup["csrf"], "conversation-read-outside"),
    )
    assert outside.status_code == 404

    read_first = client.post(
        f"/api/v1/conversations/{conversation['id']}/read",
        json={"last_message_id": messages[0]["id"]},
        headers=headers(setup["csrf"], "conversation-read-first"),
    )
    assert read_first.status_code == 204
    assert (
        client.get(f"/api/v1/conversations/{conversation['id']}").json()["data"]["unread_count"]
        == 1
    )

    read_third = client.post(
        f"/api/v1/conversations/{conversation['id']}/read",
        json={"last_message_id": messages[2]["id"]},
        headers=headers(setup["csrf"], "conversation-read-third"),
    )
    assert read_third.status_code == 204

    older = client.post(
        f"/api/v1/conversations/{conversation['id']}/read",
        json={"last_message_id": messages[0]["id"]},
        headers=headers(setup["csrf"], "conversation-read-older"),
    )
    assert older.status_code == 204
    assert (
        client.get(f"/api/v1/conversations/{conversation['id']}").json()["data"]["unread_count"]
        == 0
    )
    assert [
        row["id"]
        for row in client.get("/api/v1/conversations", params={"unread": True}).json()["data"]
    ] == [second_conversation["id"]]

    second = login_in_tenant(
        setup["tenant"],
        codes=_PERMISSIONS,
        login_name=f"reader-{uuid.uuid4().hex[:8]}",
    )
    assert second["member_id"] != setup["member_id"]
    assert (
        client.get(f"/api/v1/conversations/{conversation['id']}").json()["data"]["unread_count"]
        == 2
    )
    second_read = client.post(
        f"/api/v1/conversations/{conversation['id']}/read",
        json={"last_message_id": messages[2]["id"]},
        headers=headers(second["csrf"], "conversation-read-second"),
    )
    assert second_read.status_code == 204
    assert (
        client.get(f"/api/v1/conversations/{conversation['id']}").json()["data"]["unread_count"]
        == 0
    )


def test_cross_tenant_conversation_and_message_are_hidden(
    client, conversation_setup, login_in_tenant, add_messages
):
    setup = conversation_setup
    conversation = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": setup["connection_id"],
            "contact_id": setup["contact_id"],
        },
        headers=headers(setup["csrf"], "conversation-isolation-create"),
    ).json()["data"]
    messages = add_messages(
        tenant_id=setup["tenant"]["id"],
        conversation_id=conversation["id"],
        connection_id=setup["connection_id"],
        rows=[(1, "inbound", "tenant-private")],
    )
    other = login_in_tenant(
        setup["other_tenant"],
        codes=_PERMISSIONS,
        login_name=f"other-{uuid.uuid4().hex[:8]}",
    )

    assert client.get(f"/api/v1/conversations/{conversation['id']}").status_code == 404
    assert client.get(f"/api/v1/conversations/{conversation['id']}/messages").status_code == 404
    assert (
        client.post(
            f"/api/v1/conversations/{conversation['id']}/read",
            json={"last_message_id": _UNKNOWN_ID},
            headers=headers(other["csrf"], "conversation-isolation-read"),
        ).status_code
        == 404
    )
    assert client.get(f"/api/v1/messages/{messages[0]['id']}").status_code == 404



def test_assign_conversation_without_if_match_is_428(client, conversation_setup):
    """POST /conversations/{id}/assign 缺 If-Match → 428；带正确版本 → 200。

    此前这一格只有读 lock 的声明检查（"428" in schema[...]），没有行为断言；
    api.py 的 assign_conversation 在进入 service 之前调 _if_match_version，
    所以缺头必须在版本检查处失败，不能被成员/状态守卫抢成 404/409。
    """

    setup = conversation_setup
    created = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": setup["connection_id"],
            "contact_id": setup["contact_id"],
        },
        headers=headers(setup["csrf"], "conversation-assign-428-create"),
    ).json()["data"]
    url = f"/api/v1/conversations/{created['id']}/assign"
    body = {"membership_id": setup["assignee_id"]}

    missing = client.post(
        url,
        json=body,
        headers=headers(setup["csrf"], "conversation-assign-428"),
    )
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    assigned = client.post(
        url,
        json=body,
        headers=headers(
            setup["csrf"],
            "conversation-assign-428-ok",
            **{"If-Match": '"1"'},
        ),
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["data"]["assigned_membership_id"] == setup["assignee_id"]
    assert assigned.json()["data"]["version"] == 2


def test_assign_conversation_stale_if_match_is_409(client, conversation_setup):
    """assign 带过期 If-Match → 409 VERSION_CONFLICT（conversations/service.py:420）。

    CAS 用例只覆盖了成功（200）和跨成员（404），这一格是版本过期的 409。
    """

    setup = conversation_setup
    created = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": setup["connection_id"],
            "contact_id": setup["contact_id"],
        },
        headers=headers(setup["csrf"], "assign-stale-create"),
    )
    assert created.status_code == 201, created.text
    conversation_id = created.json()["data"]["id"]

    stale = client.post(
        f"/api/v1/conversations/{conversation_id}/assign",
        json={"membership_id": setup["assignee_id"]},
        headers=headers(
            setup["csrf"], "assign-stale-key", **{"If-Match": '"99"'}
        ),
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"

    current = client.post(
        f"/api/v1/conversations/{conversation_id}/assign",
        json={"membership_id": setup["assignee_id"]},
        headers=headers(
            setup["csrf"], "assign-current-key", **{"If-Match": '"1"'}
        ),
    )
    assert current.status_code == 200, current.text


def test_attachment_ticket_for_text_message_is_409(
    client, conversation_setup, add_messages, db_engine
):
    """非 media 消息带未就绪附件 → 409 DOWNLOAD_FILE_NOT_READY（files/downloads.py:316）。

    同一函数里「消息或附件行不存在」先走 404，所以必须先插入一行 status!=ready
    的 attachment，才能命中 `message.kind != "media"` 这一层。
    """

    setup = conversation_setup
    created = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": setup["connection_id"],
            "contact_id": setup["contact_id"],
        },
        headers=headers(setup["csrf"], "attach-text-create"),
    )
    assert created.status_code == 201, created.text
    conversation_id = created.json()["data"]["id"]
    messages = add_messages(
        tenant_id=setup["tenant"]["id"],
        conversation_id=conversation_id,
        connection_id=setup["connection_id"],
        rows=[(1, "inbound", "纯文本消息")],
    )
    message_id = messages[0]["id"]

    with Session(db_engine) as session:
        message = session.get(Message, (setup["tenant"]["id"], message_id))
        assert message is not None
        message.kind = "media"
        session.add(
            MessageAttachment(
                tenant_id=setup["tenant"]["id"],
                message_id=message_id,
                media_type="image",
                status="pending_fetch",
                file_id=None,
            )
        )
        session.commit()

    blocked = client.post(
        f"/api/v1/messages/{message_id}/attachment-tickets",
        headers=headers(setup["csrf"], "attach-text-ticket"),
    )
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["error"]["code"] == "DOWNLOAD_FILE_NOT_READY"
