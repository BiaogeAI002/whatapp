"""F21.02-H1C P-only command behavior and audit."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.identity.models import (
    JobRun,
    PlatformAuditLog,
    PlatformMembership,
    PlatformRolePermission,
    Tenant,
    TenantDomain,
    User,
)
from app.modules.identity.services import tenant_admin
from app.modules.platform_jobs import commands
from app.modules.platform_jobs.models import (
    PlatformIdempotencyRecord,
    PlatformJobRun,
)

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, version: int, *, origin: bool = True) -> dict[str, str]:
    headers = {
        "X-CSRF-Token": csrf,
        "If-Match": f'"{version}"',
    }
    if origin:
        headers.update(ORIGIN)
    return headers


def _retry_headers(csrf: str, version: int, key: str) -> dict[str, str]:
    return {
        **_headers(csrf, version),
        "Idempotency-Key": key,
    }


def test_cancel_pending_domain_job_is_immediate_replayable_and_audited(
    client,
    db_engine,
    platform_actor,
    platform_csrf,
    platform_job_factory,
    domain_factory,
):
    domain = domain_factory()
    job_id = platform_job_factory(
        status="pending",
        resource_id=domain["id"],
        expected_resource_version=domain["version"],
        version=1,
    )

    first = client.post(
        f"/api/v1/platform-jobs/{job_id}/cancel",
        headers=_headers(platform_csrf, 1),
    )
    assert first.status_code == 200, first.text
    data = first.json()["data"]
    assert data["status"] == "cancelled"
    assert data["version"] == 2
    assert data["cancel_requested_at"] is not None
    assert (data["processed"], data["succeeded"], data["failed"]) == (0, 0, 0)
    assert data["error_code"] == "JOB_CANCELLED"
    assert first.headers["etag"] == '"2"'
    assert first.headers["cache-control"] == "private, no-store"

    replay = client.post(
        f"/api/v1/platform-jobs/{job_id}/cancel",
        headers=_headers(platform_csrf, 2),
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["data"] == data

    with Session(db_engine) as session:
        audit = session.execute(
            select(PlatformAuditLog).where(
                PlatformAuditLog.action == "platform.job.cancel",
                PlatformAuditLog.resource_id == job_id,
            )
        ).scalar_one()
    assert audit.actor_id == platform_actor["membership_id"]
    assert audit.actor_type == "platform_member"
    assert audit.target_tenant_id == domain["tenant_id"]
    assert audit.resource_type == "platform_job"
    assert audit.redacted_metadata == {
        "kind": "domain_verification",
        "previous_status": "pending",
    }


def test_cancel_running_job_persists_one_request_for_current_version(
    client,
    platform_csrf,
    platform_job_factory,
):
    job_id = platform_job_factory(status="running", version=1)
    first = client.post(
        f"/api/v1/platform-jobs/{job_id}/cancel",
        headers=_headers(platform_csrf, 1),
    )
    assert first.status_code == 202, first.text
    data = first.json()["data"]
    assert data["status"] == "running"
    assert data["version"] == 2
    assert data["cancel_requested_at"] is not None

    replay = client.post(
        f"/api/v1/platform-jobs/{job_id}/cancel",
        headers=_headers(platform_csrf, 2),
    )
    assert replay.status_code == 202, replay.text
    assert replay.json()["data"] == data


def test_cancel_retrying_job_is_immediate(
    client,
    platform_csrf,
    platform_job_factory,
):
    job_id = platform_job_factory(status="retrying", version=3)
    response = client.post(
        f"/api/v1/platform-jobs/{job_id}/cancel",
        headers=_headers(platform_csrf, 3),
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["status"] == "cancelled"
    assert response.json()["data"]["version"] == 4
    assert response.json()["data"]["error_code"] == "JOB_CANCELLED"
    assert (
        response.json()["data"]["processed"],
        response.json()["data"]["succeeded"],
        response.json()["data"]["failed"],
    ) == (0, 0, 0)


@pytest.mark.parametrize("status", ["succeeded", "failed", "cancelled"])
def test_cancel_other_terminal_states_and_stale_version_are_conflicts(
    client,
    platform_csrf,
    platform_job_factory,
    status,
):
    job_id = platform_job_factory(status=status, version=2)
    response = client.post(
        f"/api/v1/platform-jobs/{job_id}/cancel",
        headers=_headers(platform_csrf, 2),
    )
    assert response.status_code == 409, response.text

    pending = platform_job_factory(status="pending", version=4)
    stale = client.post(
        f"/api/v1/platform-jobs/{pending}/cancel",
        headers=_headers(platform_csrf, 3),
    )
    assert stale.status_code == 409, stale.text


def test_cancel_rejects_wrong_kind_permission_csrf_and_unknown_id(
    client,
    platform_actor_factory,
    platform_csrf,
    platform_job_factory,
):
    wrong_kind = platform_job_factory(
        kind="template_validation",
        status="pending",
        version=1,
    )
    assert (
        client.post(
            f"/api/v1/platform-jobs/{wrong_kind}/cancel",
            headers=_headers(platform_csrf, 1),
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/v1/platform-jobs/{wrong_kind}/cancel",
            headers=_headers(platform_csrf, 1, origin=False),
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/platform-jobs/{wrong_kind}/cancel",
            headers={"Origin": "http://testserver", "If-Match": '"1"'},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/platform-jobs/{uuid.uuid4()}/cancel",
            headers=_headers(platform_csrf, 1),
        ).status_code
        == 404
    )

    platform_actor_factory(permissions=("platform.jobs.read",))
    read_only_csrf = client.get("/api/v1/platform-auth/csrf").json()["data"]["token"]
    denied = client.post(
        f"/api/v1/platform-jobs/{wrong_kind}/cancel",
        headers=_headers(read_only_csrf, 1),
    )
    assert denied.status_code == 403, denied.text


@pytest.mark.parametrize("command", ["cancel", "retry"])
def test_platform_commands_require_if_match(
    client,
    platform_csrf,
    platform_job_factory,
    command,
):
    job_id = platform_job_factory(status="pending", version=1)
    response = client.post(
        f"/api/v1/platform-jobs/{job_id}/{command}",
        headers={
            **ORIGIN,
            "X-CSRF-Token": platform_csrf,
            **(
                {"Idempotency-Key": "h1c-missing-if-match"}
                if command == "retry"
                else {}
            ),
        },
    )
    assert response.status_code == 428, response.text


@pytest.mark.parametrize("command", ["cancel", "retry"])
@pytest.mark.parametrize("guard", ["origin", "csrf"])
def test_platform_commands_require_platform_csrf_and_origin(
    client,
    platform_csrf,
    platform_job_factory,
    command,
    guard,
):
    job_id = platform_job_factory(status="pending", version=1)
    headers = {
        "If-Match": '"1"',
        "X-CSRF-Token": platform_csrf,
        **ORIGIN,
    }
    if command == "retry":
        headers["Idempotency-Key"] = f"h1c-missing-{guard}"
    headers.pop("Origin" if guard == "origin" else "X-CSRF-Token")

    response = client.post(
        f"/api/v1/platform-jobs/{job_id}/{command}",
        headers=headers,
    )
    assert response.status_code == 403, response.text


def test_retry_requires_idempotency_key(
    client,
    platform_csrf,
    failed_domain_job,
):
    job_id, _ = failed_domain_job
    response = client.post(
        f"/api/v1/platform-jobs/{job_id}/retry",
        headers=_headers(platform_csrf, 1),
    )
    assert response.status_code == 400, response.text
    assert "Idempotency-Key" in response.json()["error"]["message"]


def test_cancel_audit_failure_rolls_back_job(
    client,
    db_engine,
    platform_csrf,
    platform_job_factory,
    monkeypatch,
):
    job_id = platform_job_factory(status="pending", version=1)

    def fail_audit(*args, **kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(
        "app.modules.platform_jobs.commands.audit.record_platform_audit",
        fail_audit,
    )
    with pytest.raises(RuntimeError, match="audit unavailable"):
        client.post(
            f"/api/v1/platform-jobs/{job_id}/cancel",
            headers=_headers(platform_csrf, 1),
        )
    with Session(db_engine) as session:
        from app.modules.platform_jobs.models import PlatformJobRun

        row = session.get(PlatformJobRun, job_id)
        assert row is not None
        assert row.status == "pending"
        assert row.version == 1
        assert row.cancel_requested_at is None


def test_cancel_dto_never_exposes_actor_or_lease_fields(
    client,
    platform_csrf,
    platform_job_factory,
):
    job_id = platform_job_factory(status="pending", version=1)
    response = client.post(
        f"/api/v1/platform-jobs/{job_id}/cancel",
        headers=_headers(platform_csrf, 1),
    )
    data = response.json()["data"]
    assert not {
        "tenant_id",
        "initiator_type",
        "initiator_id",
        "lease_until",
        "lease_generation",
        "cancel_requested_by",
    } & set(data)


def test_retry_failed_domain_job_creates_one_immutable_child(
    client,
    db_engine,
    platform_actor,
    platform_csrf,
    failed_domain_job,
):
    job_id, domain = failed_domain_job
    source_before = None
    with Session(db_engine) as session:
        source = session.get(PlatformJobRun, job_id)
        assert source is not None
        source_before = (
            source.status,
            source.version,
            source.attempt,
            source.error_code,
            source.result_resource_id,
        )

    response = client.post(
        f"/api/v1/platform-jobs/{job_id}/retry",
        headers=_retry_headers(platform_csrf, 1, "h1c-retry-success-0001"),
    )
    assert response.status_code == 202, response.text
    child = response.json()["data"]
    assert child["retry_of_job_id"] == job_id
    assert child["status"] == "pending"
    assert child["version"] == 1
    assert child["resource"]["id"] == domain["id"]
    assert child["error_code"] is None

    with Session(db_engine) as session:
        source = session.get(PlatformJobRun, job_id)
        stored_child = session.get(PlatformJobRun, child["id"])
        record = session.execute(
            select(PlatformIdempotencyRecord).where(
                PlatformIdempotencyRecord.platform_membership_id
                == platform_actor["membership_id"],
                PlatformIdempotencyRecord.operation == "platform_job.retry",
                PlatformIdempotencyRecord.key == "h1c-retry-success-0001",
            )
        ).scalar_one()
        audit = session.execute(
            select(PlatformAuditLog).where(
                PlatformAuditLog.action == "platform.job.retry",
                PlatformAuditLog.resource_id == child["id"],
            )
        ).scalar_one()
    assert source is not None and stored_child is not None
    assert (
        source.status,
        source.version,
        source.attempt,
        source.error_code,
        source.result_resource_id,
    ) == source_before
    assert stored_child.initiator_type == "platform_member"
    assert stored_child.initiator_id == source.initiator_id
    assert stored_child.expected_resource_version == domain["version"]
    assert stored_child.attempt == 0
    assert record.resource_id == stored_child.id
    assert record.http_status == 202
    assert record.expires_at >= stored_child.created_at + timedelta(hours=23, minutes=59)
    assert audit.actor_id == platform_actor["membership_id"]
    assert audit.redacted_metadata == {
        "kind": "domain_verification",
        "source_job_id": job_id,
        "retried_job_id": child["id"],
        "source_version": 1,
    }


def test_retry_rejects_an_already_active_verify_job(
    client,
    db_engine,
    platform_actor,
    platform_csrf,
    platform_job_factory,
    domain_factory,
):
    domain = domain_factory()
    source_id = platform_job_factory(
        status="failed",
        resource_id=domain["id"],
        expected_resource_version=domain["version"],
        error_code="DNS_RETRY_EXHAUSTED",
    )
    active = tenant_admin.request_domain_verification(
        domain["tenant_id"],
        domain["id"],
        actor_id=platform_actor["membership_id"],
    )
    assert active["status"] == "pending"

    response = client.post(
        f"/api/v1/platform-jobs/{source_id}/retry",
        headers=_retry_headers(platform_csrf, 1, "h1c-retry-active-verify"),
    )
    assert response.status_code == 409, response.text
    with Session(db_engine) as session:
        active_jobs = list(
            session.execute(
                select(PlatformJobRun).where(
                    PlatformJobRun.resource_id == domain["id"],
                    PlatformJobRun.expected_resource_version == domain["version"],
                    PlatformJobRun.status.in_(("pending", "running", "retrying")),
                )
            ).scalars()
        )
    assert [row.id for row in active_jobs] == [active["id"]]


def test_concurrent_verify_and_retry_leave_one_active_job(
    db_engine,
    platform_actor,
    platform_job_factory,
    domain_factory,
):
    domain = domain_factory()
    source_id = platform_job_factory(
        status="failed",
        resource_id=domain["id"],
        expected_resource_version=domain["version"],
        error_code="DNS_RETRY_EXHAUSTED",
    )
    barrier = Barrier(2)

    def verify():
        barrier.wait()
        return tenant_admin.request_domain_verification(
            domain["tenant_id"],
            domain["id"],
            actor_id=platform_actor["membership_id"],
        )

    def retry():
        barrier.wait()
        try:
            return commands.create_retry_job(
                source_id,
                actor_id=platform_actor["membership_id"],
                expected_version=1,
                idempotency_key="h1c-retry-concurrent-verify",
            )[0]
        except Exception as exc:  # noqa: BLE001 - service conflict is part of the race oracle
            return exc

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda fn: fn(), (verify, retry)))

    with Session(db_engine) as session:
        active_jobs = list(
            session.execute(
                select(PlatformJobRun).where(
                    PlatformJobRun.resource_id == domain["id"],
                    PlatformJobRun.expected_resource_version == domain["version"],
                    PlatformJobRun.status.in_(("pending", "running", "retrying")),
                )
            ).scalars()
        )
    assert len(active_jobs) == 1
    assert any(
        isinstance(result, dict) and result["id"] == active_jobs[0].id
        for result in results
    )


def test_retry_same_key_and_hash_returns_existing_child(
    client,
    db_engine,
    platform_csrf,
    failed_domain_job,
):
    job_id, _ = failed_domain_job
    key = "h1c-retry-replay-0001"
    first = client.post(
        f"/api/v1/platform-jobs/{job_id}/retry",
        headers=_retry_headers(platform_csrf, 1, key),
    )
    assert first.status_code == 202, first.text
    replay = client.post(
        f"/api/v1/platform-jobs/{job_id}/retry",
        headers=_retry_headers(platform_csrf, 1, key),
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["data"]["id"] == first.json()["data"]["id"]
    with Session(db_engine) as session:
        children = list(
            session.execute(
                select(PlatformJobRun).where(
                    PlatformJobRun.retry_of_job_id == job_id
                )
            ).scalars()
        )
    assert len(children) == 1


def test_retry_replay_still_revalidates_original_initiator(
    client,
    db_engine,
    platform_actor,
    platform_csrf,
    failed_domain_job,
):
    job_id, _ = failed_domain_job
    key = "h1c-retry-replay-revoked"
    first = client.post(
        f"/api/v1/platform-jobs/{job_id}/retry",
        headers=_retry_headers(platform_csrf, 1, key),
    )
    assert first.status_code == 202, first.text
    with Session(db_engine) as session:
        grant = session.execute(
            select(PlatformRolePermission).where(
                PlatformRolePermission.role_id == platform_actor["role_id"],
                PlatformRolePermission.permission_code == "platform.tenant.update",
            )
        ).scalar_one()
        session.delete(grant)
        session.commit()

    replay = client.post(
        f"/api/v1/platform-jobs/{job_id}/retry",
        headers=_retry_headers(platform_csrf, 1, key),
    )
    assert replay.status_code == 409, replay.text


def test_retry_audit_failure_rolls_back_child_and_idempotency(
    client,
    db_engine,
    platform_csrf,
    failed_domain_job,
    monkeypatch,
):
    job_id, _ = failed_domain_job
    key = "h1c-retry-audit-rollback"

    def fail_audit(*args, **kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(
        "app.modules.platform_jobs.commands.audit.record_platform_audit",
        fail_audit,
    )
    with pytest.raises(RuntimeError, match="audit unavailable"):
        client.post(
            f"/api/v1/platform-jobs/{job_id}/retry",
            headers=_retry_headers(platform_csrf, 1, key),
        )

    with Session(db_engine) as session:
        source = session.get(PlatformJobRun, job_id)
        child = session.execute(
            select(PlatformJobRun).where(PlatformJobRun.retry_of_job_id == job_id)
        ).scalar_one_or_none()
        record = session.execute(
            select(PlatformIdempotencyRecord).where(
                PlatformIdempotencyRecord.operation == "platform_job.retry",
                PlatformIdempotencyRecord.key == key,
            )
        ).scalar_one_or_none()
    assert source is not None
    assert source.status == "failed"
    assert source.version == 1
    assert child is None
    assert record is None


def test_retry_concurrent_same_key_creates_one_child(
    db_engine,
    platform_actor,
    failed_domain_job,
):
    job_id, _ = failed_domain_job

    def attempt():
        return commands.create_retry_job(
            job_id,
            actor_id=platform_actor["membership_id"],
            expected_version=1,
            idempotency_key="h1c-retry-concurrent-0001",
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: attempt(), range(2)))

    child_ids = {result[0]["id"] for result in results}
    assert len(child_ids) == 1
    assert sorted(created for _, created in results) == [False, True]
    with Session(db_engine) as session:
        children = list(
            session.execute(
                select(PlatformJobRun).where(
                    PlatformJobRun.retry_of_job_id == job_id
                )
            ).scalars()
        )
    assert len(children) == 1


def test_retry_same_key_different_hash_and_new_key_after_child_are_conflicts(
    client,
    platform_csrf,
    failed_domain_job,
):
    job_id, _ = failed_domain_job
    assert (
        client.post(
            f"/api/v1/platform-jobs/{job_id}/retry",
            headers=_retry_headers(platform_csrf, 1, "h1c-retry-conflict-0001"),
        ).status_code
        == 202
    )
    assert (
        client.post(
            f"/api/v1/platform-jobs/{job_id}/retry",
            headers=_retry_headers(platform_csrf, 2, "h1c-retry-conflict-0001"),
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/v1/platform-jobs/{job_id}/retry",
            headers=_retry_headers(platform_csrf, 1, "h1c-retry-conflict-0002"),
        ).status_code
        == 409
    )


@pytest.mark.parametrize(
    "error_code",
    ["DNS_TIMEOUT", "DOMAIN_VERSION_CHANGED", "EXTERNAL_RESULT_UNKNOWN", None],
)
def test_retry_rejects_every_error_except_dns_retry_exhausted(
    client,
    platform_csrf,
    platform_job_factory,
    error_code,
):
    job_id = platform_job_factory(
        status="failed",
        error_code=error_code,
    )
    response = client.post(
        f"/api/v1/platform-jobs/{job_id}/retry",
        headers=_retry_headers(platform_csrf, 1, f"h1c-retry-error-{error_code}"),
    )
    assert response.status_code == 409, response.text


def test_retry_rejects_stale_source_and_current_permission_loss(
    client,
    db_engine,
    platform_csrf,
    platform_actor,
    failed_domain_job,
):
    job_id, _ = failed_domain_job
    stale = client.post(
        f"/api/v1/platform-jobs/{job_id}/retry",
        headers=_retry_headers(platform_csrf, 99, "h1c-retry-stale-0001"),
    )
    assert stale.status_code == 409

    with Session(db_engine) as session:
        grants = list(
            session.execute(
                select(PlatformRolePermission).where(
                    PlatformRolePermission.role_id == platform_actor["role_id"],
                    PlatformRolePermission.permission_code == "platform.jobs.retry",
                )
            ).scalars()
        )
        for grant in grants:
            session.delete(grant)
        session.commit()
    denied = client.post(
        f"/api/v1/platform-jobs/{job_id}/retry",
        headers=_retry_headers(platform_csrf, 1, "h1c-retry-permission-0001"),
    )
    assert denied.status_code == 403


def test_retry_revalidates_original_initiator_domain_and_tenant(
    client,
    db_engine,
    platform_actor,
    platform_actor_factory,
    failed_domain_job,
):
    job_id, domain = failed_domain_job
    with Session(db_engine) as session:
        membership = session.get(
            PlatformMembership,
            platform_actor["membership_id"],
        )
        assert membership is not None
        membership.status = "disabled"
        session.commit()
    platform_actor_factory()
    caller_csrf = client.get("/api/v1/platform-auth/csrf").json()["data"]["token"]
    disabled = client.post(
        f"/api/v1/platform-jobs/{job_id}/retry",
        headers=_retry_headers(caller_csrf, 1, "h1c-retry-disabled-0001"),
    )
    assert disabled.status_code == 409
    with Session(db_engine) as session:
        membership = session.get(
            PlatformMembership,
            platform_actor["membership_id"],
        )
        assert membership is not None
        membership.status = "active"
        session.commit()

    with Session(db_engine) as session:
        source_grant = session.execute(
            select(PlatformRolePermission).where(
                PlatformRolePermission.role_id == platform_actor["role_id"],
                PlatformRolePermission.permission_code == "platform.tenant.update",
            )
        ).scalar_one()
        session.delete(source_grant)
        session.commit()
    revoked = client.post(
        f"/api/v1/platform-jobs/{job_id}/retry",
        headers=_retry_headers(caller_csrf, 1, "h1c-retry-revoked-0001"),
    )
    assert revoked.status_code == 409

    with Session(db_engine) as session:
        domain_row = session.get(TenantDomain, (domain["tenant_id"], domain["id"]))
        assert domain_row is not None
        domain_row.version += 1
        session.commit()
    changed = client.post(
        f"/api/v1/platform-jobs/{job_id}/retry",
        headers=_retry_headers(caller_csrf, 1, "h1c-retry-domain-0001"),
    )
    assert changed.status_code == 409


def test_retry_rejects_disabled_source_user(
    client,
    db_engine,
    platform_actor,
    platform_actor_factory,
    failed_domain_job,
):
    job_id, _ = failed_domain_job
    caller = platform_actor_factory()
    caller_csrf = client.get("/api/v1/platform-auth/csrf").json()["data"]["token"]
    with Session(db_engine) as session:
        membership = session.get(
            PlatformMembership,
            platform_actor["membership_id"],
        )
        assert membership is not None
        user = session.get(User, membership.user_id)
        assert user is not None
        user.disabled = True
        session.commit()

    response = client.post(
        f"/api/v1/platform-jobs/{job_id}/retry",
        headers=_retry_headers(
            caller_csrf,
            1,
            "h1c-retry-disabled-user-0001",
        ),
    )
    assert response.status_code == 409, response.text
    with Session(db_engine) as session:
        assert session.execute(
            select(PlatformJobRun).where(PlatformJobRun.retry_of_job_id == job_id)
        ).scalar_one_or_none() is None
        assert session.execute(
            select(PlatformIdempotencyRecord).where(
                PlatformIdempotencyRecord.platform_membership_id
                == caller["membership_id"]
            )
        ).scalars().all() == []


def test_retry_unknown_and_cross_namespace_do_not_touch_tenant_job(
    client,
    db_engine,
    platform_csrf,
    shared_job_ids,
):
    with Session(db_engine) as session:
        platform = session.get(PlatformJobRun, shared_job_ids["id"])
        assert platform is not None
        platform.status = "failed"
        platform.error_code = "DNS_RETRY_EXHAUSTED"
        session.commit()

    response = client.post(
        f"/api/v1/platform-jobs/{shared_job_ids['id']}/retry",
        headers=_retry_headers(platform_csrf, 1, "h1c-retry-shared-0001"),
    )
    assert response.status_code == 409

    with Session(db_engine) as session:
        tenant_job = session.get(
            JobRun,
            (shared_job_ids["tenant"]["id"], shared_job_ids["id"]),
        )
    assert tenant_job is not None
    assert tenant_job.status == "pending"
    assert tenant_job.version == 1


@pytest.mark.parametrize("identity", ["anonymous", "tenant_m", "support_s", "api_key"])
def test_platform_commands_reject_non_p_identities(
    client,
    identity_client,
    platform_job_factory,
    identity,
):
    job_id = platform_job_factory(status="pending")
    headers = identity_client(identity)
    cancel = client.post(
        f"/api/v1/platform-jobs/{job_id}/cancel",
        headers={
            **headers,
            **ORIGIN,
            "X-CSRF-Token": "not-a-platform-csrf",
            "If-Match": '"1"',
        },
    )
    retry = client.post(
        f"/api/v1/platform-jobs/{job_id}/retry",
        headers={
            **headers,
            **ORIGIN,
            "X-CSRF-Token": "not-a-platform-csrf",
            "If-Match": '"1"',
            "Idempotency-Key": f"h1c-{identity}-retry",
        },
    )
    assert cancel.status_code == 401
    assert retry.status_code == 401


def test_current_p_command_permissions_are_rechecked_before_mutation(
    client,
    db_engine,
    platform_actor,
    platform_csrf,
    failed_domain_job,
):
    job_id, _ = failed_domain_job
    with Session(db_engine) as session:
        for grant in session.execute(
            select(PlatformRolePermission).where(
                PlatformRolePermission.role_id == platform_actor["role_id"],
                PlatformRolePermission.permission_code.in_(
                    ("platform.jobs.cancel", "platform.jobs.retry")
                ),
            )
        ).scalars():
            session.delete(grant)
        session.commit()

    cancel = client.post(
        f"/api/v1/platform-jobs/{job_id}/cancel",
        headers=_headers(platform_csrf, 1),
    )
    retry = client.post(
        f"/api/v1/platform-jobs/{job_id}/retry",
        headers=_retry_headers(platform_csrf, 1, "h1c-permission-revoked"),
    )
    assert cancel.status_code == 403
    assert retry.status_code == 403
    with Session(db_engine) as session:
        source = session.get(PlatformJobRun, job_id)
        assert source is not None
        assert source.status == "failed"
        assert source.version == 1
        assert session.execute(
            select(PlatformJobRun).where(PlatformJobRun.retry_of_job_id == job_id)
        ).scalar_one_or_none() is None


def test_cross_tenant_domain_isolation_for_retry_and_cancel(
    client,
    db_engine,
    platform_csrf,
    domain_factory,
    platform_job_factory,
):
    domain_a = domain_factory()
    domain_b = domain_factory()
    retry_source = platform_job_factory(
        status="failed",
        resource_id=domain_a["id"],
        error_code="DNS_RETRY_EXHAUSTED",
    )
    cancel_source = platform_job_factory(
        status="pending",
        resource_id=domain_b["id"],
        expected_resource_version=domain_b["version"],
    )

    retry = client.post(
        f"/api/v1/platform-jobs/{retry_source}/retry",
        headers=_retry_headers(platform_csrf, 1, "h1c-cross-tenant-retry"),
    )
    cancel = client.post(
        f"/api/v1/platform-jobs/{cancel_source}/cancel",
        headers=_headers(platform_csrf, 1),
    )
    assert retry.status_code in {200, 202}, retry.text
    assert cancel.status_code == 200, cancel.text
    with Session(db_engine) as session:
        domain_b_row = session.get(
            TenantDomain,
            (domain_b["tenant_id"], domain_b["id"]),
        )
    assert domain_b_row is not None
    assert domain_b_row.version == 1
    assert domain_b_row.verified_at is None


def test_retry_rejects_inactive_source_tenant(
    client,
    db_engine,
    platform_csrf,
    domain_factory,
    platform_job_factory,
):
    domain = domain_factory()
    source_id = platform_job_factory(
        status="failed",
        resource_id=domain["id"],
        error_code="DNS_RETRY_EXHAUSTED",
    )
    with Session(db_engine) as session:
        tenant = session.get(Tenant, domain["tenant_id"])
        assert tenant is not None
        tenant.status = "suspended"
        session.commit()
    response = client.post(
        f"/api/v1/platform-jobs/{source_id}/retry",
        headers=_retry_headers(platform_csrf, 1, "h1c-inactive-tenant"),
    )
    assert response.status_code == 409
    with Session(db_engine) as session:
        assert session.execute(
            select(PlatformJobRun).where(
                PlatformJobRun.retry_of_job_id == source_id
            )
        ).scalar_one_or_none() is None


def test_cancel_same_uuid_does_not_mutate_tenant_job(
    client,
    db_engine,
    platform_csrf,
    shared_job_ids,
):
    response = client.post(
        f"/api/v1/platform-jobs/{shared_job_ids['id']}/cancel",
        headers=_headers(platform_csrf, 1),
    )
    assert response.status_code == 200, response.text
    with Session(db_engine) as session:
        tenant_job = session.get(
            JobRun,
            (shared_job_ids["tenant"]["id"], shared_job_ids["id"]),
        )
    assert tenant_job is not None
    assert tenant_job.status == "pending"
    assert tenant_job.version == 1


@pytest.mark.parametrize("command", ["cancel", "retry"])
def test_missing_if_match_precedes_state_guard(
    client,
    platform_csrf,
    platform_job_factory,
    domain_factory,
    command,
):
    """缺 If-Match 的 428 先于版本/状态守卫：同一 succeeded 作业，带头时给的是状态 409。"""
    domain = domain_factory()
    job_id = platform_job_factory(
        status="succeeded",
        resource_id=domain["id"],
        expected_resource_version=domain["version"],
        version=1,
    )

    missing = client.post(
        f"/api/v1/platform-jobs/{job_id}/{command}",
        headers={
            **ORIGIN,
            "X-CSRF-Token": platform_csrf,
            **(
                {"Idempotency-Key": "pjob-precedence-428"}
                if command == "retry"
                else {}
            ),
        },
    )
    assert missing.status_code == 428, missing.text

    headers = (
        _retry_headers(platform_csrf, 1, "pjob-precedence-409")
        if command == "retry"
        else _headers(platform_csrf, 1)
    )
    guarded = client.post(
        f"/api/v1/platform-jobs/{job_id}/{command}",
        headers=headers,
    )
    assert guarded.status_code == 409, guarded.text
    assert "版本已变化" not in guarded.text
    expected = (
        "该平台作业当前不可取消"
        if command == "cancel"
        else "只有已终止的失败平台作业可以重试"
    )
    assert expected in guarded.text
