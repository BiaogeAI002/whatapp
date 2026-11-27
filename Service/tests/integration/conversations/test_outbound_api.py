"""T04-B/F06.02A 文本回复依据、发送意图和最小额度预留。"""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_app
from app.modules.conversations.models import (
    Contact,
    Conversation,
    QuotaBucket,
    QuotaReservation,
)

PERMISSIONS = (
    "messages.read",
    "messages.send",
    "conversations.create",
    "conversations.update",
    "conversations.assign",
)


def _headers(csrf: str, key: str | None = None) -> dict[str, str]:
    result = {"Origin": "http://testserver", "X-CSRF-Token": csrf}
    if key is not None:
        result["Idempotency-Key"] = key
    return result


def _body(
    basis_id: str,
    *,
    client_message_id: str | None = None,
    text: str = "您好，已经收到您的消息。",
) -> dict:
    return {
        "client_message_id": client_message_id or str(uuid.uuid4()),
        "kind": "text",
        "text": text,
        "purpose": "service",
        "business_basis": {
            "type": "inbound_reply",
            "id": basis_id,
        },
    }


def test_outbound_routes_require_m_session(client):
    response = client.get(
        f"/api/v1/conversations/{uuid.uuid4()}/reply-bases",
        headers=_headers("csrf", "outbound-auth-123456"),
    )
    assert response.status_code == 401, (
        "GET",
        f"/api/v1/conversations/{uuid.uuid4()}/reply-bases",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"

    response = client.post(
        f"/api/v1/conversations/{uuid.uuid4()}/messages",
        json=_body(str(uuid.uuid4())),
        headers=_headers("csrf", "outbound-auth-123456"),
    )
    assert response.status_code == 401, (
        "POST",
        f"/api/v1/conversations/{uuid.uuid4()}/messages",
        response.text,
    )
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"


def test_send_requires_messages_send_permission(
    client,
    outbound_ready,
    login_in_tenant,
):
    actor = login_in_tenant(
        outbound_ready["tenant"],
        codes=("messages.read", "conversations.create"),
        login_name=f"read-only-{uuid.uuid4().hex[:8]}",
    )
    response = client.post(
        f"/api/v1/conversations/{outbound_ready['conversation']['id']}/messages",
        json=_body(outbound_ready["basis_id"]),
        headers=_headers(actor["csrf"], "outbound-permission-denied"),
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_openapi_freezes_text_only_m_send_contract():
    schema = create_app(Settings(app_env="test")).openapi()
    reply_path = schema["paths"]["/api/v1/conversations/{id}/reply-bases"]["get"]
    send_path = schema["paths"]["/api/v1/conversations/{id}/messages"]["post"]
    assert reply_path["security"] == [{"M": []}]
    assert send_path["security"] == [{"M": []}]
    assert "202" in send_path["responses"]
    assertion = next(
        parameter
        for parameter in send_path["parameters"]
        if parameter["name"] == "Idempotency-Key"
    )
    assert assertion["required"] is True
    request_schema = schema["components"]["schemas"]["SendTextMessageRequest"]
    assert request_schema["additionalProperties"] is False
    assert request_schema["properties"]["kind"]["const"] == "text"
    assert request_schema["properties"]["purpose"]["const"] == "service"
    basis_schema = schema["components"]["schemas"]["InboundReplyBasis"]
    assert basis_schema["additionalProperties"] is False
    assert basis_schema["properties"]["type"]["const"] == "inbound_reply"


def test_reply_bases_return_trusted_inbound_text_only(
    client,
    outbound_ready,
):
    path = (
        f"/api/v1/conversations/{outbound_ready['conversation']['id']}"
        "/reply-bases"
    )
    response = client.get(path)
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    assert result["conversation_id"] == outbound_ready["conversation"]["id"]
    assert result["connection_ready"] is True
    assert result["allowed_purposes"] == ["service"]
    assert result["bases"] == [
        {
            "type": "inbound_reply",
            "id": outbound_ready["basis_id"],
            "body_preview": "客户询问服务",
            "occurred_at": result["bases"][0]["occurred_at"],
        }
    ]


def test_send_creates_queued_message_and_reserves_one_quota_unit(
    client,
    outbound_ready,
    db_engine,
):
    client_message_id = str(uuid.uuid4())
    response = client.post(
        f"/api/v1/conversations/{outbound_ready['conversation']['id']}/messages",
        json=_body(
            outbound_ready["basis_id"],
            client_message_id=client_message_id,
            text="收到，我来为您处理。",
        ),
        headers=_headers(outbound_ready["csrf"], "outbound-send-create"),
    )
    assert response.status_code == 202, response.text
    message = response.json()["data"]
    assert message["direction"] == "outbound"
    assert message["kind"] == "text"
    assert message["body"] == "收到，我来为您处理。"
    assert message["status"] == "queued"
    assert message["external_message_id"] is None

    with Session(db_engine) as session:
        bucket = session.execute(
            select(QuotaBucket).where(
                QuotaBucket.tenant_id == outbound_ready["tenant"]["id"],
                QuotaBucket.metric == "messages",
            )
        ).scalar_one()
        reservation = session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == outbound_ready["tenant"]["id"],
                QuotaReservation.operation_id == message["id"],
            )
        ).scalar_one()
    assert bucket.reserved == 1
    assert bucket.consumed == 0
    assert reservation.status == "reserved"
    assert reservation.units == 1


