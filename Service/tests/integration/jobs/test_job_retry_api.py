"""F21.02-C tenant safe internal Job retry command."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, *, key: str, version: int = 1) -> dict[str, str]:
    return {
        **ORIGIN,
        "X-CSRF-Token": csrf,
        "If-Match": f'"{version}"',
        "Idempotency-Key": key,
    }


def _retry(client, source_job_id: str, headers: dict[str, str]):
    return client.post(
        f"/api/v1/jobs/{source_job_id}/retry",
        headers=headers,
    )


def test_retry_creates_immutable_child_and_replays_same_key(
    client,
    failed_file_scan,
    switch_job_actor,
):
    actor = switch_job_actor(failed_file_scan["retry_operator"])
    source_id = failed_file_scan["source_job_id"]
    before = client.get(f"/api/v1/jobs/{source_id}", headers=ORIGIN)
    assert before.status_code == 200
    source_before = before.json()["data"]
    headers = _headers(actor["csrf"], key="job-retry-api-file-0001")

    created = _retry(client, source_id, headers)

    assert created.status_code == 202, created.text
    assert created.headers["ETag"] == '"1"'
    assert created.headers["Cache-Control"] == "private, no-store"
    child = created.json()["data"]
    assert child["status"] == "pending"
    assert child["retry_of_job_id"] == source_id
    assert child["resource"] == source_before["resource"]

    source_after = client.get(f"/api/v1/jobs/{source_id}", headers=ORIGIN)
    assert source_after.json()["data"] == source_before

    replay = _retry(client, source_id, headers)
    assert replay.status_code == 200, replay.text
    assert replay.json()["data"]["id"] == child["id"]

    with failed_file_scan["db_engine"].connect() as connection:
        counts = connection.execute(
            text(
                "SELECT COUNT(*) FROM job_runs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND retry_of_job_id=UNHEX(REPLACE(:source,'-',''))"
            ),
            {
                "tenant": failed_file_scan["tenant_id"],
                "source": source_id,
            },
        ).scalar_one()
        audit = connection.execute(
            text(
                "SELECT action,resource_type FROM audit_logs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": failed_file_scan["tenant_id"]},
        ).one()
    assert counts == 1
    assert audit == ("job.retry", "job")


def test_retry_requires_session_permission_csrf_headers_and_tenant(
    client,
    failed_file_scan,
    switch_job_actor,
):
    source_id = failed_file_scan["source_job_id"]
    reader = switch_job_actor(failed_file_scan["actors"]["reader"])
    forbidden = _retry(
        client,
        source_id,
        _headers(reader["csrf"], key="job-retry-api-reader-01"),
    )
    assert forbidden.status_code == 403

    actor = switch_job_actor(failed_file_scan["retry_operator"])
    missing_csrf = _retry(
        client,
        source_id,
        {
            **ORIGIN,
            "If-Match": '"1"',
            "Idempotency-Key": "job-retry-api-no-csrf",
        },
    )
    assert missing_csrf.status_code == 403

    missing_if_match = _retry(
        client,
        source_id,
        {
            **ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "Idempotency-Key": "job-retry-api-no-match",
        },
    )
    assert missing_if_match.status_code == 428

    missing_key = _retry(
        client,
        source_id,
        {
            **ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "If-Match": '"1"',
        },
    )
    assert missing_key.status_code == 400

    stale = _retry(
        client,
        source_id,
        _headers(actor["csrf"], key="job-retry-api-stale-01", version=2),
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"

    other = switch_job_actor(failed_file_scan["actors"]["other_retry_operator"])
    foreign = _retry(
        client,
        source_id,
        _headers(other["csrf"], key="job-retry-api-other-01"),
    )
    assert foreign.status_code == 404

    client.cookies.clear()
    no_session = _retry(
        client,
        source_id,
        _headers(actor["csrf"], key="job-retry-api-no-session"),
    )
    assert no_session.status_code == 401


def test_retry_rejects_malformed_if_match_and_short_idempotency_key(
    client,
    failed_file_scan,
    switch_job_actor,
):
    actor = switch_job_actor(failed_file_scan["retry_operator"])
    source_id = failed_file_scan["source_job_id"]
    malformed = _retry(
        client,
        source_id,
        {
            **ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "If-Match": "not-a-version",
            "Idempotency-Key": "job-retry-invalid-version-0001",
        },
    )
    assert malformed.status_code == 400
    assert malformed.json()["error"]["code"] == "INVALID_REQUEST"

    short_key = _retry(
        client,
        source_id,
        {
            **ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "If-Match": '"1"',
            "Idempotency-Key": "123456789012345",
        },
    )
    assert short_key.status_code == 400
    assert short_key.json()["error"]["code"] == "INVALID_REQUEST"


def test_restricted_session_cannot_retry(
    client,
    failed_file_scan,
    switch_job_actor,
):
    actor = switch_job_actor(failed_file_scan["retry_operator"])
    with failed_file_scan["db_engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE auth_sessions SET access_mode='restricted' "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND membership_id=UNHEX(REPLACE(:actor,'-','')) "
                "AND status='active'"
            ),
            {
                "tenant": failed_file_scan["tenant_id"],
                "actor": failed_file_scan["retry_operator"]["member_id"],
            },
        )

    response = _retry(
        client,
        failed_file_scan["source_job_id"],
        _headers(actor["csrf"], key="job-retry-restricted-0001"),
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_same_retry_key_with_different_source_version_is_rejected(
    client,
    failed_file_scan,
    switch_job_actor,
):
    actor = switch_job_actor(failed_file_scan["retry_operator"])
    source_id = failed_file_scan["source_job_id"]
    key = "job-retry-version-bound-0001"
    first = _retry(client, source_id, _headers(actor["csrf"], key=key))
    assert first.status_code == 202

    changed_version = _retry(
        client,
        source_id,
        _headers(actor["csrf"], key=key, version=2),
    )

    assert changed_version.status_code == 409
    assert changed_version.json()["error"]["code"] == "STATE_CONFLICT"
    with failed_file_scan["db_engine"].connect() as connection:
        child_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM job_runs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND retry_of_job_id=UNHEX(REPLACE(:source,'-',''))"
            ),
            {
                "tenant": failed_file_scan["tenant_id"],
                "source": source_id,
            },
        ).scalar_one()
    assert child_count == 1


def test_unknown_source_returns_not_found_before_resource_lookup(
    client,
    failed_file_scan,
    switch_job_actor,
):
    actor = switch_job_actor(failed_file_scan["retry_operator"])

    response = _retry(
        client,
        str(uuid.uuid4()),
        _headers(actor["csrf"], key="job-retry-unknown-source-0001"),
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_retry_rejects_method_unsupported_kind_and_duplicate_request(
    client,
    failed_file_scan,
    insert_job,
    switch_job_actor,
):
    actor = switch_job_actor(failed_file_scan["retry_operator"])
    source_id = failed_file_scan["source_job_id"]
    get_retry = client.get(f"/api/v1/jobs/{source_id}/retry", headers=ORIGIN)
    assert get_retry.status_code == 405

    unsupported_id = "60000000-0000-4000-8000-000000000401"
    insert_job(
        failed_file_scan["db_engine"],
        tenant_id=failed_file_scan["tenant_id"],
        actor_id=failed_file_scan["owner_id"],
        job_id=unsupported_id,
        created_at=_now_naive(),
        kind="connection_revoke",
        status="failed",
        resource_type="connection",
    )
    unsupported = _retry(
        client,
        unsupported_id,
        _headers(actor["csrf"], key="job-retry-api-unsupported"),
    )
    assert unsupported.status_code == 409
    assert unsupported.json()["error"]["code"] == "STATE_CONFLICT"

    first = _retry(
        client,
        source_id,
        _headers(actor["csrf"], key="job-retry-api-duplicate-1"),
    )
    assert first.status_code == 202
    duplicate = _retry(
        client,
        source_id,
        _headers(actor["csrf"], key="job-retry-api-duplicate-2"),
    )
    assert duplicate.status_code == 409


def _now_naive():
    from datetime import UTC, datetime

    return datetime.now(UTC).replace(tzinfo=None)


def test_missing_if_match_precedes_state_guard(
    client,
    db_engine,
    insert_job,
    job_retry_setup,
    switch_job_actor,
):
    """缺 If-Match 的 428 先于状态守卫：同一未终止作业，带头时走 409 状态冲突。"""
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    job_id = str(uuid.uuid4())
    created = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=5)
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=job_id,
        created_at=created,
        kind="file_scan",
        status="pending",
        resource_type="file",
    )
    actor = switch_job_actor(job_retry_setup["retry_operator"])

    no_match = _retry(
        client,
        job_id,
        {
            **ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "Idempotency-Key": "job-retry-precedence-428",
        },
    )
    assert no_match.status_code == 428, no_match.text

    state_guard = _retry(
        client,
        job_id,
        _headers(actor["csrf"], key="job-retry-precedence-409"),
    )
    assert state_guard.status_code == 409, state_guard.text
    assert "版本已变化" not in state_guard.text
    assert "只有已终止的失败作业可以重试" in state_guard.text
