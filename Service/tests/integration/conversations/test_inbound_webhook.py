"""T04-A/F06.01 Evolution messages.upsert 入站归一化与幂等。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.integrations.providers.base import ProviderEvent
from app.modules.connections.models import BusinessConnection, ConnectionEventInbox
from app.modules.conversations import service as conversation_service
from app.modules.conversations.models import (
    Contact,
    ContactIdentity,
    Conversation,
    Message,
)

_WEBHOOK_HEADERS = {"X-WA-Webhook-Token": "webhook-secret"}


def _event_at(offset_seconds: int = 0) -> str:
    return (
        (datetime(2026, 10, 23, 6, 10, tzinfo=UTC) + timedelta(seconds=offset_seconds))
        .isoformat()
        .replace("+00:00", "Z")
    )


def _payload(
    *,
    instance: str,
    remote_jid: str,
    message_id: str,
    text: str,
    timestamp: int = 1_760_000_000,
    from_me: bool | int = False,
    extended_text: bool = False,
    date_time: str | None = None,
) -> dict[str, Any]:
    message = {"extendedTextMessage": {"text": text}} if extended_text else {"conversation": text}
    return {
        "event": "messages.upsert",
        "instance": instance,
        "date_time": date_time or _event_at(),
        "data": {
            "key": {
                "remoteJid": remote_jid,
                "fromMe": from_me,
                "id": message_id,
            },
            "pushName": "Evolution Inbound",
            "message": message,
            "messageTimestamp": timestamp,
        },
    }


def _post(client, connection_id: str, payload: dict[str, Any]):
    return client.post(
        f"/api/v1/webhooks/provider/{connection_id}",
        json=payload,
        headers=_WEBHOOK_HEADERS,
    )


def _count(db_engine, model) -> int:
    with Session(db_engine) as session:
        return int(session.execute(select(func.count()).select_from(model)).scalar_one())


def _tenant_count(db_engine, model, tenant_id: str) -> int:
    with Session(db_engine) as session:
        return int(
            session.execute(
                select(func.count()).select_from(model).where(model.tenant_id == tenant_id)
            ).scalar_one()
        )


@pytest.mark.parametrize(
    ("remote_jid", "identity_type", "extended_text"),
    [
        ("9988776655443322@lid", "lid", False),
        ("8613812345678@s.whatsapp.net", "msisdn", True),
    ],
)
def test_messages_upsert_normalizes_lid_and_msisdn_text(
    client,
    conversation_setup,
    configure_inbound_adapter,
    db_engine,
    remote_jid,
    identity_type,
    extended_text,
):
    setup = conversation_setup
    message_id = f"wamid.{uuid4().hex}"
    response = _post(
        client,
        setup["connection_id"],
        _payload(
            instance=setup["instance"],
            remote_jid=remote_jid,
            message_id=message_id,
            text=f"{identity_type} inbound",
            extended_text=extended_text,
        ),
    )
    assert response.status_code == 200, response.text

    with Session(db_engine) as session:
        identity = session.execute(
            select(ContactIdentity).where(
                ContactIdentity.tenant_id == setup["tenant"]["id"],
                ContactIdentity.identity_type == identity_type,
                ContactIdentity.external_id == remote_jid.split("@", 1)[0],
            )
        ).scalar_one()
        contact = session.get(Contact, (setup["tenant"]["id"], identity.contact_id))
        conversation = session.execute(
            select(Conversation).where(
                Conversation.tenant_id == setup["tenant"]["id"],
                Conversation.connection_id == setup["connection_id"],
                Conversation.contact_id == identity.contact_id,
            )
        ).scalar_one()
        message = session.execute(
            select(Message).where(
                Message.tenant_id == setup["tenant"]["id"],
                Message.connection_id == setup["connection_id"],
                Message.external_message_id == message_id,
            )
        ).scalar_one()
    assert contact is not None
    assert contact.display_name == "Evolution Inbound"
    assert contact.source == "evolution_inbound"
    if identity_type == "msisdn":
        assert contact.phone_e164 == "+8613812345678"
    else:
        assert contact.phone_e164 is None
    assert conversation.external_chat_id == remote_jid
    assert conversation.last_message_seq == 1
    assert message.seq == 1
    assert message.direction == "inbound"
    assert message.kind == "text"
    assert message.body == f"{identity_type} inbound"

    listed = client.get(
        "/api/v1/conversations",
        params={"connection_id": setup["connection_id"]},
    )
    assert listed.status_code == 200
    assert len(listed.json()["data"]) == 1
    assert listed.json()["data"][0]["unread_count"] == 1


def test_exact_webhook_replay_is_inbox_deduplicated(
    client,
    conversation_setup,
    configure_inbound_adapter,
    db_engine,
):
    setup = conversation_setup
    payload = _payload(
        instance=setup["instance"],
        remote_jid="8613911111111@s.whatsapp.net",
        message_id=f"wamid.{uuid4().hex}",
        text="once",
    )
    contacts_before = _tenant_count(db_engine, Contact, setup["tenant"]["id"])
    assert _post(client, setup["connection_id"], payload).status_code == 200
    assert _post(client, setup["connection_id"], payload).status_code == 200
    assert _count(db_engine, ConnectionEventInbox) == 1
    assert _tenant_count(db_engine, Contact, setup["tenant"]["id"]) == contacts_before + 1
    assert _count(db_engine, ContactIdentity) == 1
    assert _count(db_engine, Conversation) == 1
    assert _count(db_engine, Message) == 1


def test_same_external_message_id_with_different_timestamps_is_idempotent(
    client,
    conversation_setup,
    configure_inbound_adapter,
    db_engine,
):
    setup = conversation_setup
    message_id = f"wamid.{uuid4().hex}"
    first = _payload(
        instance=setup["instance"],
        remote_jid="8613922222222@s.whatsapp.net",
        message_id=message_id,
        text="same message",
        date_time=_event_at(0),
    )
    replay_with_new_timestamp = {
        **first,
        "date_time": _event_at(30),
    }
    assert _post(client, setup["connection_id"], first).status_code == 200
    assert _post(client, setup["connection_id"], replay_with_new_timestamp).status_code == 200
    assert _count(db_engine, ConnectionEventInbox) == 2
    assert _count(db_engine, Conversation) == 1
    assert _count(db_engine, Message) == 1


def test_concurrent_replays_with_different_timestamps_keep_one_message(
    client,
    conversation_setup,
    configure_inbound_adapter,
    db_engine,
):
    setup = conversation_setup
    message_id = f"wamid.{uuid4().hex}"
    payloads = [
        _payload(
            instance=setup["instance"],
            remote_jid="8613933333333@s.whatsapp.net",
            message_id=message_id,
            text="race",
            date_time=_event_at(offset),
        )
        for offset in (60, 120)
    ]

    def _send(payload: dict[str, Any]):
        return _post(client, setup["connection_id"], payload)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(_send, payloads))
    assert [response.status_code for response in responses] == [200, 200]
    assert _count(db_engine, ConnectionEventInbox) == 2
    assert _count(db_engine, Conversation) == 1
    assert _count(db_engine, Message) == 1
    with Session(db_engine) as session:
        conversation = session.execute(select(Conversation)).scalar_one()
    assert conversation.last_message_seq == 1


def test_same_identity_across_two_connections_is_upserted_once(
    conversation_setup,
    db_engine,
    monkeypatch,
):
    setup = conversation_setup
    remote_jid = "8613966666666@s.whatsapp.net"
    contacts_before = _tenant_count(db_engine, Contact, setup["tenant"]["id"])
    barrier = Barrier(2)
    original = conversation_service._contact_for_identity

    def _synchronized_identity(*args, **kwargs):
        barrier.wait(timeout=10)
        return original(*args, **kwargs)

    monkeypatch.setattr(
        conversation_service,
        "_contact_for_identity",
        _synchronized_identity,
    )

    def _ingest(connection_id: str, message_id: str):
        event = ProviderEvent(
            event="messages.upsert",
            instance="instance",
            provider_event_at=datetime(2026, 10, 23, 6, 10),
            payload=_payload(
                instance="instance",
                remote_jid=remote_jid,
                message_id=message_id,
                text=message_id,
            ),
        )
        with Session(db_engine) as session:
            connection = session.get(
                BusinessConnection,
                (setup["tenant"]["id"], connection_id),
            )
            assert connection is not None
            row = conversation_service.ingest_inbound_text(
                session,
                setup["tenant"]["id"],
                connection,
                event,
            )
            session.commit()
            return row

    payloads = [
        (setup["connection_id"], f"wamid.{uuid4().hex}"),
        (setup["secondary_connection_id"], f"wamid.{uuid4().hex}"),
    ]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda args: _ingest(*args), payloads))
    assert all(result is not None for result in results)
    assert _count(db_engine, Conversation) == 2
    assert _count(db_engine, Message) == 2
    assert _tenant_count(db_engine, Contact, setup["tenant"]["id"]) == contacts_before + 1
    with Session(db_engine) as session:
        identities = (
            session.execute(
                select(ContactIdentity).where(
                    ContactIdentity.tenant_id == setup["tenant"]["id"],
                    ContactIdentity.identity_type == "msisdn",
                    ContactIdentity.external_id == remote_jid.removesuffix("@s.whatsapp.net"),
                )
            )
            .scalars()
            .all()
        )
    assert len(identities) == 1


def test_group_from_me_and_non_text_events_do_not_create_inbound_rows(
    client,
    conversation_setup,
    configure_inbound_adapter,
    db_engine,
):
    setup = conversation_setup
    unsupported = [
        _payload(
            instance=setup["instance"],
            remote_jid="120363000000000000@g.us",
            message_id=f"wamid.{uuid4().hex}",
            text="group",
        ),
        _payload(
            instance=setup["instance"],
            remote_jid="8613944444444@s.whatsapp.net",
            message_id=f"wamid.{uuid4().hex}",
            text="mine",
            from_me=1,
        ),
        {
            **_payload(
                instance=setup["instance"],
                remote_jid="8613955555555@s.whatsapp.net",
                message_id=f"wamid.{uuid4().hex}",
                text="ignored",
            ),
            "data": {
                "key": {
                    "remoteJid": "8613955555555@s.whatsapp.net",
                    "fromMe": False,
                    "id": f"wamid.{uuid4().hex}",
                },
                "message": {"imageMessage": {"url": "https://provider.invalid/image"}},
                "messageTimestamp": 1_760_000_000,
            },
        },
    ]
    for payload in unsupported:
        assert _post(client, setup["connection_id"], payload).status_code == 200
    assert _count(db_engine, Conversation) == 0
    assert _count(db_engine, Message) == 0
