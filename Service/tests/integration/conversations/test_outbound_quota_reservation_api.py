"""F11.02 配额预留的 API 行为：耗尽返回业务错误、释放后可继续发送、失败不泄漏。"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.conversations.models import QuotaBucket, QuotaReservation


def _headers(csrf: str, key: str) -> dict[str, str]:
    return {
        "Origin": "http://testserver",
        "X-CSRF-Token": csrf,
        "Idempotency-Key": key,
    }


def _body(basis_id: str, *, text: str = "您好，已经收到您的消息。") -> dict:
    return {
        "client_message_id": str(uuid.uuid4()),
        "kind": "text",
        "text": text,
        "purpose": "service",
        "business_basis": {"type": "inbound_reply", "id": basis_id},
    }


def _send(client, ready, key: str, *, text: str = "您好，已经收到您的消息。"):
    return client.post(
        f"/api/v1/conversations/{ready['conversation']['id']}/messages",
        json=_body(ready["basis_id"], text=text),
        headers=_headers(ready["csrf"], key),
    )


def test_send_reserves_quota_and_exhaustion_is_business_error(client, db_engine, outbound_ready):
    ready = outbound_ready
    tenant_id = ready["tenant"]["id"]
    bucket = ready["quota_bucket"]
    # 既有桶 default limit=20：改成 1，只留一单位。
    with Session(db_engine) as session:
        row = session.get(QuotaBucket, (tenant_id, bucket["id"]))
        assert row is not None
        row.limit = 1
        session.commit()

    first = _send(client, ready, "quota-first-send-0001")
    assert first.status_code == 202, first.text
    with Session(db_engine) as session:
        stored = session.get(QuotaBucket, (tenant_id, bucket["id"]))
        assert stored is not None
        assert (stored.reserved, stored.consumed) == (1, 0)

    second = _send(client, ready, "quota-second-send-002", text="再来一条")
    assert second.status_code == 409, second.text
    assert second.json()["error"]["code"] == "QUOTA_EXCEEDED"

    with Session(db_engine) as session:
        stored = session.get(QuotaBucket, (tenant_id, bucket["id"]))
        assert stored is not None
        assert (stored.reserved, stored.consumed) == (1, 0)


def test_released_reservation_frees_capacity_for_next_send(client, db_engine, outbound_ready):
    ready = outbound_ready
    tenant_id = ready["tenant"]["id"]
    bucket = ready["quota_bucket"]
    with Session(db_engine) as session:
        row = session.get(QuotaBucket, (tenant_id, bucket["id"]))
        assert row is not None
        row.limit = 1
        session.commit()

    first = _send(client, ready, "quota-release-send-01")
    assert first.status_code == 202, first.text
    message_id = first.json()["data"]["id"]

    # 发送确定失败时的收口：把预留退回桶，而不是留在 reserved 里泄漏。
    from app.modules.conversations.outbound import _reservation_release

    with Session(db_engine) as session:
        _reservation_release(
            session, tenant_id=tenant_id, message_id=message_id, target="released"
        )
        session.commit()

    with Session(db_engine) as session:
        stored = session.get(QuotaBucket, (tenant_id, bucket["id"]))
        assert stored is not None
        assert (stored.reserved, stored.consumed) == (0, 0)
        reservation = session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == tenant_id,
                QuotaReservation.operation_id == message_id,
            )
        ).scalar_one()
        assert reservation.status == "released"

    retry = _send(client, ready, "quota-release-send-02", text="重新发送")
    assert retry.status_code == 202, retry.text
    with Session(db_engine) as session:
        stored = session.get(QuotaBucket, (tenant_id, bucket["id"]))
        assert stored is not None
        assert (stored.reserved, stored.consumed) == (1, 0)


def test_replayed_intent_does_not_consume_quota_twice(client, db_engine, outbound_ready):
    ready = outbound_ready
    tenant_id = ready["tenant"]["id"]
    bucket = ready["quota_bucket"]
    key = "quota-replay-key-000001"
    body = _body(ready["basis_id"])

    first = client.post(
        f"/api/v1/conversations/{ready['conversation']['id']}/messages",
        json=body,
        headers=_headers(ready["csrf"], key),
    )
    assert first.status_code == 202, first.text
    replay = client.post(
        f"/api/v1/conversations/{ready['conversation']['id']}/messages",
        json=body,
        headers=_headers(ready["csrf"], key),
    )
    assert replay.status_code == 202, replay.text
    assert replay.json()["data"]["id"] == first.json()["data"]["id"]

    with Session(db_engine) as session:
        stored = session.get(QuotaBucket, (tenant_id, bucket["id"]))
        assert stored is not None
        assert stored.reserved == 1
        total = session.execute(
            select(QuotaReservation).where(QuotaReservation.tenant_id == tenant_id)
        ).scalars()
        assert len(list(total)) == 1
