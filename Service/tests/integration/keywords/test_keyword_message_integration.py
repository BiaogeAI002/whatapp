"""F09 matching is part of durable inbound message ingestion."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.integrations.providers.base import ProviderEvent
from app.modules.connections.models import BusinessConnection
from app.modules.conversations.service import ingest_inbound_text
from app.modules.keywords.models import KeywordHit

ORIGIN = {"Origin": "http://testserver"}


def test_inbound_text_creates_one_keyword_hit_for_webhook_redelivery(
    client,
    db_engine,
    keyword_setup,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    created = client.post(
        "/api/v1/keyword-rules",
        json={"phrase": "报价", "mode": "contains", "enabled": True},
        headers={
            **ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "Idempotency-Key": "keyword-inbound-rule-001",
        },
    )
    assert created.status_code == 201
    event = ProviderEvent(
        event="messages.upsert",
        instance="keyword-instance",
        provider_event_at=datetime.now(UTC).replace(tzinfo=None),
        payload={
            "data": {
                "key": {
                    "remoteJid": "8613812345678@s.whatsapp.net",
                    "fromMe": False,
                    "id": "keyword-inbound-message-001",
                },
                "pushName": "Keyword inbound",
                "message": {"conversation": "请报价"},
                "messageTimestamp": 1_790_000_000,
            }
        },
    )

    message_ids = []
    for _ in range(2):
        with Session(db_engine) as session:
            connection = session.get(
                BusinessConnection,
                (
                    keyword_setup["tenant"]["id"],
                    keyword_setup["connection_id"],
                ),
            )
            assert connection is not None
            row = ingest_inbound_text(
                session,
                keyword_setup["tenant"]["id"],
                connection,
                event,
            )
            assert row is not None
            message_ids.append(row["id"])
            session.commit()

    with Session(db_engine) as session:
        hit_count = session.execute(
            select(func.count(KeywordHit.id)).where(
                KeywordHit.tenant_id == keyword_setup["tenant"]["id"],
                KeywordHit.message_id == message_ids[0],
            )
        ).scalar_one()
    assert message_ids[0] == message_ids[1]
    assert hit_count == 1


def test_outbound_text_creates_keyword_hit_once(
    client,
    db_engine,
    keyword_setup,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    created = client.post(
        "/api/v1/keyword-rules",
        json={"phrase": "outbound", "mode": "contains", "enabled": True},
        headers={
            **ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "Idempotency-Key": "keyword-outbound-rule-001",
        },
    )
    assert created.status_code == 201
    client_message_id = str(uuid4())
    response = client.post(
        f"/api/v1/conversations/{keyword_setup['conversation_id']}/messages",
        json={
            "client_message_id": client_message_id,
            "kind": "text",
            "text": "outbound keyword reply",
            "purpose": "service",
            "business_basis": {
                "type": "inbound_reply",
                "id": keyword_setup["messages"][0]["id"],
            },
        },
        headers={
            **ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "Idempotency-Key": "keyword-outbound-message-001",
        },
    )
    assert response.status_code == 202, response.text
    with Session(db_engine) as session:
        hit_count = session.execute(
            select(func.count(KeywordHit.id)).where(
                KeywordHit.tenant_id == keyword_setup["tenant"]["id"],
                KeywordHit.message_id == response.json()["data"]["id"],
            )
        ).scalar_one()
    assert hit_count == 1
