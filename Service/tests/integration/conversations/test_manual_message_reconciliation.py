"""F21.02 manual reconciliation eligibility and command acceptance."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.conversations import service
from app.modules.conversations.manual_reconciliation import (
    reconcile_unknown_message,
)
from app.modules.conversations.models import (
    Conversation,
    Message,
    MessageReconciliationRecord,
    QuotaBucket,
    QuotaReservation,
)
from app.modules.identity import audit
from app.modules.identity.models import AuditLog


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


def _message_state(db_engine, setup: dict, message_id: str):
    with Session(db_engine) as session:
        message = session.get(Message, (setup["tenant"]["id"], message_id))
        reservation = session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == setup["tenant"]["id"],
                QuotaReservation.metric == "messages",
                QuotaReservation.operation_id == message_id,
            )
        ).scalar_one()
        bucket = session.execute(
            select(QuotaBucket).where(
                QuotaBucket.tenant_id == setup["tenant"]["id"],
                QuotaBucket.metric == "messages",
                QuotaBucket.period_start == reservation.period_start,
            )
        ).scalar_one()
        audit_row = session.execute(
            select(AuditLog).where(
                AuditLog.tenant_id == setup["tenant"]["id"],
                AuditLog.action == "message.reconcile",
                AuditLog.resource_id == message_id,
            )
        ).scalar_one_or_none()
        return message, reservation, bucket, audit_row


@pytest.mark.parametrize(
    ("target", "message_status", "reservation_status", "consumed", "reserved"),
    [
        ("accepted", "accepted", "consumed", 1, 0),
        ("delivered", "delivered", "consumed", 1, 0),
        ("read", "read", "consumed", 1, 0),
        ("failed", "failed", "released", 0, 0),
    ],
)
def test_manual_reconciliation_settles_exactly_once(
    db_engine,
    outbound_ready,
    target,
    message_status,
    reservation_status,
    consumed,
    reserved,
):
    message = _add_unknown_message(db_engine, outbound_ready)

    result = reconcile_unknown_message(
        outbound_ready["tenant"]["id"],
        outbound_ready["member_id"],
        message["id"],
        expected_version=message["version"],
        idempotency_key=f"manual-reconcile-{target}-key",
        target_status=target,
        evidence_kind="provider_export",
        evidence_ref=f"export-{target}-001",
        observed_at=datetime.now(UTC),
        trace_id=f"manual-reconcile-{target}",
    )

    assert result["message"]["status"] == message_status
    assert result["message"]["reconciliation_required"] is False
    assert result["reconciliation"]["target_status"] == target
    stored, reservation, bucket, audit_row = _message_state(
        db_engine, outbound_ready, message["id"]
    )
    assert stored.status == message_status
    assert reservation.status == reservation_status
    assert bucket.consumed == consumed
    assert bucket.reserved == reserved
    assert audit_row is not None


def test_manual_reconciliation_replay_and_duplicate_key_conflict(
    db_engine,
    outbound_ready,
):
    message = _add_unknown_message(db_engine, outbound_ready)
    kwargs = {
        "expected_version": message["version"],
        "idempotency_key": "manual-reconcile-replay-key",
        "target_status": "delivered",
        "evidence_kind": "support_ticket",
        "evidence_ref": "ticket-replay-1",
        "observed_at": datetime.now(UTC),
        "trace_id": "manual-reconcile-replay",
    }
    first = reconcile_unknown_message(
        outbound_ready["tenant"]["id"],
        outbound_ready["member_id"],
        message["id"],
        **kwargs,
    )
    replay = reconcile_unknown_message(
        outbound_ready["tenant"]["id"],
        outbound_ready["member_id"],
        message["id"],
        **kwargs,
    )
    assert replay == first
    with pytest.raises(Exception) as conflict:
        reconcile_unknown_message(
            outbound_ready["tenant"]["id"],
            outbound_ready["member_id"],
            message["id"],
            **{**kwargs, "evidence_ref": "ticket-replay-2"},
        )
    assert getattr(conflict.value, "status_code", None) == 409


def test_manual_reconciliation_rolls_back_on_audit_failure(
    db_engine,
    outbound_ready,
    monkeypatch,
):
    message = _add_unknown_message(db_engine, outbound_ready)

    def fail_audit(*args, **kwargs):
        raise RuntimeError("forced audit failure")

    monkeypatch.setattr(audit, "record_tenant_audit", fail_audit)
    with pytest.raises(RuntimeError, match="forced audit failure"):
        reconcile_unknown_message(
            outbound_ready["tenant"]["id"],
            outbound_ready["member_id"],
            message["id"],
            expected_version=message["version"],
            idempotency_key="manual-reconcile-audit-fail",
            target_status="delivered",
            evidence_kind="provider_export",
            evidence_ref="export-audit-fail",
            observed_at=datetime.now(UTC),
            trace_id="manual-reconcile-audit-fail",
        )
    stored, reservation, bucket, audit_row = _message_state(
        db_engine, outbound_ready, message["id"]
    )
    assert stored.status == "unknown"
    assert reservation.status == "reconciliation_required"
    assert bucket.reserved == 1
    assert audit_row is None


def test_manual_reconciliation_rejects_stale_and_missing_evidence(
    db_engine,
    outbound_ready,
):
    message = _add_unknown_message(db_engine, outbound_ready)
    with pytest.raises(Exception) as stale:
        reconcile_unknown_message(
            outbound_ready["tenant"]["id"],
            outbound_ready["member_id"],
            message["id"],
            expected_version=message["version"] + 1,
            idempotency_key="manual-reconcile-stale-version",
            target_status="accepted",
            evidence_kind="provider_export",
            evidence_ref="export-stale-001",
            observed_at=datetime.now(UTC),
        )
    assert getattr(stale.value, "status_code", None) == 409
    message_row, reservation, bucket, _ = _message_state(
        db_engine, outbound_ready, message["id"]
    )
    assert message_row.status == "unknown"
    assert reservation.status == "reconciliation_required"
    assert bucket.reserved == 1


def test_manual_reconciliation_rejects_non_unknown_missing_reservation_and_bad_time(
    db_engine,
    outbound_ready,
):
    message = _add_unknown_message(db_engine, outbound_ready)
    with Session(db_engine) as session:
        row = session.get(Message, (outbound_ready["tenant"]["id"], message["id"]))
        row.status = "accepted"
        row.version += 1
        session.commit()
    with pytest.raises(Exception) as non_unknown:
        reconcile_unknown_message(
            outbound_ready["tenant"]["id"],
            outbound_ready["member_id"],
            message["id"],
            expected_version=message["version"] + 1,
            idempotency_key="manual-reconcile-non-unknown",
            target_status="read",
            evidence_kind="provider_export",
            evidence_ref="export-non-unknown",
            observed_at=datetime.now(UTC),
            trace_id="manual-reconcile-non-unknown",
        )
    assert getattr(non_unknown.value, "status_code", None) == 409

    second = _add_unknown_message(db_engine, outbound_ready)
    _set_reservation_status(
        db_engine,
        outbound_ready["tenant"]["id"],
        second["id"],
        "released",
    )
    with pytest.raises(Exception) as missing_reservation:
        reconcile_unknown_message(
            outbound_ready["tenant"]["id"],
            outbound_ready["member_id"],
            second["id"],
            expected_version=second["version"],
            idempotency_key="manual-reconcile-no-reservation",
            target_status="accepted",
            evidence_kind="provider_export",
            evidence_ref="export-no-reservation",
            observed_at=datetime.now(UTC),
            trace_id="manual-reconcile-no-reservation",
        )
    assert getattr(missing_reservation.value, "status_code", None) == 409

    third = _add_unknown_message(db_engine, outbound_ready)
    with pytest.raises(Exception) as bad_time:
        reconcile_unknown_message(
            outbound_ready["tenant"]["id"],
            outbound_ready["member_id"],
            third["id"],
            expected_version=third["version"],
            idempotency_key="manual-reconcile-bad-time",
            target_status="accepted",
            evidence_kind="provider_export",
            evidence_ref="export-bad-time",
            observed_at=datetime(2000, 1, 1, tzinfo=UTC),
            trace_id="manual-reconcile-bad-time",
        )
    assert getattr(bad_time.value, "status_code", None) == 422

    fourth = _add_unknown_message(db_engine, outbound_ready)
    for index, overrides in enumerate(
        (
            {"target_status": "unknown"},
            {"evidence_kind": "free_text"},
            {"evidence_ref": "https://contains spaces"},
            {"observed_at": datetime.now()},
        )
    ):
        kwargs = {
            "expected_version": fourth["version"],
            "idempotency_key": f"manual-reconcile-invalid-{index}",
            "target_status": "accepted",
            "evidence_kind": "provider_export",
            "evidence_ref": "export-invalid",
            "observed_at": datetime.now(UTC),
            "trace_id": f"manual-reconcile-invalid-{index}",
            **overrides,
        }
        with pytest.raises(Exception) as invalid:
            reconcile_unknown_message(
                outbound_ready["tenant"]["id"],
                outbound_ready["member_id"],
                fourth["id"],
                **kwargs,
            )
        assert getattr(invalid.value, "status_code", None) == 422


def test_manual_reconciliation_is_tenant_bound_and_single_under_same_key(
    db_engine,
    outbound_ready,
):
    message = _add_unknown_message(db_engine, outbound_ready)
    with pytest.raises(Exception) as missing:
        reconcile_unknown_message(
            outbound_ready["other_tenant"]["id"],
            outbound_ready["member_id"],
            message["id"],
            expected_version=message["version"],
            idempotency_key="manual-reconcile-other-tenant",
            target_status="accepted",
            evidence_kind="provider_export",
            evidence_ref="export-other-tenant",
            observed_at=datetime.now(UTC),
            trace_id="manual-reconcile-other-tenant",
        )
    assert getattr(missing.value, "status_code", None) == 404

    observed_at = datetime.now(UTC)

    def run_once() -> dict:
        return reconcile_unknown_message(
            outbound_ready["tenant"]["id"],
            outbound_ready["member_id"],
            message["id"],
            expected_version=message["version"],
            idempotency_key="manual-reconcile-concurrent-key",
            target_status="delivered",
            evidence_kind="support_ticket",
            evidence_ref="ticket-concurrent-1",
            observed_at=observed_at,
            trace_id="manual-reconcile-concurrent",
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: run_once(), range(2)))
    assert results[0] == results[1]
    with Session(db_engine) as session:
        records = list(
            session.execute(
                select(MessageReconciliationRecord).where(
                    MessageReconciliationRecord.tenant_id
                    == outbound_ready["tenant"]["id"],
                    MessageReconciliationRecord.message_id == message["id"],
                )
            ).scalars()
        )
        audits = list(
            session.execute(
                select(AuditLog).where(
                    AuditLog.tenant_id == outbound_ready["tenant"]["id"],
                    AuditLog.action == "message.reconcile",
                    AuditLog.resource_id == message["id"],
                )
            ).scalars()
        )
    assert len(records) == 1
    assert len(audits) == 1
