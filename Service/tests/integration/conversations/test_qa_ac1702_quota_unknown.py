"""AC17.02 独立验收（QA2）：unknown 结算不释放额度 + 后续发送 409 + 对账闭环。

独立于作者用例：真实 outbound worker 产生 unknown，断言额度留在账上、下一条必 409，
再验证人工对账 / 迟到回执能把 reconciliation_required 结算为 consumed/released，
以及重放不重复消耗、未知 target 不再静默回滚、跨租户不可结算。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.integrations.providers.base import ProviderError, ProviderSendResult
from app.modules.conversations.manual_reconciliation import reconcile_unknown_message
from app.modules.conversations.message_reconciliation import resolve_message_reservation
from app.modules.conversations.models import (
    DeliveryAttempt,
    Message,
    QuotaBucket,
    QuotaReservation,
)
from app.modules.conversations.outbound import _reservation_release
from app.modules.quotas.service import mark_reconciliation_required, quota_snapshot
from app.workers.message_worker import run_once

WEBHOOK_HEADERS = {"X-WA-Webhook-Token": "webhook-secret"}


def _headers(csrf: str, key: str) -> dict[str, str]:
    return {
        "Origin": "http://testserver",
        "X-CSRF-Token": csrf,
        "Idempotency-Key": key,
    }


def _send(client, setup: dict, key: str, text: str = "quota unknown"):
    return client.post(
        f"/api/v1/conversations/{setup['conversation']['id']}/messages",
        json={
            "client_message_id": str(uuid.uuid4()),
            "kind": "text",
            "text": text,
            "purpose": "service",
            "business_basis": {"type": "inbound_reply", "id": setup["basis_id"]},
        },
        headers=_headers(setup["csrf"], key),
    )


class UnknownAdapter:
    def __init__(self) -> None:
        self.calls = 0

    def send_text(self, external_id: str, recipient: str, text: str) -> ProviderSendResult:
        del external_id, recipient, text
        self.calls += 1
        raise ProviderError("provider_unavailable")


class RejectAdapter:
    def __init__(self) -> None:
        self.calls = 0

    def send_text(self, external_id: str, recipient: str, text: str) -> ProviderSendResult:
        del external_id, recipient, text
        self.calls += 1
        raise ProviderError("provider_request_failed_400", http_status=400)


def _limit_one(db_engine, setup: dict) -> None:
    with Session(db_engine) as session:
        bucket = session.get(
            QuotaBucket,
            (setup["tenant"]["id"], setup["quota_bucket"]["id"]),
        )
        assert bucket is not None
        bucket.limit = 1
        session.commit()


def _bucket_counts(db_engine, tenant_id: str) -> tuple[int, int, int]:
    with Session(db_engine) as session:
        bucket = session.execute(
            select(QuotaBucket).where(
                QuotaBucket.tenant_id == tenant_id,
                QuotaBucket.metric == "messages",
            )
        ).scalar_one()
        return bucket.reserved, bucket.consumed, bucket.limit


def _reservation(db_engine, tenant_id: str, message_id: str) -> QuotaReservation:
    with Session(db_engine) as session:
        return session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == tenant_id,
                QuotaReservation.metric == "messages",
                QuotaReservation.operation_id == message_id,
            )
        ).scalar_one()


def _message(db_engine, tenant_id: str, message_id: str) -> Message:
    with Session(db_engine) as session:
        row = session.get(Message, (tenant_id, message_id))
        assert row is not None
        return row


def _unknown_send(client, setup: dict, db_engine, key: str):
    queued = _send(client, setup, key)
    assert queued.status_code == 202, queued.text
    adapter = UnknownAdapter()
    assert run_once(settings=client.app.state.settings, adapter=adapter) is True
    return queued.json()["data"], adapter


def _reconcile(setup: dict, message: Message, *, target_status: str, key: str) -> dict:
    return reconcile_unknown_message(
        setup["tenant"]["id"],
        setup["member_id"],
        message.id,
        expected_version=message.version,
        idempotency_key=key,
        target_status=target_status,
        evidence_kind="support_ticket",
        evidence_ref=f"qa-ticket-{uuid.uuid4().hex[:8]}",
        observed_at=datetime.now(UTC),
        trace_id=f"qa-quota-{uuid.uuid4().hex[:8]}",
    )


def test_unknown_keeps_reserved_and_blocks_next_send(client, outbound_ready, db_engine):
    ready = outbound_ready
    _limit_one(db_engine, ready)
    queued, adapter = _unknown_send(client, ready, db_engine, "qa-unknown-send-01")

    assert adapter.calls == 1
    message = _message(db_engine, ready["tenant"]["id"], queued["id"])
    reservation = _reservation(db_engine, ready["tenant"]["id"], queued["id"])
    assert message.status == "unknown"
    assert reservation.status == "reconciliation_required"
    assert _bucket_counts(db_engine, ready["tenant"]["id"]) == (1, 0, 1)

    blocked = _send(client, ready, "qa-unknown-send-02", text="second try")
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["error"]["code"] == "QUOTA_EXCEEDED"
    with Session(db_engine) as session:
        assert session.execute(select(func.count(QuotaReservation.id))).scalar_one() == 1
    assert _bucket_counts(db_engine, ready["tenant"]["id"]) == (1, 0, 1)
    print(
        "PROBE unknown_reserved "
        f"message={message.status} reservation={reservation.status} "
        "bucket=(reserved=1,consumed=0,limit=1) "
        f"next_send={blocked.status_code}/{blocked.json()['error']['code']} "
        "reservation_rows=1"
    )


def test_definite_rejection_still_releases_capacity(client, outbound_ready, db_engine):
    ready = outbound_ready
    _limit_one(db_engine, ready)
    queued = _send(client, ready, "qa-reject-send-01")
    assert queued.status_code == 202, queued.text
    adapter = RejectAdapter()
    assert run_once(settings=client.app.state.settings, adapter=adapter) is True

    message = _message(db_engine, ready["tenant"]["id"], queued.json()["data"]["id"])
    reservation = _reservation(
        db_engine, ready["tenant"]["id"], queued.json()["data"]["id"]
    )
    assert message.status == "failed"
    assert reservation.status == "released"
    assert _bucket_counts(db_engine, ready["tenant"]["id"]) == (0, 0, 1)

    next_send = _send(client, ready, "qa-reject-send-02", text="retry after reject")
    assert next_send.status_code == 202, next_send.text
    assert _bucket_counts(db_engine, ready["tenant"]["id"]) == (1, 0, 1)
    print(
        "PROBE rejection_released "
        f"message={message.status} reservation={reservation.status} "
        "bucket_after=(reserved=0,consumed=0) next_send=202 "
        "bucket_after_retry=(reserved=1,consumed=0)"
    )


def test_manual_reconciliation_settles_consumed(client, outbound_ready, db_engine):
    ready = outbound_ready
    _limit_one(db_engine, ready)
    queued, _adapter = _unknown_send(client, ready, db_engine, "qa-manual-send-01")
    message = _message(db_engine, ready["tenant"]["id"], queued["id"])

    result = _reconcile(
        ready, message, target_status="accepted", key="qa-manual-reconcile-0001"
    )
    assert result["message"]["status"] == "accepted"
    reservation = _reservation(db_engine, ready["tenant"]["id"], queued["id"])
    assert reservation.status == "consumed"
    assert _bucket_counts(db_engine, ready["tenant"]["id"]) == (0, 1, 1)
    blocked = _send(client, ready, "qa-manual-send-02", text="after consumed")
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "QUOTA_EXCEEDED"
    print(
        "PROBE manual_consumed "
        f"message={result['message']['status']} reservation={reservation.status} "
        "bucket=(reserved=0,consumed=1) next_send=409/QUOTA_EXCEEDED"
    )


def test_manual_reconciliation_failed_releases(client, outbound_ready, db_engine):
    ready = outbound_ready
    _limit_one(db_engine, ready)
    queued, _adapter = _unknown_send(client, ready, db_engine, "qa-manual-fail-01")
    message = _message(db_engine, ready["tenant"]["id"], queued["id"])
    result = _reconcile(
        ready, message, target_status="failed", key="qa-manual-reconcile-0002"
    )
    assert result["message"]["status"] == "failed"
    reservation = _reservation(db_engine, ready["tenant"]["id"], queued["id"])
    assert reservation.status == "released"
    assert _bucket_counts(db_engine, ready["tenant"]["id"]) == (0, 0, 1)
    freed = _send(client, ready, "qa-manual-fail-02", text="after manual released")
    assert freed.status_code == 202, freed.text
    print(
        "PROBE manual_released "
        f"message={result['message']['status']} reservation={reservation.status} "
        "bucket=(reserved=0,consumed=0) next_send=202"
    )


def test_late_receipt_after_unknown_settles_consumed(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    ready = outbound_ready
    _limit_one(db_engine, ready)
    queued, _adapter = _unknown_send(client, ready, db_engine, "qa-receipt-send-01")
    message = _message(db_engine, ready["tenant"]["id"], queued["id"])
    assert message.status == "unknown"
    assert message.client_message_id is not None

    response = client.post(
        f"/api/v1/webhooks/provider/{ready['connection_id']}",
        json={
            "event": "messages.update",
            "instance": ready["instance"],
            "date_time": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "data": {
                "key": {
                    "id": "wamid.qa-unknown-receipt",
                    "remoteJid": "8613800000000@s.whatsapp.net",
                    "fromMe": True,
                },
                "update": {"status": 3},
                "correlationRef": message.client_message_id,
            },
        },
        headers=WEBHOOK_HEADERS,
    )
    assert response.status_code == 200, response.text

    settled = _message(db_engine, ready["tenant"]["id"], queued["id"])
    reservation = _reservation(db_engine, ready["tenant"]["id"], queued["id"])
    assert settled.status == "delivered"
    assert reservation.status == "consumed"
    assert _bucket_counts(db_engine, ready["tenant"]["id"]) == (0, 1, 1)
    print(
        "PROBE late_receipt "
        f"message={settled.status} reservation={reservation.status} "
        "bucket=(reserved=0,consumed=1) noop=False"
    )


def test_unknown_replay_does_not_double_consume(client, outbound_ready, db_engine):
    ready = outbound_ready
    _limit_one(db_engine, ready)
    queued, adapter = _unknown_send(client, ready, db_engine, "qa-replay-send-01")
    assert run_once(settings=client.app.state.settings, adapter=adapter) is False
    assert adapter.calls == 1

    with Session(db_engine) as session:
        original = session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == ready["tenant"]["id"],
                QuotaReservation.operation_id == queued["id"],
            )
        ).scalar_one()
        assert (
            mark_reconciliation_required(
                session,
                tenant_id=ready["tenant"]["id"],
                operation_id=queued["id"],
            )
            is False
        )
        session.commit()
        reservation = session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == ready["tenant"]["id"],
                QuotaReservation.operation_id == queued["id"],
            )
        ).scalar_one()
        attempts = session.execute(
            select(func.count(DeliveryAttempt.id)).where(
                DeliveryAttempt.tenant_id == ready["tenant"]["id"],
                DeliveryAttempt.message_id == queued["id"],
            )
        ).scalar_one()
        rows = session.execute(
            select(func.count(QuotaReservation.id)).where(
                QuotaReservation.tenant_id == ready["tenant"]["id"]
            )
        ).scalar_one()
    assert reservation.status == "reconciliation_required"
    assert reservation.version == original.version
    assert attempts == 1
    assert rows == 1
    assert _bucket_counts(db_engine, ready["tenant"]["id"]) == (1, 0, 1)
    print(
        "PROBE replay attempts=1 reservation_rows=1 "
        f"reservation={reservation.status} bucket=(reserved=1,consumed=0) "
        "second_mark=False"
    )


def test_unknown_target_raises_and_cross_tenant_isolation(
    client,
    outbound_ready,
    make_tenant,
    db_engine,
):
    ready = outbound_ready
    _limit_one(db_engine, ready)
    queued, _adapter = _unknown_send(client, ready, db_engine, "qa-target-send-01")

    # 未知 target 不再静默走 rollback，且不得改动预留/桶。
    with Session(db_engine) as session:
        with pytest.raises(ValueError):
            _reservation_release(
                session,
                tenant_id=ready["tenant"]["id"],
                message_id=queued["id"],
                target="bogus-target",
            )
        session.rollback()
    assert _reservation(db_engine, ready["tenant"]["id"], queued["id"]).status == (
        "reconciliation_required"
    )
    assert _bucket_counts(db_engine, ready["tenant"]["id"]) == (1, 0, 1)

    # 跨租户：对方快照读不到本租户桶，也不能结算本租户预留。
    other = make_tenant()
    with Session(db_engine) as session:
        snapshot = quota_snapshot(session, tenant_id=other["id"])
        assert snapshot["limit"] is None
        assert (snapshot["reserved"], snapshot["consumed"]) == (0, 0)
        assert (
            session.execute(
                select(QuotaReservation).where(
                    QuotaReservation.tenant_id == other["id"],
                    QuotaReservation.operation_id == queued["id"],
                )
            ).scalar_one_or_none()
            is None
        )
        assert (
            resolve_message_reservation(
                session,
                tenant_id=other["id"],
                message_id=queued["id"],
                target="consumed",
            )
            is False
        )
        session.rollback()
    assert _bucket_counts(db_engine, ready["tenant"]["id"]) == (1, 0, 1)
    assert _reservation(db_engine, ready["tenant"]["id"], queued["id"]).status == (
        "reconciliation_required"
    )
    with Session(db_engine) as session:
        own = quota_snapshot(session, tenant_id=ready["tenant"]["id"])
    assert (own["reserved"], own["consumed"], own["limit"]) == (1, 0, 1)
    print(
        "PROBE isolation_bogus_target bogus_target=ValueError "
        "reservation=reconciliation_required "
        "other_snapshot=(limit=None,reserved=0,consumed=0) cross_tenant_resolve=False "
        "own_snapshot=(reserved=1,consumed=0,limit=1)"
    )
