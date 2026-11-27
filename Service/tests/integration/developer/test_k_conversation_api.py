"""T05-C K identity: scoped conversation and message reads."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_app
from app.modules.conversations.models import (
    Contact,
    Conversation,
    Message,
    MessageAttachment,
)
from app.modules.developer.models import ApiRequest

ORIGIN = {"Origin": "http://testserver"}
K_MANAGER_PERMISSIONS = (
    "api_keys.read",
    "api_keys.create",
    "connections.read",
    "messages.read",
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _mutation_headers(csrf: str, key: str) -> dict[str, str]:
    return {
        **ORIGIN,
        "X-CSRF-Token": csrf,
        "Idempotency-Key": key,
    }


def _create_key(
    client,
    actor: dict,
    connection_id: str,
    scopes: list[str],
    key: str,
) -> dict:
    response = client.post(
        "/api/v1/api-keys",
        json={
            "name": f"{scopes[0]} key",
            "scopes": scopes,
            "resource_scope": {"connection_ids": [connection_id]},
            "expires_at": (
                datetime.now(UTC) + timedelta(days=1)
            ).isoformat().replace("+00:00", "Z"),
        },
        headers=_mutation_headers(actor["csrf"], key),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


@pytest.fixture()
def k_conversation_setup(
    client,
    db_engine,
    developer_operator,
    make_tenant,
    make_developer_connections,
):
    tenant = make_tenant()
    actor = developer_operator(
        tenant=tenant,
        codes=K_MANAGER_PERMISSIONS,
    )
    connections = make_developer_connections(tenant["id"], count=2)
    other_tenant = make_tenant()
    other_connection = make_developer_connections(other_tenant["id"], count=1)[0]

    now = _now()
    with Session(db_engine) as session:
        contacts = [
            Contact(
                tenant_id=tenant["id"],
                phone_e164=f"+86138{index}{uuid.uuid4().int % 10**7:07d}",
                display_name=f"K Contact {index}",
                source="provider",
                suppressed=False,
            )
            for index in (1, 2)
        ]
        other_contact = Contact(
            tenant_id=other_tenant["id"],
            phone_e164=f"+86139{uuid.uuid4().int % 10**8:08d}",
            display_name="Other K Contact",
            source="provider",
            suppressed=False,
        )
        session.add_all([*contacts, other_contact])
        session.flush()
        conversations = [
            Conversation(
                tenant_id=tenant["id"],
                connection_id=connection["id"],
                contact_id=contact.id,
                external_chat_id=f"1555000{index}@s.whatsapp.net",
                last_message_at=now,
                last_inbound_at=now,
                last_message_seq=1,
                archived=False,
                starred=index == 1,
            )
            for index, (connection, contact) in enumerate(
                zip(connections, contacts, strict=True),
                start=1,
            )
        ]
        other_conversation = Conversation(
            tenant_id=other_tenant["id"],
            connection_id=other_connection["id"],
            contact_id=other_contact.id,
            external_chat_id="1555999@s.whatsapp.net",
            last_message_at=now,
            last_inbound_at=now,
            last_message_seq=1,
            archived=False,
            starred=False,
        )
        session.add_all([*conversations, other_conversation])
        session.flush()
        messages = [
            Message(
                tenant_id=tenant["id"],
                conversation_id=conversation.id,
                connection_id=conversation.connection_id,
                seq=1,
                direction="inbound",
                kind="text",
                body=f"private body {index}",
                external_message_id=f"k-message-{index}-{uuid.uuid4().hex}",
                occurred_at=now,
            )
            for index, conversation in enumerate(conversations, start=1)
        ]
        other_message = Message(
            tenant_id=other_tenant["id"],
            conversation_id=other_conversation.id,
            connection_id=other_conversation.connection_id,
            seq=1,
            direction="inbound",
            kind="text",
            body="other tenant body",
            external_message_id=f"k-message-other-{uuid.uuid4().hex}",
            occurred_at=now,
        )
        session.add_all([*messages, other_message])
        session.commit()
        conversation_rows = [
            {
                "id": conversation.id,
                "connection_id": conversation.connection_id,
                "message_id": message.id,
                "contact_id": conversation.contact_id,
                "phone": contact.phone_e164,
                "external_chat_id": conversation.external_chat_id,
            }
            for conversation, contact, message in zip(
                conversations,
                contacts,
                messages,
                strict=True,
            )
        ]
        other_row = {
            "id": other_conversation.id,
            "connection_id": other_conversation.connection_id,
            "message_id": other_message.id,
        }

    messages_key = _create_key(
        client,
        actor,
        conversation_rows[0]["connection_id"],
        ["messages.read"],
        "k-conversation-messages-key",
    )
    connections_key = _create_key(
        client,
        actor,
        conversation_rows[0]["connection_id"],
        ["connections.read"],
        "k-conversation-connections-key",
    )
    combined_key = _create_key(
        client,
        actor,
        conversation_rows[0]["connection_id"],
        ["connections.read", "messages.read"],
        "k-conversation-combined-key",
    )
    return {
        **actor,
        "messages_secret": messages_key["secret"],
        "messages_key_id": messages_key["key"]["id"],
        "connections_secret": connections_key["secret"],
        "combined_secret": combined_key["secret"],
        "conversations": conversation_rows,
        "other_conversation": other_row,
    }


def _k_headers(secret: str, **extra: str) -> dict[str, str]:
    return {"X-API-Key": secret, **extra}


def test_messages_key_reads_only_scoped_conversations_and_messages(
    client,
    k_conversation_setup,
):
    client.cookies.clear()
    setup = k_conversation_setup
    allowed, outside = setup["conversations"]

    listed = client.get(
        "/api/v1/conversations",
        headers=_k_headers(setup["messages_secret"]),
    )
    assert listed.status_code == 200, listed.text
    assert [row["id"] for row in listed.json()["data"]] == [allowed["id"]]
    assert "unread_count" not in listed.json()["data"][0]
    assert "assigned_membership_id" not in listed.json()["data"][0]
    assert "external_chat_id" not in listed.json()["data"][0]
    assert listed.json()["data"][0]["phone_masked"]

    detail = client.get(
        f"/api/v1/conversations/{allowed['id']}",
        headers=_k_headers(setup["messages_secret"]),
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["id"] == allowed["id"]

    history = client.get(
        f"/api/v1/conversations/{allowed['id']}/messages",
        headers=_k_headers(setup["messages_secret"]),
    )
    assert history.status_code == 200, history.text
    assert history.json()["data"][0]["body"] == "private body 1"
    assert "caption" not in history.json()["data"][0]
    assert "file_id" not in history.json()["data"][0]
    assert "external_message_id" not in history.json()["data"][0]

    message = client.get(
        f"/api/v1/messages/{allowed['message_id']}",
        headers=_k_headers(setup["messages_secret"]),
    )
    assert message.status_code == 200, message.text
    assert "caption" not in message.json()["data"]
    assert "file_id" not in message.json()["data"]
    assert "external_message_id" not in message.json()["data"]

    outside_detail = client.get(
        f"/api/v1/conversations/{outside['id']}",
        headers=_k_headers(setup["messages_secret"]),
    )
    outside_history = client.get(
        f"/api/v1/conversations/{outside['id']}/messages",
        headers=_k_headers(setup["messages_secret"]),
    )
    outside_message = client.get(
        f"/api/v1/messages/{outside['message_id']}",
        headers=_k_headers(setup["messages_secret"]),
    )
    assert outside_detail.status_code == 404
    assert outside_history.status_code == 404
    assert outside_message.status_code == 404


def test_k_message_view_never_contains_attachment(
    client,
    k_conversation_setup,
    db_engine,
):
    setup = k_conversation_setup
    allowed = setup["conversations"][0]
    with Session(db_engine) as session:
        message = session.get(
            Message,
            (setup["tenant"]["id"], allowed["message_id"]),
        )
        assert message is not None
        message.kind = "media"
        message.body = None
        message.caption = "K 不可见附件说明"
        session.add(
            MessageAttachment(
                tenant_id=setup["tenant"]["id"],
                message_id=message.id,
                media_type="image",
                status="pending_fetch",
                file_id=None,
                fetch_attempt=0,
                scan_attempt=0,
                next_retry_at=None,
                lease_until=None,
                lease_generation=0,
                error_code=None,
            )
        )
        session.commit()

    client.cookies.clear()
    response = client.get(
        f"/api/v1/messages/{allowed['message_id']}",
        headers=_k_headers(setup["messages_secret"]),
    )
    assert response.status_code == 200
    assert "attachment" not in response.json()["data"]
    assert "caption" not in response.json()["data"]
    assert "file_id" not in response.json()["data"]


def test_messages_key_rejects_cursor_outside_connection_scope(
    client,
    k_conversation_setup,
):
    client.cookies.clear()
    setup = k_conversation_setup
    outside = setup["conversations"][1]

    response = client.get(
        "/api/v1/conversations",
        params={"cursor": outside["id"]},
        headers=_k_headers(setup["messages_secret"]),
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_REQUEST"


def test_scope_separation_and_member_only_filters(
    client,
    k_conversation_setup,
):
    client.cookies.clear()
    setup = k_conversation_setup

    connections_with_messages = client.get(
        "/api/v1/connections",
        headers=_k_headers(setup["messages_secret"]),
    )
    messages_with_connections = client.get(
        "/api/v1/conversations",
        headers=_k_headers(setup["connections_secret"]),
    )
    unread = client.get(
        "/api/v1/conversations",
        params={"unread": "true"},
        headers=_k_headers(setup["messages_secret"]),
    )
    phone_query = client.get(
        "/api/v1/conversations",
        params={"q": setup["conversations"][0]["phone"]},
        headers=_k_headers(setup["messages_secret"]),
    )
    assert connections_with_messages.status_code == 403
    assert messages_with_connections.status_code == 403
    assert unread.status_code == 403
    assert phone_query.status_code == 200
    assert phone_query.json()["data"] == []

    combined_conversations = client.get(
        "/api/v1/conversations",
        headers=_k_headers(setup["combined_secret"]),
    )
    combined_connections = client.get(
        "/api/v1/connections",
        headers=_k_headers(setup["combined_secret"]),
    )
    assert combined_conversations.status_code == 200
    assert combined_connections.status_code == 200


def test_member_can_still_search_conversation_by_external_chat_id(
    client,
    k_conversation_setup,
):
    setup = k_conversation_setup
    allowed = setup["conversations"][0]
    external_id_prefix = allowed["external_chat_id"].split("@", 1)[0]

    response = client.get(
        "/api/v1/conversations",
        params={"q": external_id_prefix},
    )

    assert response.status_code == 200
    assert [row["id"] for row in response.json()["data"]] == [allowed["id"]]


def test_messages_key_cannot_discover_conversation_by_external_chat_id(
    client,
    k_conversation_setup,
):
    client.cookies.clear()
    setup = k_conversation_setup
    external_id_prefix = setup["conversations"][0]["external_chat_id"].split("@", 1)[0]

    response = client.get(
        "/api/v1/conversations",
        params={"q": external_id_prefix},
        headers=_k_headers(setup["messages_secret"]),
    )

    assert response.status_code == 200
    assert response.json()["data"] == []


def test_messages_key_cannot_write_or_read_reply_bases(
    client,
    k_conversation_setup,
):
    client.cookies.clear()
    setup = k_conversation_setup
    conversation_id = setup["conversations"][0]["id"]
    message_id = setup["conversations"][0]["message_id"]
    headers = _k_headers(
        setup["messages_secret"],
        **{"If-Match": '"1"'},
    )

    response = client.post(
        "/api/v1/conversations",
        json={},
        headers=headers,
    )
    assert response.status_code == 401, (
        "POST",
        "/api/v1/conversations",
        response.text,
    )

    response = client.patch(
        f"/api/v1/conversations/{conversation_id}",
        json={},
        headers=headers,
    )
    assert response.status_code == 401, (
        "PATCH",
        f"/api/v1/conversations/{conversation_id}",
        response.text,
    )

    response = client.post(
        f"/api/v1/conversations/{conversation_id}/assign",
        json={},
        headers=headers,
    )
    assert response.status_code == 401, (
        "POST",
        f"/api/v1/conversations/{conversation_id}/assign",
        response.text,
    )

    response = client.post(
        f"/api/v1/conversations/{conversation_id}/read",
        json={"last_message_id": message_id},
        headers=headers,
    )
    assert response.status_code == 401, (
        "POST",
        f"/api/v1/conversations/{conversation_id}/read",
        response.text,
    )

    response = client.get(
        f"/api/v1/conversations/{conversation_id}/reply-bases",
        headers=headers,
    )
    assert response.status_code == 401, (
        "GET",
        f"/api/v1/conversations/{conversation_id}/reply-bases",
        response.text,
    )

    response = client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={},
        headers=headers,
    )
    assert response.status_code == 401, (
        "POST",
        f"/api/v1/conversations/{conversation_id}/messages",
        response.text,
    )

    response = client.get(
        "/api/v1/api-keys",
        headers=headers,
    )
    assert response.status_code == 401, (
        "GET",
        "/api/v1/api-keys",
        response.text,
    )


def test_k_conversation_reads_are_audited(
    client,
    k_conversation_setup,
    db_engine,
):
    client.cookies.clear()
    setup = k_conversation_setup
    conversation = setup["conversations"][0]
    response = client.get(
        f"/api/v1/conversations/{conversation['id']}/messages",
        headers=_k_headers(setup["messages_secret"]),
    )
    assert response.status_code == 200

    with Session(db_engine) as session:
        row = session.execute(
            select(ApiRequest)
            .where(
                ApiRequest.tenant_id == setup["tenant"]["id"],
                ApiRequest.route == "/api/v1/conversations/{id}/messages",
            )
            .order_by(ApiRequest.created_at.desc())
        ).scalars().first()
    assert row is not None
    assert row.api_key_id == setup["messages_key_id"]
    assert row.status_code == 200
    assert row.trace_id == response.json()["trace_id"]


def test_k_message_view_does_not_expose_manual_reconciliation_eligibility(
    client,
    k_conversation_setup,
):
    client.cookies.clear()
    setup = k_conversation_setup
    message_id = setup["conversations"][0]["message_id"]

    response = client.get(
        f"/api/v1/messages/{message_id}",
        headers=_k_headers(setup["messages_secret"]),
    )

    assert response.status_code == 200, response.text
    assert set(response.json()["data"]) == {
        "id",
        "conversation_id",
        "connection_id",
        "direction",
        "kind",
        "body",
        "occurred_at",
        "status",
        "version",
    }


def test_conversation_openapi_advertises_m_or_k_only_on_read_routes():
    schema = create_app(Settings(app_env="test")).openapi()
    for path in (
        "/api/v1/conversations",
        "/api/v1/conversations/{id}",
        "/api/v1/conversations/{id}/messages",
        "/api/v1/messages/{id}",
    ):
        assert schema["paths"][path]["get"]["security"] == [
            {"M": []},
            {"K": []},
        ]
    assert schema["paths"]["/api/v1/conversations"]["post"]["security"] == [
        {"M": []}
    ]
    assert schema["paths"]["/api/v1/conversations/{id}"]["patch"]["security"] == [
        {"M": []}
    ]
    assert schema["paths"]["/api/v1/conversations/{id}/reply-bases"]["get"][
        "security"
    ] == [{"M": []}]
