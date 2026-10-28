"""F21.02-A tenant Job list and detail compatibility."""

from datetime import UTC, timedelta

from sqlalchemy import text


def _list(client, **params):
    return client.get("/api/v1/jobs", params=params)


def test_job_list_requires_permission_but_existing_detail_stays_session_readable(
    client,
    job_setup,
    switch_job_actor,
):
    assert _list(client).status_code == 401

    detail_only = switch_job_actor(job_setup["actors"]["detail_only"])
    denied = _list(client)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN"

    detail = client.get(f"/api/v1/jobs/{job_setup['jobs']['running']}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["id"] == job_setup["jobs"]["running"]

    switch_job_actor(job_setup["actors"]["reader"])
    listed = _list(client)
    assert listed.status_code == 200
    assert listed.headers["cache-control"] == "private, no-store"
    assert detail_only["secret"] is None


def test_job_list_filters_order_and_cursor_are_stable(
    client,
    job_setup,
    switch_job_actor,
):
    switch_job_actor(job_setup["actors"]["reader"])
    all_jobs = _list(client, limit=100)
    assert [row["id"] for row in all_jobs.json()["data"]] == [
        job_setup["jobs"]["running"],
        job_setup["jobs"]["export"],
        job_setup["jobs"]["same_time_high"],
        job_setup["jobs"]["same_time_low"],
    ]

    succeeded = _list(client, status="succeeded", kind="member_invitation")
    assert [row["id"] for row in succeeded.json()["data"]] == [
        job_setup["jobs"]["same_time_low"]
    ]

    first = _list(
        client,
        kind="member_invitation",
        limit=1,
    )
    page = first.json()
    assert [row["id"] for row in page["data"]] == [
        job_setup["jobs"]["same_time_high"]
    ]
    cursor = page["page"]["next_cursor"]
    assert cursor

    second = _list(
        client,
        kind="member_invitation",
        limit=1,
        cursor=cursor,
    )
    assert [row["id"] for row in second.json()["data"]] == [
        job_setup["jobs"]["same_time_low"]
    ]

    changed = _list(
        client,
        kind="export_generate",
        limit=1,
        cursor=cursor,
    )
    assert changed.status_code == 400
    assert changed.json()["error"]["code"] == "INVALID_REQUEST"


def test_job_time_filters_are_inclusive(
    client,
    job_setup,
    switch_job_actor,
):
    switch_job_actor(job_setup["actors"]["reader"])
    base = job_setup["base"]
    response = _list(
        client,
        **{
            "from": (base + timedelta(hours=1)).replace(tzinfo=UTC).isoformat(),
            "to": (base + timedelta(hours=2)).replace(tzinfo=UTC).isoformat(),
        },
    )
    assert [row["id"] for row in response.json()["data"]] == [
        job_setup["jobs"]["running"],
        job_setup["jobs"]["export"],
    ]


def test_job_list_is_tenant_scoped_and_rejects_cursor_tampering(
    client,
    job_setup,
    switch_job_actor,
):
    switch_job_actor(job_setup["actors"]["reader"])
    first = _list(client, limit=1)
    cursor = first.json()["page"]["next_cursor"]
    assert cursor
    tampered = _list(client, limit=1, cursor=f"{cursor}x")
    assert tampered.status_code == 400

    with job_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "DELETE FROM job_runs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": job_setup["tenant"]["id"],
                "id": first.json()["data"][0]["id"],
            },
        )
    removed = _list(client, limit=1, cursor=cursor)
    assert removed.status_code == 400

    switch_job_actor(job_setup["actors"]["other_reader"])
    isolated = _list(client, kind="contact_import_validate")
    assert isolated.status_code == 200
    assert isolated.json()["data"] == []
    detail = client.get(f"/api/v1/jobs/{job_setup['jobs']['running']}")
    assert detail.status_code == 404


def test_job_list_validation_and_read_only_routes(
    client,
    job_setup,
    switch_job_actor,
):
    switch_job_actor(job_setup["actors"]["reader"])
    for params in (
        {"limit": 0},
        {"limit": 101},
        {"status": "unknown"},
        {"from": "2026-10-21T10:00:00"},
        {
            "from": "2026-10-21T12:00:00Z",
            "to": "2026-10-21T11:00:00Z",
        },
    ):
        response = _list(client, **params)
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "VALIDATION_FAILED"

    job_id = job_setup["jobs"]["running"]
    assert client.post("/api/v1/jobs", json={}).status_code == 405
    assert client.get(f"/api/v1/jobs/{job_id}/cancel").status_code == 404
    assert client.post(f"/api/v1/jobs/{job_id}/retry", json={}).status_code == 404
    assert client.delete(f"/api/v1/jobs/{job_id}").status_code == 405
