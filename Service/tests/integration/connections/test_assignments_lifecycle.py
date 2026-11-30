"""API05 assignments, lifecycle jobs, capabilities and events."""

from helpers import FakeAdapter, headers, setup_connection
from sqlalchemy import text

from app.integrations.providers.base import ProviderError
from app.workers.connection_worker import run_once


def test_assignment_capabilities_and_events(client, seed_operator, make_organization):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)

    organization_id = make_organization(tenant_id=tenant["id"], name="Support")["id"]

    assignment = client.post(
        f"/api/v1/connections/{connection_id}/assignments",
        json={
            "organization_id": organization_id,
            "actions": ["connections.read", "messages.send"],
        },
        headers=headers(csrf, "assignment-create-123456"),
    )
    assert assignment.status_code == 201, assignment.text
    assert assignment.json()["data"]["organization_id"] == organization_id

    current = client.get(f"/api/v1/connections/{connection_id}").json()["data"]
    assert current["organization_ids"] == [organization_id]
    capabilities = client.get(
        f"/api/v1/connections/{connection_id}/capabilities"
    )
    assert capabilities.json()["data"] == {
        "messaging": "unverified",
        "send_media": "unverified",
        "send_template": "unverified",
        "remote_delete": "unverified",
    }
    events = client.get(f"/api/v1/connections/{connection_id}/events")
    assert events.status_code == 200
    assert events.json()["data"][0]["reason_code"] == "created"


def test_check_revoke_and_archive_use_pending_jobs_and_worker(
    client, seed_operator
):
    fake = FakeAdapter()
    _, csrf, connection_id = setup_connection(client, seed_operator, fake)
    client.app.state.provider_adapter_factory = lambda settings: fake

    checked = client.post(
        f"/api/v1/connections/{connection_id}/check",
        headers=headers(csrf, "connection-check-123456"),
    )
    assert checked.status_code == 202
    check_job = checked.json()["data"]
    assert check_job["kind"] == "connection_check"
    assert check_job["status"] == "pending"

    tenant_id = client.app.state.settings.__dict__.get("_test_tenant_id")
    del tenant_id
    # Worker processes the only pending check job in this isolated test database.
    assert run_once(
        settings=client.app.state.settings, adapter=fake
    )
    assert client.get(f"/api/v1/jobs/{check_job['id']}").json()["data"]["status"] == "succeeded"

    revoked = client.post(
        f"/api/v1/connections/{connection_id}/revoke",
        headers=headers(csrf, "connection-revoke-123456"),
    )
    assert revoked.status_code == 202
    assert (
        client.get(f"/api/v1/connections/{connection_id}").json()["data"]["status"]
        == "disabled"
    )
    revoke_job = revoked.json()["data"]
    assert run_once(
        settings=client.app.state.settings, adapter=fake
    )
    assert client.get(f"/api/v1/jobs/{revoke_job['id']}").json()["data"]["status"] == "succeeded"
    assert (
        client.get(f"/api/v1/connections/{connection_id}").json()["data"]["status"]
        == "revoked"
    )

    archived = client.post(
        f"/api/v1/connections/{connection_id}/archive",
        headers=headers(csrf, "connection-archive-123456"),
    )
    assert archived.status_code == 200
    assert archived.json()["data"]["status"] == "archived"


def test_check_marks_degraded_and_recovers_active(client, seed_operator):
    fake = FakeAdapter()
    _, csrf, connection_id = setup_connection(client, seed_operator, fake)
    onboarding = client.post(
        f"/api/v1/connections/{connection_id}/onboarding",
        headers=headers(csrf, "onboarding-create-123456"),
    )
    assert onboarding.status_code == 201
    opened = client.post(
        f"/api/v1/webhooks/provider/{connection_id}",
        json={
            "event": "connection.update",
            "instance": fake.created[0],
            "date_time": "2026-10-22T05:17:58.605Z",
            "apikey": "<redacted>",
            "data": {"state": "open", "statusReason": 200},
        },
        headers={"X-WA-Webhook-Token": "webhook-secret"},
    )
    assert opened.status_code == 200
    assert (
        client.get(f"/api/v1/connections/{connection_id}").json()["data"]["status"]
        == "active"
    )

    fake.status = "close"
    check = client.post(
        f"/api/v1/connections/{connection_id}/check",
        headers=headers(csrf, "connection-check-degraded"),
    )
    assert check.status_code == 202
    assert run_once(settings=client.app.state.settings, adapter=fake)
    assert (
        client.get(f"/api/v1/connections/{connection_id}").json()["data"]["status"]
        == "degraded"
    )

    fake.status = "active"
    check = client.post(
        f"/api/v1/connections/{connection_id}/check",
        headers=headers(csrf, "connection-check-recovered"),
    )
    assert check.status_code == 202
    assert run_once(settings=client.app.state.settings, adapter=fake)
    assert (
        client.get(f"/api/v1/connections/{connection_id}").json()["data"]["status"]
        == "active"
    )


def test_failed_connection_job_waits_until_next_retry_at(
    client, seed_operator, db_engine
):
    fake = FakeAdapter()
    _, csrf, connection_id = setup_connection(client, seed_operator, fake)
    check = client.post(
        f"/api/v1/connections/{connection_id}/check",
        headers=headers(csrf, "connection-check-retry-delay"),
    )
    assert check.status_code == 202

    def fail_status(external_id: str) -> str:
        del external_id
        raise ProviderError("provider_temporarily_unavailable")

    fake.fetch_status = fail_status  # type: ignore[method-assign]
    assert run_once(settings=client.app.state.settings, adapter=fake) is True
    # next_retry_at is one minute in the future, so a busy worker must not
    # call the provider again before that backoff expires.
    assert run_once(settings=client.app.state.settings, adapter=fake) is False

    with db_engine.connect() as connection:
        job = connection.execute(
            text(
                "SELECT status,attempt,next_retry_at FROM job_runs "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": check.json()["data"]["id"]},
        ).mappings().one()
    assert job["status"] == "retrying"
    assert job["attempt"] == 1
    assert job["next_retry_at"] is not None
