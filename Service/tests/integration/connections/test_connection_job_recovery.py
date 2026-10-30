"""F21.02-G external connection Job lease and recovery behavior."""

from concurrent.futures import ThreadPoolExecutor

from helpers import FakeAdapter, headers, setup_connection
from sqlalchemy import text

from app.modules.connections.service import (
    ConnectionJobClaim,
    _claim_next_connection_job,
    _finish_connection_claim,
)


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


def _enqueue_check(client, csrf: str, connection_id: str) -> str:
    response = client.post(
        f"/api/v1/connections/{connection_id}/check",
        headers=headers(csrf, "connection-job-recovery-check"),
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]["id"]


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
