"""F21.02-I provider-backed reconciliation for unknown outbound messages."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.connections.models import BusinessConnection
from app.modules.conversations.message_reconciliation import (
    ProviderReconciliationCandidate,
    apply_provider_message_evidence,
    claim_provider_reconciliation_candidates,
    resolve_message_reservation,
)
from app.modules.conversations.models import Message, QuotaBucket, QuotaReservation
from app.modules.identity.services.common import now


def _headers(csrf: str, key: str) -> dict[str, str]:
    return {
        "Origin": "http://testserver",
        "X-CSRF-Token": csrf,
        "Idempotency-Key": key,
    }


def _send(client, setup: dict, text: str) -> dict:
    response = client.post(
        f"/api/v1/conversations/{setup['conversation']['id']}/messages",
        json={
            "client_message_id": str(uuid.uuid4()),
            "kind": "text",
            "text": text,
            "purpose": "service",
            "business_basis": {
                "type": "inbound_reply",
                "id": setup["basis_id"],
            },
        },
        headers=_headers(setup["csrf"], f"provider-reconcile-{uuid.uuid4()}"),
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]


def _make_unknown(
    db_engine,
    setup: dict,
    message_id: str,
    external_id: str | None,
) -> None:
    with Session(db_engine) as session:
        message = session.get(Message, (setup["tenant"]["id"], message_id))
        assert message is not None
        message.status = "unknown"
        message.error_code = "worker_lease_lost"
        message.external_message_id = external_id
        message.next_attempt_at = None
        message.version += 1
        session.commit()


def _candidate(
    setup: dict,
    message: dict,
    external_id: str,
) -> ProviderReconciliationCandidate:
    return ProviderReconciliationCandidate(
        tenant_id=setup["tenant"]["id"],
        connection_id=setup["connection_id"],
        message_id=message["id"],
        instance=setup["instance"],
        external_message_id=external_id,
    )


def _quota_state(db_engine, setup: dict, message_id: str):
    with Session(db_engine) as session:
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
    return reservation, bucket


def test_claim_selects_only_due_unknown_messages_with_external_ids(
    client,
    outbound_ready,
    db_engine,
):
    claimed = _send(client, outbound_ready, "claim provider evidence")
    no_external_id = _send(client, outbound_ready, "missing provider id")
    queued = _send(client, outbound_ready, "still queued")
    _make_unknown(db_engine, outbound_ready, claimed["id"], "wamid.claimed")
    _make_unknown(db_engine, outbound_ready, no_external_id["id"], None)
    observed_at = now()

    candidates = claim_provider_reconciliation_candidates(
        now=observed_at,
        batch_size=10,
        retry_after_seconds=300,
    )

    assert candidates == [
        _candidate(outbound_ready, claimed, "wamid.claimed")
    ]
    with Session(db_engine) as session:
        message = session.get(
            Message,
            (outbound_ready["tenant"]["id"], claimed["id"]),
        )
        skipped = session.get(
            Message,
            (outbound_ready["tenant"]["id"], no_external_id["id"]),
        )
        still_queued = session.get(
            Message,
            (outbound_ready["tenant"]["id"], queued["id"]),
        )
    assert message is not None
    assert message.status == "unknown"
    assert message.next_attempt_at == observed_at + timedelta(seconds=300)
    assert skipped is not None and skipped.status == "unknown"
    assert still_queued is not None and still_queued.status == "queued"

    assert (
        claim_provider_reconciliation_candidates(
            now=observed_at,
            batch_size=10,
            retry_after_seconds=300,
        )
        == []
    )


def test_claim_excludes_inactive_connections_and_executes_bounded_backoff(
    client,
    outbound_ready,
    db_engine,
):
    message = _send(client, outbound_ready, "inactive connection")
    _make_unknown(db_engine, outbound_ready, message["id"], "wamid.inactive")
    with Session(db_engine) as session:
        connection = session.get(
            BusinessConnection,
            (
                outbound_ready["tenant"]["id"],
                outbound_ready["connection_id"],
            ),
        )
        assert connection is not None
        connection.status = "degraded"
        session.commit()

    assert claim_provider_reconciliation_candidates(batch_size=10) == []


def test_read_evidence_consumes_unknown_reservation(
    client,
    outbound_ready,
    db_engine,
):
    message = _send(client, outbound_ready, "provider read evidence")
    _make_unknown(db_engine, outbound_ready, message["id"], "wamid.read")

    applied = apply_provider_message_evidence(
        _candidate(outbound_ready, message, "wamid.read"),
        statuses=("failed", "accepted", "delivered", "read"),
    )

    reservation, bucket = _quota_state(
        db_engine,
        outbound_ready,
        message["id"],
    )
    with Session(db_engine) as session:
        stored = session.get(Message, (outbound_ready["tenant"]["id"], message["id"]))
    assert applied is True
    assert stored is not None
    assert stored.status == "read"
    assert stored.error_code is None
    assert reservation.status == "consumed"
    assert bucket.reserved == 0
    assert bucket.consumed == 1


def test_failed_evidence_releases_unknown_reservation(
    client,
    outbound_ready,
    db_engine,
):
    message = _send(client, outbound_ready, "provider failed evidence")
    _make_unknown(db_engine, outbound_ready, message["id"], "wamid.failed")

    applied = apply_provider_message_evidence(
        _candidate(outbound_ready, message, "wamid.failed"),
        statuses=("failed",),
    )

    reservation, bucket = _quota_state(
        db_engine,
        outbound_ready,
        message["id"],
    )
    with Session(db_engine) as session:
        stored = session.get(Message, (outbound_ready["tenant"]["id"], message["id"]))
    assert applied is True
    assert stored is not None
    assert stored.status == "failed"
    assert stored.error_code == "provider_active_evidence_failed"
    assert reservation.status == "released"
    assert bucket.reserved == 0
    assert bucket.consumed == 0


def test_empty_and_stale_evidence_preserve_newer_state(
    client,
    outbound_ready,
    db_engine,
):
    message = _send(client, outbound_ready, "stale provider evidence")
    _make_unknown(db_engine, outbound_ready, message["id"], "wamid.stale")
    candidate = _candidate(outbound_ready, message, "wamid.stale")

    assert apply_provider_message_evidence(candidate, statuses=()) is False
    assert apply_provider_message_evidence(
        candidate,
        statuses=("accepted",),
    )
    assert apply_provider_message_evidence(
        candidate,
        statuses=("failed",),
    ) is False

    reservation, bucket = _quota_state(
        db_engine,
        outbound_ready,
        message["id"],
    )
    with Session(db_engine) as session:
        stored = session.get(Message, (outbound_ready["tenant"]["id"], message["id"]))
    assert stored is not None and stored.status == "accepted"
    assert reservation.status == "consumed"
    assert bucket.reserved == 0
    assert bucket.consumed == 1


def test_provider_reconciliation_rejects_invalid_bounds_and_evidence(
    client,
    outbound_ready,
    db_engine,
):
    with pytest.raises(ValueError, match="batch_size"):
        claim_provider_reconciliation_candidates(batch_size=0)
    with pytest.raises(ValueError, match="retry_after_seconds"):
        claim_provider_reconciliation_candidates(retry_after_seconds=29)

    message = _send(client, outbound_ready, "invalid provider evidence")
    _make_unknown(db_engine, outbound_ready, message["id"], "wamid.invalid")
    candidate = _candidate(outbound_ready, message, "wamid.invalid")
    with pytest.raises(ValueError, match="unsupported status"):
        apply_provider_message_evidence(candidate, statuses=("guessed",))


def test_inactive_connection_after_claim_prevents_evidence_application(
    client,
    outbound_ready,
    db_engine,
):
    message = _send(client, outbound_ready, "connection changed after claim")
    _make_unknown(db_engine, outbound_ready, message["id"], "wamid.changed")
    candidate = _candidate(outbound_ready, message, "wamid.changed")
    with Session(db_engine) as session:
        connection = session.get(
            BusinessConnection,
            (
                outbound_ready["tenant"]["id"],
                outbound_ready["connection_id"],
            ),
        )
        assert connection is not None
        connection.status = "degraded"
        session.commit()

    assert apply_provider_message_evidence(
        candidate,
        statuses=("read",),
    ) is False


def test_claim_skips_missing_instance_and_reservation_requires_bucket_capacity(
    client,
    outbound_ready,
    db_engine,
):
    message = _send(client, outbound_ready, "missing provider instance")
    _make_unknown(db_engine, outbound_ready, message["id"], "wamid.instance")
    with Session(db_engine) as session:
        connection = session.get(
            BusinessConnection,
            (
                outbound_ready["tenant"]["id"],
                outbound_ready["connection_id"],
            ),
        )
        assert connection is not None
        connection.external_business_id = None
        reservation = session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == outbound_ready["tenant"]["id"],
                QuotaReservation.operation_id == message["id"],
            )
        ).scalar_one()
        bucket = session.execute(
            select(QuotaBucket).where(
                QuotaBucket.tenant_id == outbound_ready["tenant"]["id"],
                QuotaBucket.metric == "messages",
                QuotaBucket.period_start == reservation.period_start,
            )
        ).scalar_one()
        bucket.reserved = 0
        session.commit()
        assert (
            resolve_message_reservation(
                session,
                tenant_id=outbound_ready["tenant"]["id"],
                message_id=message["id"],
                target="consumed",
            )
            is False
        )
        session.rollback()

    assert claim_provider_reconciliation_candidates(batch_size=10) == []


def test_empty_identifiers_do_not_starve_valid_candidate_before_limit(
    client,
    outbound_ready,
    db_engine,
):
    invalid = _send(client, outbound_ready, "empty identifier candidate")
    valid = _send(client, outbound_ready, "valid candidate after empty identifier")
    _make_unknown(db_engine, outbound_ready, invalid["id"], "")
    _make_unknown(db_engine, outbound_ready, valid["id"], "wamid.valid-after-empty")

    candidates = claim_provider_reconciliation_candidates(batch_size=1)

    assert candidates == [
        _candidate(outbound_ready, valid, "wamid.valid-after-empty")
    ]


def test_quota_settlement_failure_preserves_unknown_message(
    client,
    outbound_ready,
    db_engine,
):
    message = _send(client, outbound_ready, "quota failure remains unknown")
    _make_unknown(db_engine, outbound_ready, message["id"], "wamid.quota-failure")
    with Session(db_engine) as session:
        reservation = session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == outbound_ready["tenant"]["id"],
                QuotaReservation.operation_id == message["id"],
            )
        ).scalar_one()
        bucket = session.execute(
            select(QuotaBucket).where(
                QuotaBucket.tenant_id == outbound_ready["tenant"]["id"],
                QuotaBucket.metric == "messages",
                QuotaBucket.period_start == reservation.period_start,
            )
        ).scalar_one()
        bucket.reserved = 0
        session.commit()

    assert apply_provider_message_evidence(
        _candidate(outbound_ready, message, "wamid.quota-failure"),
        statuses=("read",),
    ) is False

    with Session(db_engine) as session:
        stored = session.get(
            Message,
            (outbound_ready["tenant"]["id"], message["id"]),
        )
        assert stored is not None
        assert stored.status == "unknown"
        assert stored.error_code == "worker_lease_lost"