def test_same_client_id_and_intent_is_idempotent(
    client,
    outbound_ready,
    db_engine,
):
    client_message_id = str(uuid.uuid4())
    body = _body(
        outbound_ready["basis_id"],
        client_message_id=client_message_id,
        text="同一条幂等消息",
    )
    first = client.post(
        f"/api/v1/conversations/{outbound_ready['conversation']['id']}/messages",
        json=body,
        headers=_headers(outbound_ready["csrf"], "outbound-idempotent-1"),
    )
    second = client.post(
        f"/api/v1/conversations/{outbound_ready['conversation']['id']}/messages",
        json=body,
        headers=_headers(outbound_ready["csrf"], "outbound-idempotent-2"),
    )
    assert first.status_code == second.status_code == 202
    assert first.json()["data"]["id"] == second.json()["data"]["id"]
    with Session(db_engine) as session:
        bucket = session.execute(select(QuotaBucket)).scalar_one()
    assert bucket.reserved == 1

    conflict = client.post(
        f"/api/v1/conversations/{outbound_ready['conversation']['id']}/messages",
        json={**body, "text": "相同 client id，不同内容"},
        headers=_headers(outbound_ready["csrf"], "outbound-idempotent-3"),
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "STATE_CONFLICT"


def test_cross_conversation_basis_is_hidden(
    client,
    outbound_ready,
    add_messages,
    db_engine,
):
    second = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": outbound_ready["secondary_connection_id"],
            "contact_id": outbound_ready["secondary_contact_id"],
        },
        headers=_headers(outbound_ready["csrf"], "outbound-second-create"),
    ).json()["data"]
    with Session(db_engine) as session:
        conversation = session.get(
            Conversation,
            (outbound_ready["tenant"]["id"], second["id"]),
        )
        assert conversation is not None
        conversation.external_chat_id = "8613900000000@s.whatsapp.net"
        session.commit()
    foreign_basis = add_messages(
        tenant_id=outbound_ready["tenant"]["id"],
        conversation_id=second["id"],
        connection_id=outbound_ready["secondary_connection_id"],
        rows=[(1, "inbound", "另一个会话")],
    )[0]
    response = client.post(
        f"/api/v1/conversations/{outbound_ready['conversation']['id']}/messages",
        json=_body(foreign_basis["id"]),
        headers=_headers(outbound_ready["csrf"], "outbound-cross-basis"),
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


@pytest.mark.parametrize(
    ("mutation", "expected_message"),
    [
        ("connection", "连接当前不可发送"),
        ("contact", "联系人已停止接收消息"),
    ],
)
def test_send_rechecks_current_connection_and_contact_state(
    client,
    outbound_ready,
    db_engine,
    mutation,
    expected_message,
):
    with Session(db_engine) as session:
        if mutation == "connection":
            from app.modules.connections.models import BusinessConnection

            row = session.get(
                BusinessConnection,
                (outbound_ready["tenant"]["id"], outbound_ready["connection_id"]),
            )
            assert row is not None
            row.status = "degraded"
        else:
            row = session.get(
                Contact,
                (outbound_ready["tenant"]["id"], outbound_ready["contact_id"]),
            )
            assert row is not None
            row.suppressed = True
        session.commit()

    response = client.post(
        f"/api/v1/conversations/{outbound_ready['conversation']['id']}/messages",
        json=_body(outbound_ready["basis_id"]),
        headers=_headers(outbound_ready["csrf"], f"outbound-state-{mutation}"),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "STATE_CONFLICT"
    assert response.json()["error"]["message"] == expected_message


def test_send_without_quota_bucket_returns_explicit_conflict(
    client,
    conversation_setup,
    add_messages,
    db_engine,
):
    setup = conversation_setup
    conversation = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": setup["connection_id"],
            "contact_id": setup["contact_id"],
        },
        headers=_headers(setup["csrf"], "outbound-no-quota-create"),
    ).json()["data"]
    with Session(db_engine) as session:
        row = session.get(Conversation, (setup["tenant"]["id"], conversation["id"]))
        assert row is not None
        row.external_chat_id = "8613800000000@s.whatsapp.net"
        session.commit()
    basis = add_messages(
        tenant_id=setup["tenant"]["id"],
        conversation_id=conversation["id"],
        connection_id=setup["connection_id"],
        rows=[(1, "inbound", "没有额度桶")],
    )[0]
    response = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        json=_body(basis["id"]),
        headers=_headers(setup["csrf"], "outbound-no-quota-send"),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "QUOTA_NOT_CONFIGURED"
