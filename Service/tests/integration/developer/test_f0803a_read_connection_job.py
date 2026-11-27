"""F08.03-A read_connection API test Job boundaries."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.integrations.providers.base import ProviderError
from app.modules.connections.models import BusinessConnection
from app.modules.connections.service import process_next_connection_job
from app.modules.identity.models import JobRun


def _headers(csrf: str) -> dict[str, str]:
    return {
        "Origin": "http://testserver",
        "X-CSRF-Token": csrf,
    }


class _ReadOnlyAdapter:
    def __init__(self, state: str = "open") -> None:
        self.state = state
        self.calls: list[str] = []

    def fetch_status(self, instance: str) -> str:
        self.calls.append(instance)
        return self.state

    def revoke_session(self, instance: str) -> None:
        raise AssertionError("read_connection must not call provider writes")


class _FailingReadOnlyAdapter(_ReadOnlyAdapter):
    def __init__(self, error: ProviderError) -> None:
        super().__init__()
        self.error = error

    def fetch_status(self, instance: str) -> str:
        self.calls.append(instance)
        raise self.error


def _create_job(client, actor: dict, connection_id: str):
    return client.post(
        "/api/v1/api-tests",
        json={
            "connection_id": connection_id,
            "scenario": "read_connection",
        },
        headers=_headers(actor["csrf"]),
    )


def test_read_connection_job_requires_both_permissions(
    client,
    developer_operator,
    make_developer_connections,
):
    actor = developer_operator(codes=("api_keys.read",))
    connection = make_developer_connections(actor["tenant"]["id"], count=1)[0]

    response = _create_job(client, actor, connection["id"])

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_read_connection_job_requires_verified_mfa(
    client,
    developer_operator,
    make_developer_connections,
    db_engine,
):
    actor = developer_operator(codes=("api_keys.read", "connections.read"))
    connection = make_developer_connections(actor["tenant"]["id"], count=1)[0]
    with db_engine.begin() as database:
        database.execute(text("UPDATE auth_sessions SET mfa_verified=0"))

    response = _create_job(client, actor, connection["id"])

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "MFA_REQUIRED"


def test_read_connection_job_is_tenant_scoped(
    client,
    developer_operator,
    make_tenant,
    make_developer_connections,
):
    actor = developer_operator(codes=("api_keys.read", "connections.read"))
    other = make_tenant()
    foreign = make_developer_connections(other["id"], count=1)[0]

    response = _create_job(client, actor, foreign["id"])

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_read_connection_job_reads_provider_without_mutating_connection(
    client,
    developer_operator,
    make_developer_connections,
    db_engine,
):
    actor = developer_operator(codes=("api_keys.read", "connections.read"))
    connection = make_developer_connections(actor["tenant"]["id"], count=1)[0]
    response = _create_job(client, actor, connection["id"])
    assert response.status_code == 202, response.text
    job = response.json()["data"]
    assert job["kind"] == "api_test_read_connection"

    with Session(db_engine) as session:
        before = session.get(
            BusinessConnection,
            (actor["tenant"]["id"], connection["id"]),
        )
        assert before is not None
        unchanged = (
            before.status, before.version, before.last_checked_at, before.last_error_code
        )

    adapter = _ReadOnlyAdapter()
    assert process_next_connection_job(
        actor["tenant"]["id"],
        connection["id"],
        settings=Settings(app_env="test"),
        adapter=adapter,
    )

    with Session(db_engine) as session:
        stored = session.get(
            BusinessConnection,
            (actor["tenant"]["id"], connection["id"]),
        )
        run = session.get(JobRun, (actor["tenant"]["id"], job["id"]))
        assert stored is not None and run is not None
        assert (
            stored.status, stored.version, stored.last_checked_at, stored.last_error_code
        ) == unchanged
        assert run.status == "succeeded"
        assert run.result_resource_type == "connection"
        assert run.result_resource_id == connection["id"]
    assert len(adapter.calls) == 1
    assert adapter.calls[0].startswith("developer-")


def test_worker_rechecks_permissions_without_calling_provider_or_mutating_connection(
    client,
    developer_operator,
    make_developer_connections,
    db_engine,
):
    actor = developer_operator(codes=("api_keys.read", "connections.read"))
    connection = make_developer_connections(actor["tenant"]["id"], count=1)[0]
    response = _create_job(client, actor, connection["id"])
    assert response.status_code == 202, response.text
    job_id = response.json()["data"]["id"]
    with Session(db_engine) as session:
        stored = session.get(
            BusinessConnection,
            (actor["tenant"]["id"], connection["id"]),
        )
        assert stored is not None
        unchanged = (stored.version, stored.last_error_code)
    with db_engine.begin() as database:
        database.execute(
            text(
                "DELETE FROM role_permissions WHERE permission_code='connections.read'"
            )
        )

    adapter = _ReadOnlyAdapter()
    assert process_next_connection_job(
        actor["tenant"]["id"],
        connection["id"],
        settings=Settings(app_env="test"),
        adapter=adapter,
    )

    with Session(db_engine) as session:
        stored = session.get(
            BusinessConnection,
            (actor["tenant"]["id"], connection["id"]),
        )
        run = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == actor["tenant"]["id"],
                JobRun.id == job_id,
            )
        ).scalar_one()
        assert stored is not None
        assert (stored.version, stored.last_error_code) == unchanged
        assert run.status == "failed"
        assert run.error_code == "INITIATOR_PERMISSION_REVOKED"
    assert adapter.calls == []


def test_provider_failures_only_advance_read_connection_job(
    client,
    developer_operator,
    make_developer_connections,
    db_engine,
):
    actor = developer_operator(codes=("api_keys.read", "connections.read"))
    connection = make_developer_connections(actor["tenant"]["id"], count=1)[0]
    response = _create_job(client, actor, connection["id"])
    assert response.status_code == 202, response.text
    job_id = response.json()["data"]["id"]
    with Session(db_engine) as session:
        stored = session.get(
            BusinessConnection,
            (actor["tenant"]["id"], connection["id"]),
        )
        assert stored is not None
        unchanged = (
            stored.status, stored.version, stored.last_checked_at, stored.last_error_code
        )

    adapter = _FailingReadOnlyAdapter(
        ProviderError("provider_rejected", http_status=400)
    )
    assert process_next_connection_job(
        actor["tenant"]["id"],
        connection["id"],
        settings=Settings(app_env="test"),
        adapter=adapter,
    )

    with Session(db_engine) as session:
        stored = session.get(
            BusinessConnection,
            (actor["tenant"]["id"], connection["id"]),
        )
        run = session.get(JobRun, (actor["tenant"]["id"], job_id))
        assert stored is not None and run is not None
        assert (
            stored.status, stored.version, stored.last_checked_at, stored.last_error_code
        ) == unchanged
        assert run.status == "failed"
        assert run.error_code == "PROVIDER_REJECTED"
    assert len(adapter.calls) == 1


def test_provider_retry_exhaustion_does_not_mutate_read_connection(
    client,
    developer_operator,
    make_developer_connections,
    db_engine,
):
    actor = developer_operator(codes=("api_keys.read", "connections.read"))
    connection = make_developer_connections(actor["tenant"]["id"], count=1)[0]
    response = _create_job(client, actor, connection["id"])
    assert response.status_code == 202, response.text
    job_id = response.json()["data"]["id"]
    with Session(db_engine) as session:
        stored = session.get(
            BusinessConnection,
            (actor["tenant"]["id"], connection["id"]),
        )
        assert stored is not None
        unchanged = (
            stored.status, stored.version, stored.last_checked_at, stored.last_error_code
        )

    adapter = _FailingReadOnlyAdapter(ProviderError("provider_unavailable"))
    for expected_attempt in range(1, 6):
        assert process_next_connection_job(
            actor["tenant"]["id"],
            connection["id"],
            settings=Settings(app_env="test"),
            adapter=adapter,
        )
        with Session(db_engine) as session:
            run = session.get(JobRun, (actor["tenant"]["id"], job_id))
            assert run is not None
            assert run.attempt == expected_attempt
            if expected_attempt < 5:
                assert run.status == "retrying"
                run.next_retry_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(
                    seconds=1
                )
                session.commit()

    with Session(db_engine) as session:
        stored = session.get(
            BusinessConnection,
            (actor["tenant"]["id"], connection["id"]),
        )
        run = session.get(JobRun, (actor["tenant"]["id"], job_id))
        assert stored is not None and run is not None
        assert (
            stored.status, stored.version, stored.last_checked_at, stored.last_error_code
        ) == unchanged
        assert run.status == "failed"
        assert run.error_code == "PROVIDER_RETRY_EXHAUSTED"
    assert len(adapter.calls) == 5


def test_read_connection_api_test_requires_active_connection(
    client,
    developer_operator,
    make_developer_connections,
    db_engine,
):
    """非 active 连接发只读测试 → 409 STATE_CONFLICT。

    来源 connections/service.py:866：`status != "active" or not external_business_id`
    是 create_read_connection_api_test 里唯一的 409 出口。
    """

    actor = developer_operator(codes=("api_keys.read", "connections.read"))
    connection = make_developer_connections(actor["tenant"]["id"], count=1)[0]
    with db_engine.begin() as database:
        database.execute(
            text(
                "UPDATE business_connections SET status='pending_authorization' "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": connection["id"]},
        )

    response = _create_job(client, actor, connection["id"])
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "STATE_CONFLICT"
