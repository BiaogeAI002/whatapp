"""T04-B/F06.02A 独立消息 worker：复核、尝试、额度与 unknown 安全。"""

import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.integrations.providers.base import ProviderError, ProviderSendResult
from app.modules.connections.models import BusinessConnection
from app.modules.conversations.models import (
    DeliveryAttempt,
    Message,
    MessagePolicyCheck,
    QuotaBucket,
    QuotaReservation,
)
from app.modules.identity.models import MemberRole
from app.workers.message_worker import run_once


def _headers(csrf: str, key: str) -> dict[str, str]:
    return {
        "Origin": "http://testserver",
        "X-CSRF-Token": csrf,
        "Idempotency-Key": key,
    }


def _send(
    client,
    setup: dict,
    *,
    key: str = "message-worker-send",
    text: str = "worker outbound",
) -> dict:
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
        headers=_headers(setup["csrf"], key),
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]


class SuccessAdapter:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    def send_text(
        self,
        external_id: str,
        recipient: str,
        text: str,
    ) -> ProviderSendResult:
        self.calls.append((external_id, recipient, text))
        return ProviderSendResult(
            external_message_id="wamid.worker-accepted",
            status="PENDING",
        )


class RejectAdapter:
    def send_text(self, external_id: str, recipient: str, text: str) -> ProviderSendResult:
        del external_id, recipient, text
        raise ProviderError(
            "provider_request_failed_400",
            http_status=400,
        )


class UnknownAdapter:
    def __init__(self) -> None:
        self.calls = 0

    def send_text(self, external_id: str, recipient: str, text: str) -> ProviderSendResult:
        del external_id, recipient, text
        self.calls += 1
        raise ProviderError("provider_unavailable")


def _message_rows(db_engine, tenant_id: str, message_id: str) -> tuple:
    with Session(db_engine) as session:
        message = session.get(Message, (tenant_id, message_id))
        attempt = session.execute(
            select(DeliveryAttempt).where(
                DeliveryAttempt.tenant_id == tenant_id,
                DeliveryAttempt.message_id == message_id,
            )
        ).scalar_one()
        policy = session.execute(
            select(MessagePolicyCheck).where(
                MessagePolicyCheck.tenant_id == tenant_id,
                MessagePolicyCheck.message_id == message_id,
            )
        ).scalar_one()
        reservation = session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == tenant_id,
                QuotaReservation.operation_id == message_id,
            )
        ).scalar_one()
    return message, attempt, policy, reservation


def _bucket_counts(db_engine, tenant_id: str) -> tuple[int, int]:
    with Session(db_engine) as session:
        bucket = session.execute(
            select(QuotaBucket).where(
                QuotaBucket.tenant_id == tenant_id,
                QuotaBucket.metric == "messages",
            )
        ).scalar_one()
    return bucket.reserved, bucket.consumed


def test_worker_rechecks_and_accepts_text(
    client,
    outbound_ready,
    db_engine,
):
    queued = _send(client, outbound_ready, text="worker accepted")
    adapter = SuccessAdapter()

    assert run_once(settings=client.app.state.settings, adapter=adapter) is True
    message, attempt, policy, reservation = _message_rows(
        db_engine,
        outbound_ready["tenant"]["id"],
        queued["id"],
    )

    assert adapter.calls == [
        (
            outbound_ready["instance"],
            "8613800000000@s.whatsapp.net",
            "worker accepted",
        )
    ]
    assert message.status == "accepted"
    assert message.external_message_id == "wamid.worker-accepted"
    assert message.dispatch_generation == 1
    assert attempt.outcome == "accepted"
    assert attempt.external_id == "wamid.worker-accepted"
    assert policy.decision == "allow"
    assert reservation.status == "consumed"


