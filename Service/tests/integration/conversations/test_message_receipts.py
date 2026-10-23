"""T04-B/F06.02A 发送回执耐久化、关联与单调合并。"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.integrations.providers.base import ProviderSendResult
from app.modules.conversations.models import Message, MessageReceipt
from app.workers.message_worker import run_once

_WEBHOOK_HEADERS = {"X-WA-Webhook-Token": "webhook-secret"}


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
            "text": "receipt outbound",
            "purpose": "service",
            "business_basis": {
                "type": "inbound_reply",
                "id": setup["basis_id"],
            },
        },
        headers=_headers(setup["csrf"], "message-receipt-send"),
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]


class AcceptedAdapter:
    def __init__(self, external_message_id: str) -> None:
        self.external_message_id = external_message_id
        self.calls = 0

    def send_text(
        self,
        external_id: str,
        recipient: str,
        text: str,
    ) -> ProviderSendResult:
        del external_id, recipient, text
        self.calls += 1
        return ProviderSendResult(
            external_message_id=self.external_message_id,
            status="PENDING",
        )


def _event_at(offset_seconds: int) -> str:
    value = datetime(2026, 10, 23, 9, 0, tzinfo=UTC) + timedelta(
        seconds=offset_seconds
    )
    return value.isoformat().replace("+00:00", "Z")


def _post(
    client,
    connection_id: str,
    *,
    event: str,
    instance: str,
    external_message_id: str,
    status: str | int,
    offset: int,
):
    if event == "messages.update":
        data = [
            {
                "key": {
                    "id": external_message_id,
                    "remoteJid": "8613800000000@s.whatsapp.net",
                    "fromMe": True,
                },
                "update": {"status": status},
            }
        ]
    else:
        data = {
            "key": {
                "id": external_message_id,
                "remoteJid": "8613800000000@s.whatsapp.net",
                "fromMe": True,
            },
            "status": status,
        }
    return client.post(
        f"/api/v1/webhooks/provider/{connection_id}",
        json={
            "event": event,
            "instance": instance,
            "date_time": _event_at(offset),
            "data": data,
        },
        headers=_WEBHOOK_HEADERS,
    )


def test_receipts_are_monotonic_across_send_and_message_updates(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    queued = _send(client, outbound_ready)
    external_id = f"wamid.{uuid.uuid4().hex}"
    assert (
        run_once(
            settings=client.app.state.settings,
            adapter=AcceptedAdapter(external_id),
        )
        is True
    )

    assert (
        _post(
            client,
            outbound_ready["connection_id"],
            event="send.message.update",
            instance=outbound_ready["instance"],
            external_message_id=external_id,
            status="SERVER_ACK",
            offset=1,
        ).status_code
        == 200
    )
    assert (
        _post(
            client,
            outbound_ready["connection_id"],
            event="messages.update",
            instance=outbound_ready["instance"],
            external_message_id=external_id,
            status=3,
            offset=2,
        ).status_code
        == 200
    )
    assert (
        _post(
            client,
            outbound_ready["connection_id"],
            event="messages.update",
            instance=outbound_ready["instance"],
            external_message_id=external_id,
            status=4,
            offset=3,
        ).status_code
        == 200
    )
    assert (
        _post(
            client,
            outbound_ready["connection_id"],
            event="messages.update",
            instance=outbound_ready["instance"],
            external_message_id=external_id,
            status=3,
            offset=4,
        ).status_code
        == 200
    )

    with Session(db_engine) as session:
        message = session.get(
            Message,
            (outbound_ready["tenant"]["id"], queued["id"]),
        )
        receipts = list(
            session.execute(
                select(MessageReceipt).order_by(MessageReceipt.occurred_at)
            ).scalars()
        )
    assert message is not None
    assert message.status == "read"
    assert [row.status for row in receipts] == [
        "accepted",
        "delivered",
        "read",
        "delivered",
    ]
    assert all(row.message_id == queued["id"] for row in receipts)


def test_late_failure_does_not_regress_delivered(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    queued = _send(client, outbound_ready)
    external_id = f"wamid.{uuid.uuid4().hex}"
    assert (
        run_once(
            settings=client.app.state.settings,
            adapter=AcceptedAdapter(external_id),
        )
        is True
    )
    assert (
        _post(
            client,
            outbound_ready["connection_id"],
            event="messages.update",
            instance=outbound_ready["instance"],
            external_message_id=external_id,
            status="DELIVERY_ACK",
            offset=10,
        ).status_code
        == 200
    )
    assert (
        _post(
            client,
            outbound_ready["connection_id"],
            event="messages.update",
            instance=outbound_ready["instance"],
            external_message_id=external_id,
            status="FAILED",
            offset=11,
        ).status_code
        == 200
    )
    with Session(db_engine) as session:
        message = session.get(
            Message,
            (outbound_ready["tenant"]["id"], queued["id"]),
        )
    assert message is not None and message.status == "delivered"


def test_early_receipt_is_stored_then_matched_by_external_id(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    queued = _send(client, outbound_ready)
    external_id = f"wamid.{uuid.uuid4().hex}"
    early = _post(
        client,
        outbound_ready["connection_id"],
        event="messages.update",
        instance=outbound_ready["instance"],
        external_message_id=external_id,
        status=3,
        offset=20,
    )
    assert early.status_code == 200
    with Session(db_engine) as session:
        receipt = session.execute(select(MessageReceipt)).scalar_one()
    assert receipt.message_id is None

    assert (
        run_once(
            settings=client.app.state.settings,
            adapter=AcceptedAdapter(external_id),
        )
        is True
    )
    with Session(db_engine) as session:
        message = session.get(
            Message,
            (outbound_ready["tenant"]["id"], queued["id"]),
        )
        receipt = session.execute(select(MessageReceipt)).scalar_one()
    assert message is not None
    assert message.status == "delivered"
    assert message.external_message_id == external_id
    assert receipt.message_id == queued["id"]
    assert receipt.matched_at is not None


def test_receipt_replay_is_deduplicated(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    _send(client, outbound_ready)
    external_id = f"wamid.{uuid.uuid4().hex}"
    assert (
        run_once(
            settings=client.app.state.settings,
            adapter=AcceptedAdapter(external_id),
        )
        is True
    )
    payload = {
        "event": "messages.update",
        "instance": outbound_ready["instance"],
        "date_time": _event_at(30),
        "data": [
            {
                "key": {
                    "id": external_id,
                    "remoteJid": "8613800000000@s.whatsapp.net",
                    "fromMe": True,
                },
                "update": {"status": 3},
            }
        ],
    }
    for _ in range(2):
        response = client.post(
            f"/api/v1/webhooks/provider/{outbound_ready['connection_id']}",
            json=payload,
            headers=_WEBHOOK_HEADERS,
        )
        assert response.status_code == 200
    with Session(db_engine) as session:
        count = session.execute(
            select(func.count()).select_from(MessageReceipt)
        ).scalar_one()
    assert count == 1


def test_receipt_external_id_is_scoped_to_connection(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    _send(client, outbound_ready)
    response = _post(
        client,
        outbound_ready["secondary_connection_id"],
        event="messages.update",
        instance=outbound_ready["secondary_instance"],
        external_message_id="wamid.other-connection",
        status=4,
        offset=40,
    )
    assert response.status_code == 200
    with Session(db_engine) as session:
        receipt = session.execute(select(MessageReceipt)).scalar_one()
    assert receipt.message_id is None


def test_flat_evolution_messages_update_uses_key_id_for_correlation(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    queued = _send(client, outbound_ready)
    external_id = f"wamid.{uuid.uuid4().hex}"
    assert (
        run_once(
            settings=client.app.state.settings,
            adapter=AcceptedAdapter(external_id),
        )
        is True
    )

    for offset, status in ((50, "DELIVERY_ACK"), (51, "READ")):
        response = client.post(
            f"/api/v1/webhooks/provider/{outbound_ready['connection_id']}",
            json={
                "event": "messages.update",
                "instance": outbound_ready["instance"],
                "date_time": _event_at(offset),
                "data": {
                    "instanceId": "provider-instance-row",
                    "messageId": f"provider-row-{offset}",
                    "keyId": external_id,
                    "fromMe": True,
                    "status": status,
                    "remoteJid": "8613800000000@s.whatsapp.net",
                },
            },
            headers=_WEBHOOK_HEADERS,
        )
        assert response.status_code == 200

    with Session(db_engine) as session:
        message = session.get(
            Message,
            (outbound_ready["tenant"]["id"], queued["id"]),
        )
        receipts = list(
            session.execute(
                select(MessageReceipt)
                .where(MessageReceipt.external_message_id == external_id)
                .order_by(MessageReceipt.occurred_at)
            ).scalars()
        )
    assert message is not None and message.status == "read"
    assert [row.status for row in receipts] == ["delivered", "read"]
    assert all(row.message_id == queued["id"] for row in receipts)


def test_flat_messages_update_without_key_id_is_ignored(
    client,
    outbound_ready,
    configure_inbound_adapter,
    db_engine,
):
    queued = _send(client, outbound_ready)
    external_id = f"wamid.{uuid.uuid4().hex}"
    assert (
        run_once(
            settings=client.app.state.settings,
            adapter=AcceptedAdapter(external_id),
        )
        is True
    )

    response = client.post(
        f"/api/v1/webhooks/provider/{outbound_ready['connection_id']}",
        json={
            "event": "messages.update",
            "instance": outbound_ready["instance"],
            "date_time": _event_at(60),
            "data": {
                "instanceId": "provider-instance-row",
                "messageId": "provider-row-only",
                "fromMe": True,
                "status": "READ",
                "remoteJid": "8613800000000@s.whatsapp.net",
            },
        },
        headers=_WEBHOOK_HEADERS,
    )
    assert response.status_code == 200

    with Session(db_engine) as session:
        message = session.get(
            Message,
            (outbound_ready["tenant"]["id"], queued["id"]),
        )
        receipt_count = session.execute(
            select(func.count()).select_from(MessageReceipt)
        ).scalar_one()
    assert message is not None and message.status == "accepted"
    assert receipt_count == 0
