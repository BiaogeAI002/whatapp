"""F10.01A validation worker and conflict resolution."""

import pytest
from sqlalchemy import text

from app.workers.contact_import_worker import run_once

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, *, key: str) -> dict:
    return {
        **ORIGIN,
        "X-CSRF-Token": actor["csrf"],
        "Idempotency-Key": key,
    }


def _create(client, actor: dict, rows: list[dict], *, key: str) -> dict:
    response = client.post(
        "/api/v1/contact-imports/manual",
        json={"rows": rows, "default_region": "CN"},
        headers=_headers(actor, key=key),
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]


def _rows(client, import_id: str, disposition: str | None = None) -> list[dict]:
    query = f"?disposition={disposition}" if disposition else ""
    response = client.get(
        f"/api/v1/contact-imports/{import_id}/rows{query}",
        headers=ORIGIN,
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _detail(client, import_id: str) -> dict:
    response = client.get(
        f"/api/v1/contact-imports/{import_id}",
        headers=ORIGIN,
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


@pytest.mark.parametrize("cursor", [
    "W10", "bnVsbA", "MQ",
    "eyJ2IjogMSwgImFuY2hvciI6IDEyMywgInJvd19pZCI6IDEyMywgInJvd19u"
    "dW1iZXIiOiAxLCAiZmlsdGVycyI6ICJ4In0",
])
def test_import_row_cursor_requires_an_object(client, import_setup, cursor):
    admin = import_setup["switch"]("admin")
    job = _create(
        client, admin, [{"phone": "13900001001"}], key="import-invalid-cursor-0001",
    )
    import_id = job["resource"]["id"]
    response = client.get(
        f"/api/v1/contact-imports/{import_id}/rows",
        params={"cursor": cursor}, headers=ORIGIN,
    )
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "INVALID_REQUEST"


@pytest.mark.parametrize("status", ["suspended", "expired", "archived"])
def test_validation_stops_when_tenant_is_no_longer_active(client, import_setup, status):
    from app import db
    from app.modules.contact_imports.models import ContactImport
    from app.modules.identity.models import JobRun, Tenant

    admin = import_setup["switch"]("admin")
    job = _create(
        client, admin, [{"phone": "13900001001"}], key="import-tenant-stop-0001",
    )
    tenant_id = import_setup["tenant"]["id"]
    with db.session() as session:
        tenant = session.get(Tenant, tenant_id)
        assert tenant is not None
        tenant.status = status
        session.commit()
    assert run_once(settings=client.app.state.settings) is True
    with db.session() as session:
        row = session.get(ContactImport, (tenant_id, job["resource"]["id"]))
        stored_job = session.get(JobRun, (tenant_id, job["id"]))
        assert row is not None and row.status == "failed"
        assert stored_job is not None and stored_job.status == "failed"


def test_validation_marks_error_duplicate_and_conflict_without_contacts(
    client,
    import_setup,
):
    admin = import_setup["switch"]("admin")
    job = _create(
        client,
        admin,
        [
            {
                "phone": "13900001001",
                "display_name": "客户 A",
                "variables": {"first_name": "A"},
            },
            {
                "phone": "13900001001",
                "display_name": "客户 A",
                "variables": {"first_name": "A"},
            },
            {
                "phone": "13900001002",
                "display_name": "客户 B",
                "variables": {"first_name": "B"},
            },
            {
                "phone": "13900001002",
                "display_name": "客户 C",
                "variables": {"first_name": "C"},
            },
            {"phone": "bad"},
        ],
        key="manual-validation-0001",
    )
    import_id = job["resource"]["id"]

    assert run_once(settings=client.app.state.settings) is True
    assert run_once(settings=client.app.state.settings) is False

    detail = _detail(client, import_id)
    assert detail["status"] == "ready"
    assert detail["counts"] == {
        "total": 5,
        "valid": 1,
        "error": 1,
        "duplicate": 1,
        "conflict": 1,
    }
    rows = _rows(client, import_id)
    assert [row["disposition"] for row in rows] == [
        "valid",
        "duplicate",
        "conflict",
        "conflict",
        "error",
    ]

    with import_setup["db_engine"].connect() as connection:
        assert connection.execute(
            text(
                "SELECT COUNT(*) FROM contacts "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": import_setup["tenant"]["id"]},
        ).scalar_one() == 0

    validation_job = client.get(job["status_url"], headers=ORIGIN)
    assert validation_job.status_code == 200
    assert validation_job.json()["data"]["status"] == "succeeded"
    assert validation_job.json()["data"]["processed"] == 5


def test_validation_permission_revocation_leaves_clean_failed_job(
    client,
    import_setup,
):
    admin = import_setup["switch"]("admin")
    job = _create(
        client,
        admin,
        [{"phone": "13900001991"}],
        key="manual-validation-revoked-0001",
    )
    with import_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "DELETE rp FROM role_permissions rp "
                "JOIN member_roles mr ON mr.tenant_id=rp.tenant_id "
                "AND mr.role_id=rp.role_id "
                "WHERE mr.tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND mr.membership_id=UNHEX(REPLACE(:member,'-','')) "
                "AND rp.permission_code='contacts.import'"
            ),
            {
                "tenant": import_setup["tenant"]["id"],
                "member": admin["member_id"],
            },
        )

    assert run_once(settings=client.app.state.settings) is True
    with import_setup["db_engine"].connect() as connection:
        import_row = connection.execute(
            text(
                "SELECT status FROM contact_imports "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": import_setup["tenant"]["id"],
                "id": job["resource"]["id"],
            },
        ).one()
        row = connection.execute(
            text(
                "SELECT status,error_code,lease_until,next_retry_at "
                "FROM job_runs WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": import_setup["tenant"]["id"],
                "id": job["id"],
            },
        ).one()
    assert import_row.status == "failed"
    assert row.status == "failed"
    assert row.error_code == "IMPORT_PERMISSION_REVOKED"
    assert row.lease_until is None
    assert row.next_retry_at is None


def test_resolution_selects_one_row_and_revalidates(client, import_setup):
    admin = import_setup["switch"]("admin")
    job = _create(
        client,
        admin,
        [
            {
                "phone": "13900001101",
                "display_name": "客户 B",
                "variables": {"first_name": "B"},
            },
            {
                "phone": "13900001101",
                "display_name": "客户 C",
                "variables": {"first_name": "C"},
            },
        ],
        key="manual-resolution-0001",
    )
    import_id = job["resource"]["id"]
    assert run_once(settings=client.app.state.settings) is True
    before = _detail(client, import_id)
    conflicts = _rows(client, import_id, "conflict")
    assert len(conflicts) == 2
    assert conflicts[0]["normalized_contact_ref"] == conflicts[1]["normalized_contact_ref"]

    missing = client.patch(
        f"/api/v1/contact-imports/{import_id}/row-resolutions",
        json={
            "choices": [
                {
                    "normalized_contact_ref": conflicts[0]["normalized_contact_ref"],
                    "row_id": conflicts[1]["id"],
                }
            ]
        },
        headers={**ORIGIN, "X-CSRF-Token": admin["csrf"]},
    )
    assert missing.status_code == 428

    resolved = client.patch(
        f"/api/v1/contact-imports/{import_id}/row-resolutions",
        json={
            "choices": [
                {
                    "normalized_contact_ref": conflicts[0]["normalized_contact_ref"],
                    "row_id": conflicts[1]["id"],
                }
            ]
        },
        headers={
            **ORIGIN,
            "X-CSRF-Token": admin["csrf"],
            "If-Match": f'"{before["version"]}"',
        },
    )
    assert resolved.status_code == 202, resolved.text
    validating = _detail(client, import_id)
    assert validating["status"] == "validating"
    assert validating["config_hash"] != before["config_hash"]

    assert run_once(settings=client.app.state.settings) is True
    ready = _detail(client, import_id)
    assert ready["status"] == "ready"
    assert ready["counts"]["conflict"] == 0
    final_rows = _rows(client, import_id)
    assert [row["disposition"] for row in final_rows] == ["duplicate", "valid"]
    assert [row["selected"] for row in final_rows] == [False, True]
    assert final_rows[0]["error_codes"] == [
        "VARIABLE_CONFLICT",
        "CONFLICT_NOT_SELECTED",
    ]


def test_resolution_rejects_unknown_group_and_stale_version(client, import_setup):
    admin = import_setup["switch"]("admin")
    job = _create(
        client,
        admin,
        [
            {
                "phone": "13900001111",
                "variables": {"first_name": "A"},
            },
            {
                "phone": "13900001111",
                "variables": {"first_name": "B"},
            },
        ],
        key="manual-resolution-stale",
    )
    import_id = job["resource"]["id"]
    assert run_once(settings=client.app.state.settings) is True
    ready = _detail(client, import_id)
    conflicts = _rows(client, import_id, "conflict")

    unknown = client.patch(
        f"/api/v1/contact-imports/{import_id}/row-resolutions",
        json={
            "choices": [
                {
                    "normalized_contact_ref": "0" * 64,
                    "row_id": conflicts[0]["id"],
                }
            ]
        },
        headers={
            **ORIGIN,
            "X-CSRF-Token": admin["csrf"],
            "If-Match": f'"{ready["version"]}"',
        },
    )
    assert unknown.status_code == 400

    stale = client.patch(
        f"/api/v1/contact-imports/{import_id}/row-resolutions",
        json={
            "choices": [
                {
                    "normalized_contact_ref": conflicts[0]["normalized_contact_ref"],
                    "row_id": conflicts[0]["id"],
                }
            ]
        },
        headers={
            **ORIGIN,
            "X-CSRF-Token": admin["csrf"],
            "If-Match": '"1"',
        },
    )
    assert stale.status_code == 409
