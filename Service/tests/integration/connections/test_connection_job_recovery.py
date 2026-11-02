"""F21.02-G external connection Job lease and recovery behavior."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from helpers import FakeAdapter, headers, setup_connection
from sqlalchemy import text

from app.integrations.providers.base import ProviderError
from app.modules.connections.service import (
    ConnectionJobClaim,
    _claim_next_connection_job,
    _finish_connection_claim,
)
from app.workers.connection_worker import run_once


def _job_state(db_engine, job_id: str) -> dict:
    with db_engine.connect() as connection:
        return dict(
            connection.execute(
                text(
                    "SELECT status,attempt,lease_until,lease_generation,version,"
                    "next_retry_at,error_code "
                    "FROM job_runs "
                    "WHERE id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"id": job_id},
            ).mappings().one()
        )


def _connection_state(db_engine, tenant_id: str, connection_id: str) -> dict:
    with db_engine.connect() as connection:
        return dict(
            connection.execute(
                text(
                    "SELECT status,version,last_error_code,last_checked_at "
                    "FROM business_connections "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"tenant": tenant_id, "id": connection_id},
            ).mappings().one()
        )


def _enqueue_check(
    client,
    csrf: str,
    connection_id: str,
    *,
    key: str = "connection-job-recovery-check",
) -> str:
    response = client.post(
        f"/api/v1/connections/{connection_id}/check",
        headers=headers(csrf, key),
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]["id"]


def _count_status_calls(fake: FakeAdapter) -> list[str]:
    calls: list[str] = []
    original = fake.fetch_status

    def counted(external_id: str) -> str:
        calls.append(external_id)
        return original(external_id)

    fake.fetch_status = counted  # type: ignore[method-assign]
    return calls


def _disable_membership(db_engine, tenant_id: str) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE memberships SET status='disabled' "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": tenant_id},
        )


def _remove_permission(
    db_engine,
    tenant_id: str,
    *,
    permission_code: str,
) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "DELETE FROM role_permissions "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND permission_code=:code"
            ),
            {"tenant": tenant_id, "code": permission_code},
        )


def _set_connection_state(
    db_engine,
    tenant_id: str,
    connection_id: str,
    *,
    status: str,
    increment_version: bool = False,
) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE business_connections SET status=:status,"
                "version=version + :increment "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": tenant_id,
                "id": connection_id,
                "status": status,
                "increment": 1 if increment_version else 0,
            },
        )


def _make_retry_due(db_engine, job_id: str) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET next_retry_at=:due "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "id": job_id,
                "due": datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1),
            },
        )


def _make_running_lease_expired(
    db_engine,
    job_id: str,
    *,
    attempt: int = 1,
) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET status='running',attempt=:attempt,"
                "lease_until=:expired,lease_generation=1,next_retry_at=NULL "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "id": job_id,
                "attempt": attempt,
                "expired": datetime.now(UTC).replace(tzinfo=None)
                - timedelta(seconds=1),
            },
        )


def test_claim_sets_lease_and_old_generation_cannot_finish(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    job_id = _enqueue_check(client, csrf, connection_id)

    claim = _claim_next_connection_job(tenant["id"], connection_id)

    assert isinstance(claim, ConnectionJobClaim)
    claimed = _job_state(db_engine, job_id)
    assert claimed["status"] == "running"
    assert claimed["attempt"] == 1
    assert claimed["lease_until"] is not None
    assert claimed["lease_generation"] == 1

    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET lease_generation=lease_generation+1 "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": job_id},
        )

    finished = _finish_connection_claim(
        claim,
        outcome="succeeded",
        provider_state="active",
    )

    assert finished is False
    assert _job_state(db_engine, job_id)["status"] == "running"
    assert (
        _connection_state(db_engine, tenant["id"], connection_id)["status"]
        == "pending_authorization"
    )


def test_two_sessions_race_for_one_connection_job(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    job_id = _enqueue_check(client, csrf, connection_id)

    def claim():
        return _claim_next_connection_job(tenant["id"], connection_id)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: claim(), range(2)))

    claims = [item for item in results if isinstance(item, ConnectionJobClaim)]
    assert len(claims) == 1
    assert sum(item is False for item in results) == 1
    state = _job_state(db_engine, job_id)
    assert state["status"] == "running"
    assert state["attempt"] == 1
    assert state["lease_generation"] == 1


def test_connection_allows_only_one_active_job_lease(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    first_id = _enqueue_check(
        client,
        csrf,
        connection_id,
        key="connection-job-recovery-first-active",
    )
    second_id = _enqueue_check(
        client,
        csrf,
        connection_id,
        key="connection-job-recovery-second-active",
    )

    first = _claim_next_connection_job(tenant["id"], connection_id)
    second = _claim_next_connection_job(tenant["id"], connection_id)

    assert isinstance(first, ConnectionJobClaim)
    assert second is False
    assert _job_state(db_engine, first_id)["status"] == "running"
    assert _job_state(db_engine, second_id)["status"] == "pending"


def test_disabled_initiator_is_rejected_before_provider_io(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    calls = _count_status_calls(fake)
    job_id = _enqueue_check(client, csrf, connection_id)
    _disable_membership(db_engine, tenant["id"])

    assert run_once(settings=client.app.state.settings, adapter=fake) is True

    assert calls == []
    assert _job_state(db_engine, job_id)["error_code"] == (
        "INITIATOR_PERMISSION_REVOKED"
    )


def test_check_and_revoke_require_current_permission(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    calls = _count_status_calls(fake)
    check_id = _enqueue_check(client, csrf, connection_id)
    _remove_permission(
        db_engine,
        tenant["id"],
        permission_code="connections.update",
    )

    assert run_once(settings=client.app.state.settings, adapter=fake) is True
    assert calls == []
    assert _job_state(db_engine, check_id)["error_code"] == (
        "INITIATOR_PERMISSION_REVOKED"
    )

    revoked = client.post(
        f"/api/v1/connections/{connection_id}/revoke",
        headers=headers(csrf, "connection-job-recovery-revoke-permission"),
    )
    assert revoked.status_code == 202, revoked.text
    revoke_id = revoked.json()["data"]["id"]
    _remove_permission(
        db_engine,
        tenant["id"],
        permission_code="connections.revoke",
    )

    assert run_once(settings=client.app.state.settings, adapter=fake) is True
    assert fake.revoked == []
    assert _job_state(db_engine, revoke_id)["error_code"] == (
        "INITIATOR_PERMISSION_REVOKED"
    )
    assert (
        _connection_state(db_engine, tenant["id"], connection_id)["status"]
        == "disabled"
    )


def test_stale_check_version_does_not_call_provider(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    calls = _count_status_calls(fake)
    job_id = _enqueue_check(client, csrf, connection_id)
    _set_connection_state(
        db_engine,
        tenant["id"],
        connection_id,
        status="verifying",
        increment_version=True,
    )

    assert run_once(settings=client.app.state.settings, adapter=fake) is True

    assert calls == []
    assert _job_state(db_engine, job_id)["error_code"] == (
        "CONNECTION_VERSION_CHANGED"
    )


def test_check_finish_is_fenced_by_version_changed_during_provider_call(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    job_id = _enqueue_check(client, csrf, connection_id)
    claim = _claim_next_connection_job(tenant["id"], connection_id)
    assert isinstance(claim, ConnectionJobClaim)

    revoked = client.post(
        f"/api/v1/connections/{connection_id}/revoke",
        headers=headers(csrf, "connection-job-recovery-check-version-fence"),
    )
    assert revoked.status_code == 202, revoked.text

    finished = _finish_connection_claim(
        claim,
        outcome="succeeded",
        provider_state="open",
    )

    assert finished is True
    state = _job_state(db_engine, job_id)
    assert state["status"] == "failed"
    assert state["error_code"] == "CONNECTION_VERSION_CHANGED"
    assert (
        _connection_state(db_engine, tenant["id"], connection_id)["status"]
        == "disabled"
    )


def test_check_rejects_terminal_connection_without_provider_call(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    calls = _count_status_calls(fake)
    job_id = _enqueue_check(client, csrf, connection_id)
    _set_connection_state(
        db_engine,
        tenant["id"],
        connection_id,
        status="revoked",
    )

    assert run_once(settings=client.app.state.settings, adapter=fake) is True

    assert calls == []
    assert _job_state(db_engine, job_id)["error_code"] == (
        "CONNECTION_STATE_INVALID"
    )


def test_revoke_terminal_state_rules_avoid_duplicate_provider_call(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    first = client.post(
        f"/api/v1/connections/{connection_id}/revoke",
        headers=headers(csrf, "connection-job-recovery-revoked-first"),
    )
    assert first.status_code == 202, first.text
    first_id = first.json()["data"]["id"]
    _set_connection_state(
        db_engine,
        tenant["id"],
        connection_id,
        status="revoked",
    )

    assert run_once(settings=client.app.state.settings, adapter=fake) is True
    assert fake.revoked == []
    assert _job_state(db_engine, first_id)["status"] == "succeeded"

    second = client.post(
        f"/api/v1/connections/{connection_id}/revoke",
        headers=headers(csrf, "connection-job-recovery-disabled-second"),
    )
    assert second.status_code == 409


def test_archived_revoke_fails_without_provider_call(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    revoked = client.post(
        f"/api/v1/connections/{connection_id}/revoke",
        headers=headers(csrf, "connection-job-recovery-archived"),
    )
    assert revoked.status_code == 202, revoked.text
    job_id = revoked.json()["data"]["id"]
    _set_connection_state(
        db_engine,
        tenant["id"],
        connection_id,
        status="archived",
    )

    assert run_once(settings=client.app.state.settings, adapter=fake) is True

    assert fake.revoked == []
    assert _job_state(db_engine, job_id)["error_code"] == (
        "CONNECTION_STATE_INVALID"
    )


def test_successful_check_increments_connection_version(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    before = _connection_state(db_engine, tenant["id"], connection_id)
    job_id = _enqueue_check(client, csrf, connection_id)

    assert run_once(settings=client.app.state.settings, adapter=fake) is True

    after = _connection_state(db_engine, tenant["id"], connection_id)
    assert _job_state(db_engine, job_id)["status"] == "succeeded"
    assert after["status"] == "active"
    assert after["version"] > before["version"]


def test_open_provider_state_marks_connection_active(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    fake.status = "open"
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    job_id = _enqueue_check(client, csrf, connection_id)

    assert run_once(settings=client.app.state.settings, adapter=fake) is True

    assert _job_state(db_engine, job_id)["status"] == "succeeded"
    assert (
        _connection_state(db_engine, tenant["id"], connection_id)["status"]
        == "active"
    )


def test_check_retry_exhaustion_is_terminal(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    _, csrf, connection_id = setup_connection(client, seed_operator, fake)
    job_id = _enqueue_check(client, csrf, connection_id)
    calls: list[str] = []

    def unavailable(external_id: str) -> str:
        calls.append(external_id)
        raise ProviderError("provider_unavailable")

    fake.fetch_status = unavailable  # type: ignore[method-assign]
    for _ in range(5):
        assert run_once(settings=client.app.state.settings, adapter=fake) is True
        _make_retry_due(db_engine, job_id)

    state = _job_state(db_engine, job_id)
    assert len(calls) == 5
    assert state["status"] == "failed"
    assert state["attempt"] == 5
    assert state["error_code"] == "PROVIDER_RETRY_EXHAUSTED"
    assert run_once(settings=client.app.state.settings, adapter=fake) is False


def test_check_definite_rejection_is_terminal(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    _, csrf, connection_id = setup_connection(client, seed_operator, fake)
    job_id = _enqueue_check(client, csrf, connection_id)

    def rejected(_external_id: str) -> str:
        raise ProviderError("provider_request_failed_400", http_status=400)

    fake.fetch_status = rejected  # type: ignore[method-assign]
    assert run_once(settings=client.app.state.settings, adapter=fake) is True

    state = _job_state(db_engine, job_id)
    assert state["status"] == "failed"
    assert state["error_code"] == "PROVIDER_REJECTED"


def test_ambiguous_revoke_is_terminal_unknown_without_retry(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    response = client.post(
        f"/api/v1/connections/{connection_id}/revoke",
        headers=headers(csrf, "connection-job-recovery-unknown"),
    )
    assert response.status_code == 202, response.text
    job_id = response.json()["data"]["id"]
    calls: list[str] = []

    def unavailable(external_id: str) -> None:
        calls.append(external_id)
        raise ProviderError("provider_unavailable")

    fake.revoke_session = unavailable  # type: ignore[method-assign]
    assert run_once(settings=client.app.state.settings, adapter=fake) is True
    assert run_once(settings=client.app.state.settings, adapter=fake) is False

    state = _job_state(db_engine, job_id)
    assert len(calls) == 1
    assert state["status"] == "failed"
    assert state["error_code"] == "EXTERNAL_RESULT_UNKNOWN"
    assert (
        _connection_state(db_engine, tenant["id"], connection_id)["status"]
        == "disabled"
    )


def test_definite_revoke_rejection_is_terminal_without_retry(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    response = client.post(
        f"/api/v1/connections/{connection_id}/revoke",
        headers=headers(csrf, "connection-job-recovery-rejected"),
    )
    assert response.status_code == 202, response.text
    job_id = response.json()["data"]["id"]

    def rejected(_external_id: str) -> None:
        raise ProviderError("provider_request_failed_400", http_status=400)

    fake.revoke_session = rejected  # type: ignore[method-assign]
    assert run_once(settings=client.app.state.settings, adapter=fake) is True
    assert run_once(settings=client.app.state.settings, adapter=fake) is False

    state = _job_state(db_engine, job_id)
    assert state["status"] == "failed"
    assert state["error_code"] == "PROVIDER_REJECTED"
    assert (
        _connection_state(db_engine, tenant["id"], connection_id)["status"]
        == "disabled"
    )


def test_expired_running_check_is_reclaimed_with_new_generation(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    job_id = _enqueue_check(client, csrf, connection_id)
    _make_running_lease_expired(db_engine, job_id)

    claim = _claim_next_connection_job(tenant["id"], connection_id)

    assert isinstance(claim, ConnectionJobClaim)
    assert claim.generation == 2
    assert claim.attempt == 2


def test_expired_running_revoke_is_unknown_without_second_provider_call(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    response = client.post(
        f"/api/v1/connections/{connection_id}/revoke",
        headers=headers(csrf, "connection-job-recovery-expired-revoke"),
    )
    assert response.status_code == 202, response.text
    job_id = response.json()["data"]["id"]
    _make_running_lease_expired(db_engine, job_id)

    claim = _claim_next_connection_job(tenant["id"], connection_id)

    assert claim is True
    assert fake.revoked == []
    state = _job_state(db_engine, job_id)
    assert state["status"] == "failed"
    assert state["error_code"] == "EXTERNAL_RESULT_UNKNOWN"
    assert state["lease_generation"] == 2


def test_worker_reclaims_expired_running_check(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    _, csrf, connection_id = setup_connection(client, seed_operator, fake)
    calls = _count_status_calls(fake)
    job_id = _enqueue_check(client, csrf, connection_id)
    _make_running_lease_expired(db_engine, job_id)

    assert run_once(settings=client.app.state.settings, adapter=fake) is True

    state = _job_state(db_engine, job_id)
    assert len(calls) == 1
    assert state["status"] == "succeeded"
    assert state["attempt"] == 2
    assert state["lease_generation"] == 2


def test_worker_finalizes_expired_running_revoke_without_provider_call(
    client,
    seed_operator,
    db_engine,
):
    fake = FakeAdapter()
    _, csrf, connection_id = setup_connection(client, seed_operator, fake)
    response = client.post(
        f"/api/v1/connections/{connection_id}/revoke",
        headers=headers(csrf, "connection-job-recovery-worker-expired-revoke"),
    )
    assert response.status_code == 202, response.text
    job_id = response.json()["data"]["id"]
    _make_running_lease_expired(db_engine, job_id)

    assert run_once(settings=client.app.state.settings, adapter=fake) is True

    assert fake.revoked == []
    state = _job_state(db_engine, job_id)
    assert state["status"] == "failed"
    assert state["error_code"] == "EXTERNAL_RESULT_UNKNOWN"
    assert state["lease_generation"] == 2


def test_connection_worker_refuses_suspended_tenant(client, seed_operator, db_engine):
    fake = FakeAdapter()
    tenant, csrf, connection_id = setup_connection(client, seed_operator, fake)
    job_id = _enqueue_check(client, csrf, connection_id)
    calls = _count_status_calls(fake)
    with db_engine.begin() as connection:
        connection.execute(
            text("UPDATE tenants SET status='suspended' WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"id": tenant["id"]},
        )
    assert run_once(adapter=fake) is True
    assert calls == []
    assert _job_state(db_engine, job_id)["status"] == "failed"
    assert _connection_state(db_engine, tenant["id"], connection_id)["last_checked_at"] is None
