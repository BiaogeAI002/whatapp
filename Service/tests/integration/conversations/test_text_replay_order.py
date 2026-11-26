"""D9：文本外发重放必须优先于可变的连接/联系人状态。"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.connections.models import BusinessConnection
from app.modules.conversations.models import (
    Contact,
    Message,
    QuotaBucket,
    QuotaReservation,
)


def _headers(csrf: str, key: str | None = None) -> dict[str, str]:
    result = {"Origin": "http://testserver", "X-CSRF-Token": csrf}
    if key is not None:
        result["Idempotency-Key"] = key
    return result


def _body(basis_id: str, client_message_id: str, text: str) -> dict:
    return {
        "client_message_id": client_message_id,
        "kind": "text",
        "text": text,
        "purpose": "service",
        "business_basis": {"type": "inbound_reply", "id": basis_id},
    }


def _send(client, setup, body: dict, key: str):
    return client.post(
        f"/api/v1/conversations/{setup['conversation']['id']}/messages",
        json=body,
        headers=_headers(setup["csrf"], key),
    )


def _reservation_count(db_engine, tenant_id: str, message_id: str) -> int:
    with Session(db_engine) as session:
        return session.execute(
            select(func.count())
            .select_from(QuotaReservation)
            .where(
                QuotaReservation.tenant_id == tenant_id,
                QuotaReservation.operation_id == message_id,
            )
        ).scalar_one()


def _assert_single_enqueue(db_engine, setup, message_id: str, bucket_reserved: int):
    with Session(db_engine) as session:
        bucket = session.execute(
            select(QuotaBucket).where(
                QuotaBucket.tenant_id == setup["tenant"]["id"],
                QuotaBucket.metric == "messages",
            )
        ).scalar_one()
        outbound = session.execute(
            select(func.count())
            .select_from(Message)
            .where(
                Message.tenant_id == setup["tenant"]["id"],
                Message.direction == "outbound",
            )
        ).scalar_one()
    assert bucket.reserved == bucket_reserved
    assert outbound == 1
    assert _reservation_count(db_engine, setup["tenant"]["id"], message_id) == 1


def test_replay_after_contact_blocked_returns_original_message(
    client,
    outbound_ready,
    db_engine,
):
    client_message_id = str(uuid.uuid4())
    body = _body(outbound_ready["basis_id"], client_message_id, "联系人随后被 block")
    first = _send(client, outbound_ready, body, "d9-replay-contact-1")
    assert first.status_code == 202, first.text
    message_id = first.json()["data"]["id"]

    with Session(db_engine) as session:
        contact = session.get(
            Contact,
            (outbound_ready["tenant"]["id"], outbound_ready["contact_id"]),
        )
        assert contact is not None
        contact.suppressed = True
        session.commit()

    replay = _send(client, outbound_ready, body, "d9-replay-contact-2")

    assert replay.status_code == 202, replay.text
    assert replay.json()["data"]["id"] == message_id
    _assert_single_enqueue(db_engine, outbound_ready, message_id, 1)


def test_replay_after_connection_degraded_returns_original_message(
    client,
    outbound_ready,
    db_engine,
):
    client_message_id = str(uuid.uuid4())
    body = _body(outbound_ready["basis_id"], client_message_id, "连接随后降级")
    first = _send(client, outbound_ready, body, "d9-replay-connection-1")
    assert first.status_code == 202, first.text
    message_id = first.json()["data"]["id"]

    with Session(db_engine) as session:
        connection = session.get(
            BusinessConnection,
            (outbound_ready["tenant"]["id"], outbound_ready["connection_id"]),
        )
        assert connection is not None
        connection.status = "degraded"
        session.commit()

    replay = _send(client, outbound_ready, body, "d9-replay-connection-2")

    assert replay.status_code == 202, replay.text
    assert replay.json()["data"]["id"] == message_id
    _assert_single_enqueue(db_engine, outbound_ready, message_id, 1)


def test_same_client_id_with_different_content_still_conflicts(
    client,
    outbound_ready,
    db_engine,
):
    """重放提前不能把冲突检查一起放过：不同内容同 key 仍是 409。"""

    client_message_id = str(uuid.uuid4())
    body = _body(outbound_ready["basis_id"], client_message_id, "原始内容")
    first = _send(client, outbound_ready, body, "d9-conflict-key-1")
    assert first.status_code == 202, first.text
    message_id = first.json()["data"]["id"]

    with Session(db_engine) as session:
        contact = session.get(
            Contact,
            (outbound_ready["tenant"]["id"], outbound_ready["contact_id"]),
        )
        assert contact is not None
        contact.suppressed = True
        session.commit()

    conflict = _send(
        client,
        outbound_ready,
        _body(outbound_ready["basis_id"], client_message_id, "被改过的内容"),
        "d9-conflict-key-2",
    )

    assert conflict.status_code == 409, conflict.text
    error = conflict.json()["error"]
    assert error["code"] == "STATE_CONFLICT"
    assert "不同发送内容" in error["message"]
    _assert_single_enqueue(db_engine, outbound_ready, message_id, 1)
