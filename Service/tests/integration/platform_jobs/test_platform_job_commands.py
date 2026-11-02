"""F21.02-H1C P-only command behavior and audit."""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.identity.models import PlatformAuditLog

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, version: int, *, origin: bool = True) -> dict[str, str]:
    headers = {
        "X-CSRF-Token": csrf,
        "If-Match": f'"{version}"',
    }
    if origin:
        headers.update(ORIGIN)
    return headers


def test_cancel_pending_domain_job_is_immediate_replayable_and_audited(
    client,
    db_engine,
    platform_actor,
    platform_csrf,
    platform_job_factory,
):
    job_id = platform_job_factory(status="pending", version=1)

    first = client.post(
        f"/api/v1/platform-jobs/{job_id}/cancel",
        headers=_headers(platform_csrf, 1),
    )
    assert first.status_code == 200, first.text
    data = first.json()["data"]
    assert data["status"] == "cancelled"
    assert data["version"] == 2
    assert data["cancel_requested_at"] is not None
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
