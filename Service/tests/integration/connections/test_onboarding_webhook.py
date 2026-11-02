"""Onboarding QR reuse and provider webhook inbox/state transitions."""

import pytest
from helpers import FakeAdapter, setup_connection
from helpers import headers as _headers
from sqlalchemy import text

from app.workers.connection_worker import run_once


def test_onboarding_creates_once_and_returns_latest_qr(
    client, seed_operator
):
    fake = FakeAdapter()
    _, csrf, connection_id = setup_connection(client, seed_operator, fake)

    first = client.post(
        f"/api/v1/connections/{connection_id}/onboarding",
        headers=_headers(csrf, "onboarding-create-123456"),
    )
    assert first.status_code == 201, first.text
    first_data = first.json()["data"]
    assert first_data["qr_code"].endswith("qr-1")
    assert first.headers["cache-control"] == "no-store"

    second = client.post(
        f"/api/v1/connections/{connection_id}/onboarding",
        headers=_headers(csrf, "onboarding-create-123456"),
    )
    assert second.status_code == 200, second.text
    assert second.json()["data"]["intent_id"] == first_data["intent_id"]
    assert second.json()["data"]["qr_code"].endswith("qr-2")
    assert fake.qr_count == 2
    assert len(fake.created) == 1
    assert len(fake.webhooks) == 1
    assert fake.webhooks[0][1].endswith(
        f"/api/v1/webhooks/provider/{connection_id}"
    )
    assert fake.webhooks[0][2] == "webhook-secret"


def test_webhook_is_deduplicated_and_drives_pending_to_active(
    client, seed_operator, db_engine
):
    fake = FakeAdapter()
    _, csrf, connection_id = setup_connection(client, seed_operator, fake)
    onboarding = client.post(
        f"/api/v1/connections/{connection_id}/onboarding",
        headers=_headers(csrf, "onboarding-create-123456"),
    )
    assert onboarding.status_code == 201

    payload = {
        "event": "connection.update",
        "instance": fake.created[0],
        "date_time": "2026-10-22T05:17:58.605Z",
        "apikey": "<redacted>",
        "data": {
            "instance": fake.created[0],
            "state": "open",
            "statusReason": 200,
            "wuid": "8613800000000@s.whatsapp.net",
        },
    }
    headers = {"X-WA-Webhook-Token": "webhook-secret"}
    first = client.post(
        f"/api/v1/webhooks/provider/{connection_id}", json=payload, headers=headers
    )
    assert first.status_code == 200, first.text
    after_first = client.get(
        f"/api/v1/connections/{connection_id}"
    ).json()["data"]
    assert after_first["version"] > 1

    duplicate = client.post(
        f"/api/v1/webhooks/provider/{connection_id}", json=payload, headers=headers
    )
    assert duplicate.status_code == 200

    current = client.get(f"/api/v1/connections/{connection_id}").json()["data"]
    assert current["status"] == "active"
    assert current["phone_e164"] == "+8613800000000"
    assert current["version"] == after_first["version"]

    settled = client.post(
        f"/api/v1/connections/{connection_id}/onboarding",
        headers=_headers(csrf, "onboarding-create-123456"),
    )
    assert settled.status_code == 200
    assert settled.json()["data"]["status"] == "active"
    assert settled.json()["data"]["qr_code"] is None
    assert fake.qr_count == 1

    with db_engine.connect() as connection:
        inbox_count = connection.execute(
            text("SELECT COUNT(*) FROM connection_event_inbox")
        ).scalar_one()
        event_count = connection.execute(
            text("SELECT COUNT(*) FROM connection_events")
        ).scalar_one()
    assert inbox_count == 1
    assert event_count == 3

    rejected = client.post(
        f"/api/v1/webhooks/provider/{connection_id}",
        json=payload,
        headers={"X-WA-Webhook-Token": "wrong"},
    )
    assert rejected.status_code == 401
    assert rejected.json()["error"]["code"] == "AUTH_REQUIRED"


@pytest.mark.parametrize("provider_state", ["close", "open", "connecting"])
def test_late_provider_event_does_not_regress_revoked_connection(
    client, seed_operator, provider_state
):
    fake = FakeAdapter()
    _, csrf, connection_id = setup_connection(client, seed_operator, fake)
    onboarding = client.post(
        f"/api/v1/connections/{connection_id}/onboarding",
        headers=_headers(csrf, "onboarding-create-123456"),
    )
    assert onboarding.status_code == 201
    revoked = client.post(
        f"/api/v1/connections/{connection_id}/revoke",
        headers=_headers(csrf, "connection-revoke-123456"),
    )
    assert revoked.status_code == 202
    assert run_once(settings=client.app.state.settings, adapter=fake)

    late_event = client.post(
        f"/api/v1/webhooks/provider/{connection_id}",
        json={
            "event": "connection.update",
            "instance": fake.created[0],
            "date_time": "2026-10-22T05:18:58.605Z",
            "apikey": "<redacted>",
            "data": {"state": provider_state, "statusReason": 401},
        },
        headers={"X-WA-Webhook-Token": "webhook-secret"},
    )
    assert late_event.status_code == 200
    assert (
        client.get(f"/api/v1/connections/{connection_id}").json()["data"]["status"]
        == "revoked"
    )
