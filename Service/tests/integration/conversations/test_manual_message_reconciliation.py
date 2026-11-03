"""F21.02 manual reconciliation eligibility and command acceptance."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.conversations import service
from app.modules.conversations.models import (
    Conversation,
    Message,
    QuotaBucket,
    QuotaReservation,
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _add_unknown_message(
    db_engine,
    setup: dict,
    *,
    reservation_status: str = "reconciliation_required",
) -> dict:
    now = _now()
    message_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        conversation = session.get(
            Conversation,
            (setup["tenant"]["id"], setup["conversation"]["id"]),
        )
        assert conversation is not None
        conversation.last_message_seq += 1
        conversation.last_message_at = now
        message = Message(
            tenant_id=setup["tenant"]["id"],
            id=message_id,
            conversation_id=conversation.id,
            connection_id=setup["connection_id"],
            seq=conversation.last_message_seq,
            direction="outbound",
            kind="text",
            body="人工补账测试消息",
            external_message_id=None,
            occurred_at=now,
            status="unknown",
            client_message_id=str(uuid.uuid4()),
            purpose="service",
            initiator_type="member",
            initiator_id=setup["member_id"],
            business_basis_type="inbound_reply",
            business_basis_id=setup["basis_id"],
            policy_version="manual-reconciliation-test",
            recipient_snapshot_ciphertext="test-ciphertext",
            intent_hash=uuid.uuid4().hex + uuid.uuid4().hex[:32],
        )
        session.add(message)
        bucket = session.execute(
            select(QuotaBucket)
            .where(
                QuotaBucket.tenant_id == setup["tenant"]["id"],
                QuotaBucket.metric == "messages",
            )
            .with_for_update()
        ).scalar_one()
        bucket.reserved += 1
        bucket.version += 1
        session.add(
            QuotaReservation(
                tenant_id=setup["tenant"]["id"],
                metric="messages",
                units=1,
                operation_id=message_id,
                period_start=bucket.period_start,
                status=reservation_status,
                expires_at=now,
            )
        )
        session.commit()
        return {"id": message.id, "version": message.version}


def _set_reservation_status(db_engine, tenant_id: str, message_id: str, status: str) -> None:
    with Session(db_engine) as session:
        reservation = session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == tenant_id,
                QuotaReservation.operation_id == message_id,
                QuotaReservation.metric == "messages",
            )
        ).scalar_one()
        reservation.status = status
        reservation.version += 1
        session.commit()


def test_message_detail_exposes_reconciliation_required(
    client,
    db_engine,
    outbound_ready,
):
    message = _add_unknown_message(db_engine, outbound_ready)

    detail = client.get(f"/api/v1/messages/{message['id']}")

    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["reconciliation_required"] is True
    _set_reservation_status(
        db_engine,
        outbound_ready["tenant"]["id"],
        message["id"],
        "released",
    )
    assert (
        client.get(f"/api/v1/messages/{message['id']}").json()["data"][
            "reconciliation_required"
        ]
        is False
    )


def test_message_list_batches_eligibility_and_marks_only_pending(
    client,
    db_engine,
    outbound_ready,
    monkeypatch,
):
    eligible = _add_unknown_message(db_engine, outbound_ready)
    other = _add_unknown_message(
        db_engine,
        outbound_ready,
        reservation_status="released",
    )
    calls: list[tuple[str, tuple[str, ...]]] = []
    original = service._reconciliation_required_ids

    def record(session, tenant_id: str, message_ids: list[str]) -> set[str]:
        calls.append((tenant_id, tuple(message_ids)))
        return original(session, tenant_id, message_ids)

    monkeypatch.setattr(service, "_reconciliation_required_ids", record)
    response = client.get(
        f"/api/v1/conversations/{outbound_ready['conversation']['id']}/messages",
        params={"limit": 20},
    )

    assert response.status_code == 200, response.text
    rows = {row["id"]: row for row in response.json()["data"]}
    assert rows[eligible["id"]]["reconciliation_required"] is True
    assert rows[other["id"]]["reconciliation_required"] is False
    assert rows[outbound_ready["basis_id"]]["reconciliation_required"] is False
    assert len(calls) == 1
    assert eligible["id"] in calls[0][1]
