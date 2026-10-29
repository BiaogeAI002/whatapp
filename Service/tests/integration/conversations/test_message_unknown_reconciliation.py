"""F21.02-E trusted receipt correlation and quota reconciliation."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.connections.models import BusinessConnection
from app.modules.conversations.message_reconciliation import (
    recover_stale_submitting_messages,
)
from app.modules.conversations.models import (
    DeliveryAttempt,
    Message,
    MessageReceipt,
    QuotaBucket,
    QuotaReservation,
)
from app.modules.identity.services.common import now

_WEBHOOK_HEADERS = {"X-WA-Webhook-Token": "webhook-secret"}


def _headers(csrf: str, key: str) -> dict[str, str]:
    return {
        "Origin": "http://testserver",
        "X-CSRF-Token": csrf,
        "Idempotency-Key": key,
    }


def _send(client, setup: dict, text: str = "unknown reconciliation") -> dict:
    client_message_id = str(uuid.uuid4())
    response = client.post(
        f"/api/v1/conversations/{setup['conversation']['id']}/messages",
        json={
            "client_message_id": client_message_id,
            "kind": "text",
            "text": text,
            "purpose": "service",
            "business_basis": {
                "type": "inbound_reply",
                "id": setup["basis_id"],
            },
        },
        headers=_headers(setup["csrf"], f"unknown-reconcile-{uuid.uuid4()}"),
    )
    assert response.status_code == 202, response.text
    return {
        **response.json()["data"],
        "client_message_id": client_message_id,
    }


def _make_unknown(
    db_engine,
    setup: dict,
    queued: dict,
    *,
    external_message_id: str | None = None,
) -> None:
    with Session(db_engine) as session:
        message = session.get(Message, (setup["tenant"]["id"], queued["id"]))
        assert message is not None
        message.status = "submitting"
        message.dispatch_generation = 1
        message.external_message_id = external_message_id
        message.version += 1
        session.add(
            DeliveryAttempt(
                tenant_id=setup["tenant"]["id"],
                message_id=queued["id"],
                attempt=1,
                dispatch_generation=1,
                outcome=None,
                rejection_retryable=False,
                external_id=None,
                error_code=None,
                next_retry_at=None,
                started_at=now() - timedelta(minutes=5),
                finished_at=None,
            )
        )
        session.commit()
    assert recover_stale_submitting_messages(
        tenant_id=setup["tenant"]["id"],
        older_than_seconds=120,
    ) == {"scanned": 1, "recovered": 1}


def _make_submitting(db_engine, setup: dict, queued: dict) -> None:
    with Session(db_engine) as session:
        message = session.get(Message, (setup["tenant"]["id"], queued["id"]))
        assert message is not None
        message.status = "submitting"
        message.dispatch_generation = 1
        message.version += 1
        session.add(
            DeliveryAttempt(
                tenant_id=setup["tenant"]["id"],
                message_id=queued["id"],
                attempt=1,
                dispatch_generation=1,
                outcome=None,
                rejection_retryable=False,
                external_id=None,
                error_code=None,
                next_retry_at=None,
                started_at=now(),
                finished_at=None,
            )
        )
        session.commit()


def _state(db_engine, setup: dict, message_id: str):
    with Session(db_engine) as session:
        message = session.get(Message, (setup["tenant"]["id"], message_id))
        reservation = session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == setup["tenant"]["id"],
                QuotaReservation.operation_id == message_id,
            )
        ).scalar_one()
        bucket = session.execute(
            select(QuotaBucket).where(
                QuotaBucket.tenant_id == setup["tenant"]["id"],
                QuotaBucket.metric == reservation.metric,
                QuotaBucket.period_start == reservation.period_start,
            )
        ).scalar_one()
    return message, reservation, bucket


def _event_at(offset_seconds: int) -> str:
    value = datetime(2026, 10, 28, 9, 0, tzinfo=UTC) + timedelta(
        seconds=offset_seconds
    )
    return value.isoformat().replace("+00:00", "Z")


def _payload(
    *,
    instance: str,
    external_message_id: str,
    status: str | int,
    offset: int,
    correlation_ref: str | None,
) -> dict:
    item = {
        "key": {
            "id": external_message_id,
            "remoteJid": "8613800000000@s.whatsapp.net",
            "fromMe": True,
        },
        "update": {"status": status},
    }
    if correlation_ref is not None:
        item["correlationRef"] = correlation_ref
    return {
        "event": "messages.update",
        "instance": instance,
        "date_time": _event_at(offset),
        "data": item,
    }


def _post(
    client,
    connection_id: str,
    *,
    instance: str,
    external_message_id: str,
    status: str | int,
    offset: int,
    correlation_ref: str | None = None,
):
    return client.post(
        f"/api/v1/webhooks/provider/{connection_id}",
        json=_payload(
            instance=instance,
            external_message_id=external_message_id,
            status=status,
            offset=offset,
            correlation_ref=correlation_ref,
        ),
        headers=_WEBHOOK_HEADERS,
    )


@pytest.mark.parametrize(
    ("provider_status", "expected"),
    [(1, "accepted"), (3, "delivered"), (4, "read")],
)
def test_external_id_evidence_consumes_reconciliation_reservation(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
    provider_status,
    expected,
):
    queued = _send(client, outbound_ready)
    external_id = f"wamid.{uuid.uuid4().hex}"
    _make_unknown(
        db_engine,
        outbound_ready,
        queued,
        external_message_id=external_id,
    )

    assert (
        _post(
            client,
            outbound_ready["connection_id"],
            instance=outbound_ready["instance"],
            external_message_id=external_id,
            status=provider_status,
            offset=provider_status,
        ).status_code
        == 200
    )

    message, reservation, bucket = _state(
        db_engine,
        outbound_ready,
        queued["id"],
    )
    assert message is not None and message.status == expected
    assert reservation.status == "consumed"
    assert bucket.reserved == 0
    assert bucket.consumed == 1


def test_uuid_correlation_failure_releases_reconciliation_reservation(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    queued = _send(client, outbound_ready)
    _make_unknown(db_engine, outbound_ready, queued)
    external_id = f"wamid.{uuid.uuid4().hex}"

    response = _post(
        client,
        outbound_ready["connection_id"],
        instance=outbound_ready["instance"],
        external_message_id=external_id,
        status="FAILED",
        offset=10,
        correlation_ref=queued["client_message_id"],
    )
    assert response.status_code == 200

    message, reservation, bucket = _state(db_engine, outbound_ready, queued["id"])
    assert message is not None
    assert message.status == "failed"
    assert message.external_message_id == external_id
    assert reservation.status == "released"
    assert bucket.reserved == 0
    assert bucket.consumed == 0
    with Session(db_engine) as session:
        receipt = session.execute(select(MessageReceipt)).scalar_one()
    assert receipt.message_id == queued["id"]
    assert receipt.correlation_ref == queued["client_message_id"]


def test_correlation_success_reconciles_submitting_attempt_and_reserved_quota(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    queued = _send(client, outbound_ready)
    _make_submitting(db_engine, outbound_ready, queued)
    external_id = f"wamid.{uuid.uuid4().hex}"

    assert (
        _post(
            client,
            outbound_ready["connection_id"],
            instance=outbound_ready["instance"],
            external_message_id=external_id,
            status=4,
            offset=15,
            correlation_ref=queued["client_message_id"],
        ).status_code
        == 200
    )

    message, reservation, bucket = _state(db_engine, outbound_ready, queued["id"])
    assert message is not None and message.status == "read"
    assert reservation.status == "consumed"
    assert bucket.reserved == 0
    assert bucket.consumed == 1
    with Session(db_engine) as session:
        attempt = session.execute(
            select(DeliveryAttempt).where(
                DeliveryAttempt.tenant_id == outbound_ready["tenant"]["id"],
                DeliveryAttempt.message_id == queued["id"],
            )
        ).scalar_one()
    assert attempt.outcome == "accepted"
    assert attempt.external_id == external_id
    assert attempt.finished_at is not None


def test_correlation_failure_reconciles_submitting_attempt_and_releases_quota(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    queued = _send(client, outbound_ready)
    _make_submitting(db_engine, outbound_ready, queued)
    external_id = f"wamid.{uuid.uuid4().hex}"

    assert (
        _post(
            client,
            outbound_ready["connection_id"],
            instance=outbound_ready["instance"],
            external_message_id=external_id,
            status="FAILED",
            offset=16,
            correlation_ref=queued["client_message_id"],
        ).status_code
        == 200
    )

    message, reservation, bucket = _state(db_engine, outbound_ready, queued["id"])
    assert message is not None and message.status == "failed"
    assert reservation.status == "released"
    assert bucket.reserved == 0
    with Session(db_engine) as session:
        attempt = session.execute(
            select(DeliveryAttempt).where(
                DeliveryAttempt.tenant_id == outbound_ready["tenant"]["id"],
                DeliveryAttempt.message_id == queued["id"],
            )
        ).scalar_one()
    assert attempt.outcome == "rejected"
    assert attempt.error_code == "provider_receipt_failed"


def test_correlation_does_not_advance_a_queued_intent_before_provider_claim(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    queued = _send(client, outbound_ready)
    external_id = f"wamid.{uuid.uuid4().hex}"

    assert (
        _post(
            client,
            outbound_ready["connection_id"],
            instance=outbound_ready["instance"],
            external_message_id=external_id,
            status=4,
            offset=17,
            correlation_ref=queued["client_message_id"],
        ).status_code
        == 200
    )

    message, reservation, bucket = _state(db_engine, outbound_ready, queued["id"])
    assert message is not None and message.status == "queued"
    assert reservation.status == "reserved"
    assert bucket.reserved == 1
    with Session(db_engine) as session:
        receipt = session.execute(select(MessageReceipt)).scalar_one()
    assert receipt.message_id is None


def test_late_failure_after_read_keeps_message_and_consumed_quota(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    queued = _send(client, outbound_ready)
    _make_unknown(db_engine, outbound_ready, queued)
    external_id = f"wamid.{uuid.uuid4().hex}"
    assert (
        _post(
            client,
            outbound_ready["connection_id"],
            instance=outbound_ready["instance"],
            external_message_id=external_id,
            status=4,
            offset=20,
            correlation_ref=queued["client_message_id"],
        ).status_code
        == 200
    )
    before_version = _state(db_engine, outbound_ready, queued["id"])[0].version

    assert (
        _post(
            client,
            outbound_ready["connection_id"],
            instance=outbound_ready["instance"],
            external_message_id=external_id,
            status="FAILED",
            offset=21,
            correlation_ref=queued["client_message_id"],
        ).status_code
        == 200
    )

    message, reservation, bucket = _state(db_engine, outbound_ready, queued["id"])
    assert message is not None
    assert message.status == "read"
    assert message.version == before_version
    assert reservation.status == "consumed"
    assert bucket.reserved == 0
    assert bucket.consumed == 1


def test_invalid_uuid_correlation_keeps_unknown_quota_pending(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    queued = _send(client, outbound_ready)
    _make_unknown(db_engine, outbound_ready, queued)
    external_id = f"wamid.{uuid.uuid4().hex}"

    assert (
        _post(
            client,
            outbound_ready["connection_id"],
            instance=outbound_ready["instance"],
            external_message_id=external_id,
            status=4,
            offset=30,
            correlation_ref="not-a-uuid",
        ).status_code
        == 200
    )

    message, reservation, bucket = _state(db_engine, outbound_ready, queued["id"])
    assert message is not None and message.status == "unknown"
    assert reservation.status == "reconciliation_required"
    assert bucket.reserved == 1
    with Session(db_engine) as session:
        receipt = session.execute(select(MessageReceipt)).scalar_one()
    assert receipt.message_id is None
    assert receipt.correlation_ref is None


def test_correlation_is_scoped_to_the_receipt_connection(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    queued = _send(client, outbound_ready)
    _make_unknown(db_engine, outbound_ready, queued)

    assert (
        _post(
            client,
            outbound_ready["secondary_connection_id"],
            instance=outbound_ready["secondary_instance"],
            external_message_id=f"wamid.{uuid.uuid4().hex}",
            status=4,
            offset=40,
            correlation_ref=queued["client_message_id"],
        ).status_code
        == 200
    )

    message, reservation, bucket = _state(db_engine, outbound_ready, queued["id"])
    assert message is not None and message.status == "unknown"
    assert reservation.status == "reconciliation_required"
    assert bucket.reserved == 1
    with Session(db_engine) as session:
        receipt = session.execute(select(MessageReceipt)).scalar_one()
    assert receipt.message_id is None


def test_correlation_is_scoped_to_the_receipt_tenant(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    queued = _send(client, outbound_ready)
    _make_unknown(db_engine, outbound_ready, queued)
    with Session(db_engine) as session:
        other_connection = session.get(
            BusinessConnection,
            (
                outbound_ready["other_tenant"]["id"],
                outbound_ready["other_connection_id"],
            ),
        )
    assert other_connection is not None

    assert (
        _post(
            client,
            outbound_ready["other_connection_id"],
            instance=other_connection.external_business_id or "",
            external_message_id=f"wamid.{uuid.uuid4().hex}",
            status=4,
            offset=50,
            correlation_ref=queued["client_message_id"],
        ).status_code
        == 200
    )

    message, reservation, bucket = _state(db_engine, outbound_ready, queued["id"])
    assert message is not None and message.status == "unknown"
    assert reservation.status == "reconciliation_required"
    assert bucket.reserved == 1
    with Session(db_engine) as session:
        receipt = session.execute(
            select(MessageReceipt).where(
                MessageReceipt.tenant_id == outbound_ready["other_tenant"]["id"]
            )
        ).scalar_one()
    assert receipt.message_id is None


def test_correlation_receipt_replay_does_not_release_quota_twice(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    queued = _send(client, outbound_ready)
    _make_unknown(db_engine, outbound_ready, queued)
    payload = _payload(
        instance=outbound_ready["instance"],
        external_message_id=f"wamid.{uuid.uuid4().hex}",
        status="FAILED",
        offset=60,
        correlation_ref=queued["client_message_id"],
    )

    for _ in range(2):
        response = client.post(
            f"/api/v1/webhooks/provider/{outbound_ready['connection_id']}",
            json=payload,
            headers=_WEBHOOK_HEADERS,
        )
        assert response.status_code == 200

    message, reservation, bucket = _state(db_engine, outbound_ready, queued["id"])
    assert message is not None and message.status == "failed"
    assert reservation.status == "released"
    assert bucket.reserved == 0
    assert bucket.consumed == 0
    with Session(db_engine) as session:
        count = session.execute(
            select(func.count()).select_from(MessageReceipt)
        ).scalar_one()
    assert count == 1
