"""F21.02-E stale submitting recovery."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.conversations.message_reconciliation import (
    recover_stale_submitting_messages,
    resolve_message_reservation,
)
from app.modules.conversations.models import (
    DeliveryAttempt,
    Message,
    QuotaBucket,
    QuotaReservation,
)
from app.modules.identity.services.common import now


def _headers(csrf: str, key: str) -> dict[str, str]:
    return {
        "Origin": "http://testserver",
        "X-CSRF-Token": csrf,
        "Idempotency-Key": key,
    }


def _send(client, setup: dict) -> dict:
    response = client.post(
        f"/api/v1/conversations/{setup['conversation']['id']}/messages",
        json={
            "client_message_id": str(uuid.uuid4()),
            "kind": "text",
            "text": "stale reconciliation",
            "purpose": "service",
            "business_basis": {
                "type": "inbound_reply",
                "id": setup["basis_id"],
            },
        },
        headers=_headers(setup["csrf"], f"stale-reconcile-{uuid.uuid4()}"),
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]


def _make_stale_claim(
    db_engine,
    setup: dict,
    message_id: str,
    *,
    started_delta: timedelta = timedelta(minutes=5),
    message_generation: int = 1,
    attempt_generation: int = 1,
    outcome: str | None = None,
) -> str:
    with Session(db_engine) as session:
        message = session.get(Message, (setup["tenant"]["id"], message_id))
        assert message is not None
        message.status = "submitting"
        message.dispatch_generation = message_generation
        message.version += 1
        attempt = DeliveryAttempt(
            tenant_id=setup["tenant"]["id"],
            message_id=message_id,
            attempt=1,
            dispatch_generation=attempt_generation,
            outcome=outcome,
            rejection_retryable=False,
            external_id=None,
            error_code=None,
            next_retry_at=None,
            started_at=now() - started_delta,
            finished_at=None,
        )
        session.add(attempt)
        session.commit()
        return attempt.id


def _state(db_engine, setup: dict, message_id: str):
    with Session(db_engine) as session:
        message = session.get(Message, (setup["tenant"]["id"], message_id))
        attempt = session.execute(
            select(DeliveryAttempt).where(
                DeliveryAttempt.tenant_id == setup["tenant"]["id"],
                DeliveryAttempt.message_id == message_id,
            )
        ).scalar_one()
        reservation = session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == setup["tenant"]["id"],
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
    return message, attempt, reservation, bucket


def test_stale_submitting_becomes_unknown_without_releasing_quota(
    client,
    outbound_ready,
    db_engine,
):
    queued = _send(client, outbound_ready)
    _make_stale_claim(db_engine, outbound_ready, queued["id"])

    result = recover_stale_submitting_messages(
        tenant_id=outbound_ready["tenant"]["id"],
        older_than_seconds=120,
    )

    message, attempt, reservation, bucket = _state(
        db_engine,
        outbound_ready,
        queued["id"],
    )
    assert result == {"scanned": 1, "recovered": 1}
    assert message is not None
    assert message.status == "unknown"
    assert message.error_code == "worker_lease_lost"
    assert attempt.outcome == "unknown"
    assert attempt.error_code == "worker_lease_lost"
    assert attempt.finished_at is not None
    assert reservation.status == "reconciliation_required"
    assert bucket.reserved == 1
    assert bucket.consumed == 0

    assert recover_stale_submitting_messages(
        tenant_id=outbound_ready["tenant"]["id"],
        older_than_seconds=120,
    ) == {"scanned": 0, "recovered": 0}


def test_stale_recovery_honors_cutoff_generation_and_terminal_attempt(
    client,
    outbound_ready,
    db_engine,
):
    fresh = _send(client, outbound_ready)
    stale = _send(client, outbound_ready)
    mismatched = _send(client, outbound_ready)
    ended = _send(client, outbound_ready)
    _make_stale_claim(
        db_engine,
        outbound_ready,
        fresh["id"],
        started_delta=timedelta(seconds=30),
    )
    _make_stale_claim(
        db_engine,
        outbound_ready,
        stale["id"],
        started_delta=timedelta(minutes=5),
    )
    _make_stale_claim(
        db_engine,
        outbound_ready,
        mismatched["id"],
        started_delta=timedelta(minutes=5),
        message_generation=2,
        attempt_generation=1,
    )
    _make_stale_claim(
        db_engine,
        outbound_ready,
        ended["id"],
        started_delta=timedelta(minutes=5),
        outcome="accepted",
    )

    result = recover_stale_submitting_messages(
        tenant_id=outbound_ready["tenant"]["id"],
        older_than_seconds=120,
    )
    assert result == {"scanned": 1, "recovered": 1}
    stale_message, _, _, _ = _state(db_engine, outbound_ready, stale["id"])
    fresh_message, _, _, _ = _state(db_engine, outbound_ready, fresh["id"])
    mismatched_message, _, _, _ = _state(
        db_engine,
        outbound_ready,
        mismatched["id"],
    )
    ended_message, _, _, _ = _state(db_engine, outbound_ready, ended["id"])
    assert stale_message is not None and stale_message.status == "unknown"
    assert fresh_message is not None and fresh_message.status == "submitting"
    assert mismatched_message is not None and mismatched_message.status == "submitting"
    assert ended_message is not None and ended_message.status == "submitting"


def test_recovery_rejects_unbounded_inputs_and_scans_all_tenants_when_empty(
    clean_tables,
):
    with pytest.raises(ValueError, match="older_than_seconds"):
        recover_stale_submitting_messages(older_than_seconds=29)
    with pytest.raises(ValueError, match="batch_size"):
        recover_stale_submitting_messages(batch_size=0)
    with pytest.raises(ValueError, match="target"):
        resolve_message_reservation(
            Session(),
            tenant_id=str(uuid.uuid4()),
            message_id=str(uuid.uuid4()),
            target="retry",
        )

    assert recover_stale_submitting_messages(
        tenant_id=None,
        older_than_seconds=120,
    ) == {"scanned": 0, "recovered": 0}
