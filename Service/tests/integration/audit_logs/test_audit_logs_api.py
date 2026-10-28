"""F21.01-A tenant audit query API."""

from datetime import UTC, timedelta

from sqlalchemy import text


def _list(client, **params):
    return client.get("/api/v1/audit-logs", params=params)


def test_audit_logs_require_m_permission_and_admin_mfa(
    client,
    audit_setup,
    switch_audit_actor,
):
    assert _list(client).status_code == 401

    switch_audit_actor(audit_setup["actors"]["no_permission"])
    denied = _list(client)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN"

    reader = switch_audit_actor(audit_setup["actors"]["reader"])
    assert reader["secret"]
    response = _list(client)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"


def test_filters_and_cursor_are_bound_to_tenant_and_filter_shape(
    client,
    audit_setup,
    switch_audit_actor,
):
    reader = switch_audit_actor(audit_setup["actors"]["reader"])
    first = _list(
        client,
        actor=reader["member_id"],
        action="member.update",
        limit=1,
    )
    assert first.status_code == 200, first.text
    page = first.json()
    assert [row["id"] for row in page["data"]] == [
        audit_setup["rows"]["same_time_high"]
    ]
    next_cursor = page["page"]["next_cursor"]
    assert next_cursor

    page_two = _list(
        client,
        actor=reader["member_id"],
        action="member.update",
        limit=1,
        cursor=next_cursor,
    )
    assert page_two.status_code == 200, page_two.text
    assert [row["id"] for row in page_two.json()["data"]] == [
        audit_setup["rows"]["same_time_low"]
    ]

    changed = _list(
        client,
        actor=reader["member_id"],
        action="role.update",
        limit=1,
        cursor=next_cursor,
    )
    assert changed.status_code == 400
    assert changed.json()["error"]["code"] == "INVALID_REQUEST"


def test_time_result_and_action_filters_are_exact_and_stable(
    client,
    audit_setup,
    switch_audit_actor,
):
    switch_audit_actor(audit_setup["actors"]["reader"])
    base = audit_setup["base"]
    all_own = _list(client, limit=100)
    assert all_own.status_code == 200
    assert [row["id"] for row in all_own.json()["data"]] == [
        audit_setup["rows"]["legacy_secret"],
        audit_setup["rows"]["failure"],
        audit_setup["rows"]["approval"],
        audit_setup["rows"]["same_time_high"],
        audit_setup["rows"]["same_time_low"],
    ]

    approval = _list(client, action="support_access.approve")
    assert [row["id"] for row in approval.json()["data"]] == [
        audit_setup["rows"]["legacy_secret"],
        audit_setup["rows"]["approval"],
    ]

    failures = _list(client, result="failure")
    assert [row["id"] for row in failures.json()["data"]] == [
        audit_setup["rows"]["failure"],
        audit_setup["rows"]["same_time_high"],
    ]

    boundary = _list(
        client,
        **{
            "from": (base + timedelta(hours=1)).replace(tzinfo=UTC).isoformat(),
            "to": (base + timedelta(hours=2)).replace(tzinfo=UTC).isoformat(),
        },
    )
    assert [row["id"] for row in boundary.json()["data"]] == [
        audit_setup["rows"]["failure"],
        audit_setup["rows"]["approval"],
    ]


def test_cross_tenant_rows_and_sensitive_legacy_values_are_not_returned(
    client,
    audit_setup,
    switch_audit_actor,
):
    switch_audit_actor(audit_setup["actors"]["reader"])
    own = _list(client, limit=100)
    assert audit_setup["rows"]["other"] not in {
        row["id"] for row in own.json()["data"]
    }

    legacy = next(
        row
        for row in own.json()["data"]
        if row["id"] == audit_setup["rows"]["legacy_secret"]
    )
    assert legacy["redacted_diff"] == {"safe": "visible"}
    for secret in (
        "provider-secret-token",
        "provider-secret-cookie",
        "provider-secret-auth",
    ):
        assert secret not in own.text

    switch_audit_actor(audit_setup["actors"]["other_reader"])
    other = _list(client, actor=audit_setup["actors"]["reader"]["member_id"])
    assert other.status_code == 200
    assert other.json()["data"] == []


def test_cursor_rejects_tampering_and_a_removed_anchor(
    client,
    audit_setup,
    switch_audit_actor,
):
    switch_audit_actor(audit_setup["actors"]["reader"])
    first = _list(client, limit=1)
    cursor = first.json()["page"]["next_cursor"]
    assert cursor

    tampered = _list(client, limit=1, cursor=f"{cursor}x")
    assert tampered.status_code == 400
    assert tampered.json()["error"]["code"] == "INVALID_REQUEST"

    with audit_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "DELETE FROM audit_logs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": audit_setup["tenant"]["id"],
                "id": first.json()["data"][0]["id"],
            },
        )
    removed = _list(client, limit=1, cursor=cursor)
    assert removed.status_code == 400
    assert removed.json()["error"]["code"] == "INVALID_REQUEST"


def test_invalid_time_and_limit_parameters_fail_validation(
    client,
    audit_setup,
    switch_audit_actor,
):
    switch_audit_actor(audit_setup["actors"]["reader"])
    for params in (
        {"limit": 0},
        {"limit": 101},
        {"actor": "not-a-uuid"},
        {"result": "denied"},
        {"from": "2026-10-20T10:00:00"},
        {
            "from": "2026-10-20T12:00:00Z",
            "to": "2026-10-20T11:00:00Z",
        },
    ):
        response = _list(client, **params)
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "VALIDATION_FAILED"


def test_audit_query_exposes_no_mutation_or_detail_commands(
    client,
    audit_setup,
    switch_audit_actor,
):
    switch_audit_actor(audit_setup["actors"]["reader"])
    row_id = audit_setup["rows"]["approval"]
    assert client.get(f"/api/v1/audit-logs/{row_id}").status_code == 404
    assert client.post("/api/v1/audit-logs", json={}).status_code == 405
    assert client.patch(f"/api/v1/audit-logs/{row_id}", json={}).status_code == 404
    assert client.delete(f"/api/v1/audit-logs/{row_id}").status_code == 404
