"""AC21.05 provider remote delete: capability fail-closed, unknown vs reclaimed."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from typing import Any

import pytest
from helpers import FakeAdapter, configure, headers
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.integrations.providers.base import ProviderError
from app.modules.connections import service
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.identity.models import AuditLog, JobRun
from app.workers.connection_worker import run_once

REMOTE_DELETE = "connection_remote_delete"


class RemoteDeleteAdapter(FakeAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.delete_calls: list[str] = []
        self.delete_result = True
        self.delete_error: Exception | None = None
        self.delete_started: Event | None = None
        self.delete_gate: Event | None = None

    def delete_instance(self, external_id: str) -> bool:
        self.delete_calls.append(external_id)
        if self.delete_started is not None:
            self.delete_started.set()
        if self.delete_gate is not None:
            assert self.delete_gate.wait(10)
        if self.delete_error is not None:
            raise self.delete_error
        return self.delete_result


def _setup(client, seed_operator, fake, *, extra_codes: tuple[str, ...] = ()):
    tenant, csrf = seed_operator(
        codes=(
            "connections.read",
            "connections.create",
            "connections.update",
            "connections.revoke",
            *extra_codes,
        )
    )
    configure(client)
    client.app.state.provider_adapter_factory = lambda settings: fake
    provider = client.post(
        "/api/v1/provider-configs",
        json={"name": "Evolution", "provider": "evolution"},
        headers=headers(csrf, "provider-create-123456"),
    )
    assert provider.status_code == 201, provider.text
    connection = client.post(
        "/api/v1/connections",
        json={
            "name": "Main",
            "provider_config_id": provider.json()["data"]["id"],
        },
        headers=headers(csrf, "connection-create-123456"),
    )
    assert connection.status_code == 201, connection.text
    return tenant, csrf, connection.json()["data"]["id"]


def _set_capability(
    db_engine,
    tenant_id: str,
    connection_id: str,
    value: str,
) -> None:
    with Session(db_engine) as session:
        connection = session.get(BusinessConnection, (tenant_id, connection_id))
        assert connection is not None
        provider = session.get(
            ProviderConfig,
            (tenant_id, connection.provider_config_id),
        )
        assert provider is not None
        provider.capabilities = {
            **(provider.capabilities or {}),
            "remote_delete": value,
        }
        session.commit()


def _jobs(db_engine, tenant_id: str, connection_id: str, *, kind: str) -> list[dict[str, Any]]:
    with Session(db_engine) as session:
        rows = session.execute(
            select(JobRun)
            .where(
                JobRun.tenant_id == tenant_id,
                JobRun.resource_type == "connection",
                JobRun.resource_id == connection_id,
                JobRun.kind == kind,
            )
            .order_by(JobRun.created_at, JobRun.id)
        ).scalars().all()
        return [
            {
                "id": row.id,
                "kind": row.kind,
                "status": row.status,
                "error_code": row.error_code,
                "attempt": row.attempt,
                "lease_generation": row.lease_generation,
                "version": row.version,
                "expected_resource_version": row.expected_resource_version,
            }
            for row in rows
        ]


def _connection_row(db_engine, tenant_id: str, connection_id: str) -> dict[str, Any]:
    with Session(db_engine) as session:
        row = session.get(BusinessConnection, (tenant_id, connection_id))
        assert row is not None
        return {
            "status": row.status,
            "version": row.version,
            "last_error_code": row.last_error_code,
        }


def _audits(db_engine, tenant_id: str, action: str) -> list[dict[str, Any]]:
    with Session(db_engine) as session:
        rows = session.execute(
            select(AuditLog)
            .where(
                AuditLog.tenant_id == tenant_id,
                AuditLog.action == action,
            )
            .order_by(AuditLog.created_at, AuditLog.id)
        ).scalars().all()
        return [
            {"result": row.result, "redacted_diff": row.redacted_diff}
            for row in rows
        ]


def _expire_lease(db_engine, job_id: str) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET lease_until=:expired "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "id": job_id,
                "expired": datetime.now(UTC).replace(tzinfo=None)
                - timedelta(seconds=1),
            },
        )


def _bump_generation(db_engine, job_id: str) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET lease_generation=lease_generation + 1 "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": job_id},
        )


def _set_connection_status(db_engine, tenant_id: str, connection_id: str, status: str) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE business_connections SET status=:status "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant_id, "id": connection_id, "status": status},
        )


def _revoke_and_logout(client, csrf: str, connection_id: str, fake) -> str:
    revoked = client.post(
        f"/api/v1/connections/{connection_id}/revoke",
        headers=headers(csrf, "remote-delete-revoke-0001"),
    )
    assert revoked.status_code == 202, revoked.text
    assert run_once(settings=client.app.state.settings, adapter=fake) is True
    assert len(fake.revoked) == 1
    return revoked.json()["data"]["id"]


def _remote_delete_state(client, connection_id: str) -> dict[str, Any]:
    response = client.get(f"/api/v1/connections/{connection_id}")
    assert response.status_code == 200, response.text
    return response.json()["data"]["remote_delete"]


def test_revoke_logout_success_enqueues_and_reclaims_only_on_explicit_confirmation(
    client,
    seed_operator,
    db_engine,
):
    fake = RemoteDeleteAdapter()
    tenant, csrf, connection_id = _setup(client, seed_operator, fake)
    _set_capability(db_engine, tenant["id"], connection_id, "supported")

    _revoke_and_logout(client, csrf, connection_id, fake)
    assert _connection_row(db_engine, tenant["id"], connection_id)["status"] == "revoked"

    pending = _jobs(db_engine, tenant["id"], connection_id, kind=REMOTE_DELETE)
    assert len(pending) == 1
    job = pending[0]
    assert job["status"] == "pending"
    assert job["attempt"] == 0
    assert job["expected_resource_version"] == _connection_row(
        db_engine, tenant["id"], connection_id
    )["version"]
    assert fake.delete_calls == []
    before = _remote_delete_state(client, connection_id)
    assert before["state"] == "pending"
    assert before["capability"] == "supported"
    assert before["job_id"] == job["id"]
    assert before["finished_at"] is None

    version_before_delete = _connection_row(db_engine, tenant["id"], connection_id)["version"]
    assert run_once(settings=client.app.state.settings, adapter=fake) is True
    assert len(fake.delete_calls) == 1

    finished = _jobs(db_engine, tenant["id"], connection_id, kind=REMOTE_DELETE)[0]
    assert finished["status"] == "succeeded"
    assert finished["error_code"] is None

    connection = _connection_row(db_engine, tenant["id"], connection_id)
    assert connection["status"] == "revoked"
    assert connection["version"] == version_before_delete

    remote = _remote_delete_state(client, connection_id)
    assert remote["state"] == "reclaimed"
    assert remote["capability"] == "supported"
    assert remote["job_id"] == job["id"]
    assert remote["error_code"] is None
    assert remote["attempted_at"] is not None
    assert remote["finished_at"] is not None
    assert set(remote) == {
        "state",
        "capability",
        "job_id",
        "attempted_at",
        "finished_at",
        "error_code",
    }

    audits = _audits(db_engine, tenant["id"], "connection.remote_delete")
    assert len(audits) == 1
    assert audits[0] == {
        "result": "success",
        "redacted_diff": {"outcome": "reclaimed", "capability": "supported"},
    }

    listing = client.get("/api/v1/connections")
    assert listing.status_code == 200, listing.text
    item = listing.json()["data"][0]
    assert item["remote_delete"]["state"] == "reclaimed"
    assert "external_business_id" not in item
    assert "external_number_id" not in item


@pytest.mark.parametrize("capability", ["unsupported", "unverified"])
def test_capability_not_supported_after_logout_enqueues_nothing(
    client,
    seed_operator,
    db_engine,
    capability: str,
):
    fake = RemoteDeleteAdapter()
    tenant, csrf, connection_id = _setup(client, seed_operator, fake)
    _set_capability(db_engine, tenant["id"], connection_id, capability)

    _revoke_and_logout(client, csrf, connection_id, fake)

    assert _connection_row(db_engine, tenant["id"], connection_id)["status"] == "revoked"
    assert _jobs(db_engine, tenant["id"], connection_id, kind=REMOTE_DELETE) == []
    assert fake.delete_calls == []
    remote = _remote_delete_state(client, connection_id)
    assert remote["state"] == "unsupported"
    assert remote["capability"] == capability
    assert remote["job_id"] is None


def test_capability_downgraded_after_enqueue_fails_without_provider_call(
    client,
    seed_operator,
    db_engine,
):
    fake = RemoteDeleteAdapter()
    tenant, csrf, connection_id = _setup(client, seed_operator, fake)
    _set_capability(db_engine, tenant["id"], connection_id, "supported")
    _revoke_and_logout(client, csrf, connection_id, fake)
    job = _jobs(db_engine, tenant["id"], connection_id, kind=REMOTE_DELETE)[0]

    _set_capability(db_engine, tenant["id"], connection_id, "unsupported")

    assert run_once(settings=client.app.state.settings, adapter=fake) is True
    assert fake.delete_calls == []
    failed = _jobs(db_engine, tenant["id"], connection_id, kind=REMOTE_DELETE)[0]
    assert failed["status"] == "failed"
    assert failed["error_code"] == "PROVIDER_CAPABILITY_UNSUPPORTED"
    remote = _remote_delete_state(client, connection_id)
    assert remote["state"] == "unsupported"
    assert remote["job_id"] == job["id"]
    assert _audits(db_engine, tenant["id"], "connection.remote_delete") == []
    assert _connection_row(db_engine, tenant["id"], connection_id)["status"] == "revoked"


@pytest.mark.parametrize(
    ("delete_result", "delete_error", "state", "job_status", "error_code", "audit_result"),
    [
        (True, None, "reclaimed", "succeeded", None, "success"),
        (False, None, "unknown", "failed", "EXTERNAL_RESULT_UNKNOWN", "failure"),
        (
            None,
            ProviderError("provider_unavailable"),
            "unknown",
            "failed",
            "EXTERNAL_RESULT_UNKNOWN",
            "failure",
        ),
        (
            None,
            ProviderError("provider_failed", http_status=500),
            "unknown",
            "failed",
            "EXTERNAL_RESULT_UNKNOWN",
            "failure",
        ),
        (
            None,
            ProviderError("provider_timeout", http_status=408),
            "unknown",
            "failed",
            "EXTERNAL_RESULT_UNKNOWN",
            "failure",
        ),
        (
            None,
            ProviderError("provider_limited", http_status=429),
            "unknown",
            "failed",
            "EXTERNAL_RESULT_UNKNOWN",
            "failure",
        ),
        (
            None,
            ProviderError("provider_rejected", http_status=400),
            "rejected",
            "failed",
            "PROVIDER_REJECTED",
            "failure",
        ),
        (
            None,
            ProviderError("provider_not_found", http_status=404),
            "rejected",
            "failed",
            "PROVIDER_REJECTED",
            "failure",
        ),
    ],
)
def test_only_explicit_success_becomes_reclaimed(
    client,
    seed_operator,
    db_engine,
    delete_result,
    delete_error,
    state,
    job_status,
    error_code,
    audit_result,
):
    fake = RemoteDeleteAdapter()
    fake.delete_result = delete_result
    fake.delete_error = delete_error
    tenant, csrf, connection_id = _setup(client, seed_operator, fake)
    _set_capability(db_engine, tenant["id"], connection_id, "supported")
    _revoke_and_logout(client, csrf, connection_id, fake)

    assert run_once(settings=client.app.state.settings, adapter=fake) is True
    assert len(fake.delete_calls) == 1

    job = _jobs(db_engine, tenant["id"], connection_id, kind=REMOTE_DELETE)[0]
    assert job["status"] == job_status
    assert job["error_code"] == error_code

    connection = _connection_row(db_engine, tenant["id"], connection_id)
    assert connection["status"] == "revoked"
    remote = _remote_delete_state(client, connection_id)
    assert remote["state"] == state
    assert remote["error_code"] == error_code
    if state != "reclaimed":
        assert remote["state"] != "reclaimed"
        assert connection["status"] == "revoked"

    audits = _audits(db_engine, tenant["id"], "connection.remote_delete")
    assert len(audits) == 1
    assert audits[0]["result"] == audit_result
    assert audits[0]["redacted_diff"] == {
        "outcome": state,
        "capability": "supported",
    }


@pytest.mark.parametrize(
    ("revoke_error", "error_code"),
    [
        (ProviderError("provider_unavailable"), "EXTERNAL_RESULT_UNKNOWN"),
        (ProviderError("provider_rejected", http_status=400), "PROVIDER_REJECTED"),
    ],
)
def test_revoke_failure_never_enqueues_remote_delete(
    client,
    seed_operator,
    db_engine,
    revoke_error,
    error_code,
):
    fake = RemoteDeleteAdapter()
    tenant, csrf, connection_id = _setup(client, seed_operator, fake)
    _set_capability(db_engine, tenant["id"], connection_id, "supported")
    fake.revoke_session = lambda _external: (_ for _ in ()).throw(revoke_error)

    revoked = client.post(
        f"/api/v1/connections/{connection_id}/revoke",
        headers=headers(csrf, "remote-delete-revoke-fail"),
    )
    assert revoked.status_code == 202, revoked.text
    assert run_once(settings=client.app.state.settings, adapter=fake) is True

    revoke_job = _jobs(db_engine, tenant["id"], connection_id, kind="connection_revoke")[0]
    assert revoke_job["status"] == "failed"
    assert revoke_job["error_code"] == error_code
    assert _jobs(db_engine, tenant["id"], connection_id, kind=REMOTE_DELETE) == []
    assert fake.delete_calls == []
    assert _connection_row(db_engine, tenant["id"], connection_id)["status"] == "disabled"
    assert _audits(db_engine, tenant["id"], "connection.remote_delete") == []


def test_claim_requires_revoked_connection_without_provider_call(
    client,
    seed_operator,
    db_engine,
):
    fake = RemoteDeleteAdapter()
    tenant, csrf, connection_id = _setup(client, seed_operator, fake)
    _set_capability(db_engine, tenant["id"], connection_id, "supported")
    _revoke_and_logout(client, csrf, connection_id, fake)
    _set_connection_status(db_engine, tenant["id"], connection_id, "disabled")

    assert run_once(settings=client.app.state.settings, adapter=fake) is True
    assert fake.delete_calls == []
    job = _jobs(db_engine, tenant["id"], connection_id, kind=REMOTE_DELETE)[0]
    assert job["status"] == "failed"
    assert job["error_code"] == "CONNECTION_NOT_REVOKED"
    assert _audits(db_engine, tenant["id"], "connection.remote_delete") == []


def test_double_claim_calls_provider_delete_once(
    client,
    seed_operator,
    db_engine,
):
    fake = RemoteDeleteAdapter()
    fake.delete_started = Event()
    fake.delete_gate = Event()
    tenant, csrf, connection_id = _setup(client, seed_operator, fake)
    _set_capability(db_engine, tenant["id"], connection_id, "supported")
    _revoke_and_logout(client, csrf, connection_id, fake)
    settings = client.app.state.settings

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(lambda: run_once(settings=settings, adapter=fake))
        assert fake.delete_started is not None and fake.delete_started.wait(10)
        second = pool.submit(lambda: run_once(settings=settings, adapter=fake))
        assert second.result(timeout=10) is False
        fake.delete_gate.set()
        assert first.result(timeout=10) is True

    assert len(fake.delete_calls) == 1
    job = _jobs(db_engine, tenant["id"], connection_id, kind=REMOTE_DELETE)[0]
    assert job["status"] == "succeeded"
    assert len(_audits(db_engine, tenant["id"], "connection.remote_delete")) == 1


def test_stale_lease_generation_cannot_write_terminal_state(
    client,
    seed_operator,
    db_engine,
):
    fake = RemoteDeleteAdapter()
    tenant, csrf, connection_id = _setup(client, seed_operator, fake)
    _set_capability(db_engine, tenant["id"], connection_id, "supported")
    _revoke_and_logout(client, csrf, connection_id, fake)
    job = _jobs(db_engine, tenant["id"], connection_id, kind=REMOTE_DELETE)[0]

    claim = service._claim_next_connection_job(tenant["id"], connection_id)
    assert isinstance(claim, service.ConnectionJobClaim)
    assert fake.delete_calls == []
    _bump_generation(db_engine, job["id"])

    assert (
        service._finish_connection_claim(claim, outcome="succeeded") is False
    )
    assert fake.delete_calls == []
    state = _jobs(db_engine, tenant["id"], connection_id, kind=REMOTE_DELETE)[0]
    assert state["status"] == "running"
    assert _audits(db_engine, tenant["id"], "connection.remote_delete") == []


def test_worker_death_after_provider_call_is_unknown_without_retry(
    client,
    seed_operator,
    db_engine,
    monkeypatch,
):
    fake = RemoteDeleteAdapter()
    tenant, csrf, connection_id = _setup(client, seed_operator, fake)
    _set_capability(db_engine, tenant["id"], connection_id, "supported")
    _revoke_and_logout(client, csrf, connection_id, fake)
    job = _jobs(db_engine, tenant["id"], connection_id, kind=REMOTE_DELETE)[0]

    original_finish = service._finish_connection_claim

    def worker_died(*_args, **_kwargs):
        raise RuntimeError("worker died before terminal write")

    monkeypatch.setattr(service, "_finish_connection_claim", worker_died)
    with pytest.raises(RuntimeError, match="worker died"):
        run_once(settings=client.app.state.settings, adapter=fake)
    assert len(fake.delete_calls) == 1
    monkeypatch.setattr(service, "_finish_connection_claim", original_finish)

    _expire_lease(db_engine, job["id"])
    assert run_once(settings=client.app.state.settings, adapter=fake) is True
    assert len(fake.delete_calls) == 1
    state = _jobs(db_engine, tenant["id"], connection_id, kind=REMOTE_DELETE)[0]
    assert state["status"] == "failed"
    assert state["error_code"] == "EXTERNAL_RESULT_UNKNOWN"
    assert _connection_row(db_engine, tenant["id"], connection_id)["status"] == "revoked"
    assert _audits(db_engine, tenant["id"], "connection.remote_delete") == [
        {
            "result": "failure",
            "redacted_diff": {"outcome": "unknown", "capability": "supported"},
        }
    ]

    assert run_once(settings=client.app.state.settings, adapter=fake) is False
    assert len(fake.delete_calls) == 1


def test_remote_delete_audit_skipped_when_initiator_membership_gone(
    client,
    seed_operator,
    db_engine,
):
    import uuid

    fake = RemoteDeleteAdapter()
    tenant, _csrf, connection_id = _setup(client, seed_operator, fake)
    with Session(db_engine) as session:
        run = JobRun(
            id=str(uuid.uuid4()),
            tenant_id=tenant["id"],
            initiator_type="member",
            initiator_id=str(uuid.uuid4()),
            resource_type="connection",
            resource_id=connection_id,
        )
        service._record_remote_delete_audit(
            session,
            run,
            outcome="unknown",
            capability="supported",
        )
        session.commit()

    # 发起成员已删除：跳过审计，不伪造 system actor，也不抛外键错误。
    assert _audits(db_engine, tenant["id"], "connection.remote_delete") == []


def test_jobs_cancel_and_retry_reject_remote_delete(
    client,
    seed_operator,
    db_engine,
):
    import uuid

    from app.modules.identity.services import job_cancel as job_cancel_svc
    from app.modules.identity.services import job_retry as job_retry_svc
    from app.modules.identity.services.common import ServiceError

    fake = RemoteDeleteAdapter()
    tenant, csrf, connection_id = _setup(client, seed_operator, fake)
    _set_capability(db_engine, tenant["id"], connection_id, "supported")
    _revoke_and_logout(client, csrf, connection_id, fake)
    job = _jobs(db_engine, tenant["id"], connection_id, kind=REMOTE_DELETE)[0]
    actor = str(uuid.uuid4())

    with pytest.raises(ServiceError) as cancel_error:
        job_cancel_svc.cancel_job(
            tenant["id"],
            job["id"],
            actor_id=actor,
            expected_version=job["version"],
        )
    assert cancel_error.value.status_code == 409

    with pytest.raises(ServiceError) as retry_error:
        job_retry_svc.create_retry_job(
            tenant["id"],
            job["id"],
            actor,
            expected_version=job["version"],
            idempotency_key="remote-delete-retry-0001",
        )
    assert retry_error.value.status_code == 409

    state = _jobs(db_engine, tenant["id"], connection_id, kind=REMOTE_DELETE)[0]
    assert state["status"] == "pending"
    assert fake.delete_calls == []