def test_worker_cancels_when_current_permission_was_revoked(
    client,
    outbound_ready,
    db_engine,
):
    queued = _send(client, outbound_ready, text="permission revoked")
    with db_engine.begin() as connection:
        connection.execute(
            delete(MemberRole).where(
                MemberRole.tenant_id == outbound_ready["tenant"]["id"],
                MemberRole.membership_id == outbound_ready["member_id"],
            )
        )
    adapter = SuccessAdapter()

    assert run_once(settings=client.app.state.settings, adapter=adapter) is True
    with Session(db_engine) as session:
        message = session.get(
            Message,
            (outbound_ready["tenant"]["id"], queued["id"]),
        )
        policy = session.execute(
            select(MessagePolicyCheck).where(
                MessagePolicyCheck.message_id == queued["id"]
            )
        ).scalar_one()
        reservation = session.execute(
            select(QuotaReservation).where(
                QuotaReservation.operation_id == queued["id"]
            )
        ).scalar_one()
    assert adapter.calls == []
    assert message is not None and message.status == "cancelled"
    assert policy.decision == "deny"
    assert policy.reason_code == "sender_permission_revoked"
    assert reservation.status == "released"


def test_worker_cancels_when_connection_became_inactive(
    client,
    outbound_ready,
    db_engine,
):
    queued = _send(client, outbound_ready, text="connection disabled")
    with Session(db_engine) as session:
        connection = session.get(
            BusinessConnection,
            (outbound_ready["tenant"]["id"], outbound_ready["connection_id"]),
        )
        assert connection is not None
        connection.status = "disabled"
        session.commit()
    adapter = SuccessAdapter()

    assert run_once(settings=client.app.state.settings, adapter=adapter) is True
    with Session(db_engine) as session:
        message = session.get(Message, (outbound_ready["tenant"]["id"], queued["id"]))
        policy = session.execute(
            select(MessagePolicyCheck).where(
                MessagePolicyCheck.message_id == queued["id"]
            )
        ).scalar_one()
    assert adapter.calls == []
    assert message is not None and message.status == "cancelled"
    assert policy.reason_code == "connection_not_active"


def test_worker_definite_rejection_releases_quota(
    client,
    outbound_ready,
    db_engine,
):
    queued = _send(client, outbound_ready, text="provider rejects")

    assert (
        run_once(
            settings=client.app.state.settings,
            adapter=RejectAdapter(),
        )
        is True
    )
    message, attempt, policy, reservation = _message_rows(
        db_engine,
        outbound_ready["tenant"]["id"],
        queued["id"],
    )
    assert message.status == "failed"
    assert attempt.outcome == "rejected"
    assert policy.decision == "allow"
    assert reservation.status == "released"


def test_worker_unknown_is_terminal_and_never_resent(
    client,
    outbound_ready,
    db_engine,
):
    queued = _send(client, outbound_ready, text="unknown send")
    adapter = UnknownAdapter()

    assert run_once(settings=client.app.state.settings, adapter=adapter) is True
    assert run_once(settings=client.app.state.settings, adapter=adapter) is False
    message, attempt, policy, reservation = _message_rows(
        db_engine,
        outbound_ready["tenant"]["id"],
        queued["id"],
    )
    assert adapter.calls == 1
    assert message.status == "unknown"
    assert attempt.outcome == "unknown"
    assert policy.decision == "allow"
    # unknown 可能已送达：额度仍在账上，不能被释放后二次花用。
    assert _bucket_counts(db_engine, outbound_ready["tenant"]["id"]) == (1, 0)
    assert reservation.status == "reconciliation_required"


def test_worker_does_not_resend_inbound_or_non_queued_rows(
    client,
    outbound_ready,
    db_engine,
):
    _send(client, outbound_ready, text="already processed")
    with Session(db_engine) as session:
        message = session.execute(
            select(Message).where(Message.direction == "outbound")
        ).scalar_one()
        message.status = "accepted"
        session.commit()
    adapter = SuccessAdapter()
    assert run_once(settings=client.app.state.settings, adapter=adapter) is False
    assert adapter.calls == []
