"""F21.02-B pending-only Job cancellation."""

from sqlalchemy import text

from app.modules.files.service import _claim_next_file_scan_job

ORIGIN = {"Origin": "http://testserver"}


def _cancel(client, job_id: str, *, csrf: str, version: str | None = '"1"'):
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if version is not None:
        headers["If-Match"] = version
    return client.post(f"/api/v1/jobs/{job_id}/cancel", headers=headers)


def test_cancel_requires_permission_csrf_and_if_match(
    client,
    job_cancel_setup,
    switch_job_actor,
):
    assert _cancel(
        client,
        job_cancel_setup["pending_id"],
        csrf="missing",
    ).status_code == 401

    reader = switch_job_actor(job_cancel_setup["actors"]["reader"])
    assert _cancel(
        client,
        job_cancel_setup["pending_id"],
        csrf=reader["csrf"],
    ).status_code == 403

    operator = switch_job_actor(job_cancel_setup["actors"]["cancel_operator"])
    missing_csrf = client.post(
        f"/api/v1/jobs/{job_cancel_setup['pending_id']}/cancel",
        headers={**ORIGIN, "If-Match": '"1"'},
    )
    assert missing_csrf.status_code == 403

    missing_match = _cancel(
        client,
        job_cancel_setup["pending_id"],
        csrf=operator["csrf"],
        version=None,
    )
    assert missing_match.status_code == 428
    assert missing_match.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    malformed = _cancel(
        client,
        job_cancel_setup["pending_id"],
        csrf=operator["csrf"],
        version="bad",
    )
    assert malformed.status_code == 400
    assert malformed.json()["error"]["code"] == "INVALID_REQUEST"


def test_pending_job_cancel_changes_only_job_and_blocks_claim(
    client,
    job_cancel_setup,
    switch_job_actor,
):
    operator = switch_job_actor(job_cancel_setup["actors"]["cancel_operator"])
    response = _cancel(
        client,
        job_cancel_setup["pending_id"],
        csrf=operator["csrf"],
    )
    assert response.status_code == 200, response.text
    job = response.json()["data"]
    assert job["status"] == "cancelled"
    assert job["version"] == 2
    assert job["processed"] == 1
    assert job["succeeded"] == 0
    assert job["failed"] == 0
    assert response.headers["etag"] == '"2"'
    assert response.headers["cache-control"] == "private, no-store"

    with job_cancel_setup["db_engine"].connect() as connection:
        row = connection.execute(
            text(
                "SELECT status,version,processed,succeeded,failed,error_code "
                "FROM job_runs WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": job_cancel_setup["tenant"]["id"],
                "id": job_cancel_setup["pending_id"],
            },
        ).one()
    assert tuple(row) == ("cancelled", 2, 1, 0, 0, None)
    assert _claim_next_file_scan_job() is None


def test_leased_retrying_stale_and_cross_tenant_cancels_follow_state_gate(
    client,
    job_cancel_setup,
    switch_job_actor,
):
    operator = switch_job_actor(job_cancel_setup["actors"]["cancel_operator"])
    running_request = _cancel(
        client,
        job_cancel_setup["jobs"]["running"],
        csrf=operator["csrf"],
    )
    assert running_request.status_code == 202
    assert running_request.json()["data"]["cancel_requested_at"] is not None

    for job_id, expected_code in (
        (job_cancel_setup["retrying_id"], "STATE_CONFLICT"),
        (job_cancel_setup["leased_id"], "STATE_CONFLICT"),
    ):
        response = _cancel(client, job_id, csrf=operator["csrf"])
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == expected_code

    stale = _cancel(
        client,
        job_cancel_setup["pending_id"],
        csrf=operator["csrf"],
        version='"9"',
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"

    other = switch_job_actor(job_cancel_setup["actors"]["other_cancel_operator"])
    foreign = _cancel(
        client,
        job_cancel_setup["pending_id"],
        csrf=other["csrf"],
    )
    assert foreign.status_code == 404

    assert client.post(
        f"/api/v1/jobs/{job_cancel_setup['pending_id']}/retry",
        headers={**ORIGIN, "X-CSRF-Token": operator["csrf"]},
    ).status_code == 403
