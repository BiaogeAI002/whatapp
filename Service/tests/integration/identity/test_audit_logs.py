from datetime import UTC, datetime, timedelta

from sqlalchemy import inspect, text
from support_fixtures import m_login as _m_login
from support_fixtures import p_login as _p_login

from app.modules.identity import audit


def test_audit_tables_are_created_by_migration(db_engine, migrated):
    names = set(inspect(db_engine).get_table_names())
    assert {"audit_logs", "platform_audit_logs"} <= names


def test_audit_columns_and_indexes_are_present(db_engine, migrated):
    audit_columns = inspect(db_engine).get_columns("audit_logs")
    expected = {
        "tenant_id", "actor_id", "actor_type", "action", "resource_type",
        "resource_id", "result", "trace_id", "redacted_diff", "created_at",
    }
    assert expected <= {column["name"] for column in audit_columns}
    assert not {"updated_at", "version"} & {column["name"] for column in audit_columns}
    indexes = {index["name"] for index in inspect(db_engine).get_indexes("audit_logs")}
    assert "ix_audit_logs_tenant_created" in indexes


_ORIGIN = {"Origin": "http://testserver"}


def _write_headers(csrf: str) -> dict[str, str]:
    return {**_ORIGIN, "X-CSRF-Token": csrf}


def _future_iso() -> str:
    return (datetime.now(UTC) + timedelta(hours=8)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _submit_request(client, tenant_id: str, csrf: str, actions: list[str]) -> str:
    response = client.post(
        f"/api/v1/tenants/{tenant_id}/support-access-requests",
        json={
            "reason": "审计测试申请",
            "requested_actions": actions,
            "requested_resource_scope": {},
            "expires_at": _future_iso(),
        },
        headers=_write_headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]["id"]


def _approve(client, request_id: str, csrf: str):
    return client.post(
        f"/api/v1/support-access-requests/{request_id}/approve",
        json={
            "allowed_actions": ["members.read"],
            "resource_scope": {},
            "expires_at": _future_iso(),
        },
        headers={**_write_headers(csrf), "If-Match": '"1"'},
    )


def test_approve_request_commits_grant_decision_and_audit(
    client, db_engine, make_tenant, make_user, make_platform_membership, mfa_keyring
):
    p_csrf, _, p_member_id, _ = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant, m_csrf, _, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.approve", "support.requests.read"),
    )
    request_id = str(__import__("uuid").uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO support_access_requests "
                "(tenant_id,id,created_at,updated_at,version,support_user_id,"
                "requested_actions,requested_resource_scope,reason,expires_at,decision,"
                "decided_by,grant_id) VALUES "
                "(UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:i,'-','')),UTC_TIMESTAMP(6),"
                "UTC_TIMESTAMP(6),1,UNHEX(REPLACE(:p,'-','')),:actions,:scope,:reason,"
                ":expires,'pending',NULL,NULL)"
            ),
            {
                "t": tenant["id"], "i": request_id, "p": p_member_id,
                "actions": '["members.read"]', "scope": "{}",
                "reason": "审计测试申请",
                "expires": datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=8),
            },
        )
    response = _approve(client, request_id, m_csrf)
    assert response.status_code == 201, response.text
    with db_engine.connect() as connection:
        decision = connection.execute(
            text(
                "SELECT decision FROM support_access_requests "
                "WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) "
                "AND id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"t": tenant["id"], "i": request_id},
        ).scalar_one()
        grant_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM support_access_grants "
                "WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
            ),
            {"t": tenant["id"]},
        ).scalar_one()
        audit_row = connection.execute(
            text(
                "SELECT action, resource_id, actor_id, trace_id FROM audit_logs "
                "WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
            ),
            {"t": tenant["id"]},
        ).mappings().one()
    assert decision == "approved"
    assert grant_count == 1
    assert audit_row["action"] == "support_access.approve"
    assert audit_row["trace_id"] != "-"


def test_audit_failure_rolls_back_grant_and_decision(
    client, db_engine, make_tenant, make_user, make_platform_membership, mfa_keyring, monkeypatch
):
    p_csrf, _, _, _ = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant, m_csrf, _, _ = _m_login(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        codes=("support.approve", "support.requests.read"),
    )
    request_id = _submit_request(client, tenant["id"], p_csrf, ["members.read"])

    def fail(*args, **kwargs):
        raise ValueError("audit failure")

    monkeypatch.setattr(audit, "record_tenant_audit", fail)
    response = _approve(client, request_id, m_csrf)
    assert response.status_code == 500, response.text
    with db_engine.connect() as connection:
        decision = connection.execute(
            text(
                "SELECT decision FROM support_access_requests "
                "WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) "
                "AND id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"t": tenant["id"], "i": request_id},
        ).scalar_one()
        grant_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM support_access_grants "
                "WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
            ),
            {"t": tenant["id"]},
        ).scalar_one()
    assert decision == "pending"
    assert grant_count == 0
