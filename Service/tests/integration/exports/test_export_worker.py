"""F10.01-C bounded CSV export worker."""

from pathlib import Path

import pytest
from sqlalchemy import text

from app.workers.export_worker import run_once

ORIGIN = {"Origin": "http://testserver"}


@pytest.mark.parametrize("status", ["suspended", "expired", "archived"])
def test_export_stops_when_tenant_is_no_longer_active(client, import_with_errors, status):
    from app import db
    from app.modules.exports.models import ExportJob
    from app.modules.identity.models import JobRun, Tenant

    created = _create_export(client, import_with_errors)
    tenant_id = import_with_errors["setup"]["tenant"]["id"]
    with db.session() as session:
        tenant = session.get(Tenant, tenant_id)
        assert tenant is not None
        tenant.status = status
        session.commit()
    assert run_once(settings=client.app.state.settings) is True
    with db.session() as session:
        row = session.get(ExportJob, (tenant_id, created["resource"]["id"]))
        job = session.get(JobRun, (tenant_id, created["id"]))
        assert row is not None and row.file_id is None
        assert job is not None and job.status == "failed"


def _create_export(client, fixture: dict) -> dict:
    response = client.post(
        "/api/v1/exports",
        json={
            "dataset": "import_errors",
            "filters": {"import_id": fixture["id"]},
            "fields": [
                "row_number",
                "disposition",
                "error_codes",
                "phone_masked",
                "display_name",
                "variables",
            ],
        },
        headers={
            **ORIGIN,
            "X-CSRF-Token": fixture["actor"]["csrf"],
            "Idempotency-Key": "f1001c-worker-export-0001",
        },
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]


def _export_file(client, fixture: dict, export_id: str) -> tuple[dict, bytes]:
    detail = client.get(f"/api/v1/exports/{export_id}", headers=ORIGIN)
    assert detail.status_code == 200, detail.text
    data = detail.json()["data"]
    with fixture["setup"]["db_engine"].connect() as connection:
        storage_key = connection.execute(
            text(
                "SELECT storage_key FROM files "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": fixture["setup"]["tenant"]["id"],
                "id": data["file_id"],
            },
        ).scalar_one()
    path = Path(client.app.state.settings.files_private_dir) / storage_key
    return data, path.read_bytes()


def test_worker_generates_only_nonvalid_rows_with_formula_protection(
    client,
    import_with_errors,
):
    created = _create_export(client, import_with_errors)
    export_id = created["resource"]["id"]
    assert run_once(settings=client.app.state.settings) is True
    assert run_once(settings=client.app.state.settings) is False

    detail, content = _export_file(client, import_with_errors, export_id)
    assert detail["status"] == "succeeded"
    assert detail["file_id"]
    text_body = content.decode("utf-8-sig")
    assert text_body.startswith("row_number,disposition,error_codes")
    assert "Valid Contact" not in text_body
    assert "'=SUM(1,1)" in text_body
    assert "PHONE_INVALID" in text_body
    assert "VARIABLE_CONFLICT" in text_body
    assert "+86****" in text_body

    with import_with_errors["setup"]["db_engine"].connect() as connection:
        stored_file = connection.execute(
            text(
                "SELECT purpose,status,upload_expires_at,expires_at,storage_key "
                "FROM files WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": import_with_errors["setup"]["tenant"]["id"],
                "id": detail["file_id"],
            },
        ).one()
    assert stored_file.purpose == "export"
    assert stored_file.status == "ready"
    assert stored_file.upload_expires_at is None
    assert stored_file.expires_at is not None
    assert stored_file.storage_key.encode() not in content

    job = client.get(created["status_url"], headers=ORIGIN).json()["data"]
    assert job["status"] == "succeeded"
    assert job["result_resource"]["type"] == "export"


def test_worker_marks_export_failed_when_permission_revoked(
    client,
    import_with_errors,
):
    created = _create_export(client, import_with_errors)
    export_id = created["resource"]["id"]
    with import_with_errors["setup"]["db_engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET next_retry_at=UTC_TIMESTAMP(6) "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": import_with_errors["setup"]["tenant"]["id"],
                "id": created["id"],
            },
        )
    with import_with_errors["setup"]["db_engine"].begin() as connection:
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
                "tenant": import_with_errors["setup"]["tenant"]["id"],
                "member": import_with_errors["actor"]["member_id"],
            },
        )
    assert run_once(settings=client.app.state.settings) is True
    import_with_errors["setup"]["switch"]("reader")
    detail = client.get(f"/api/v1/exports/{export_id}", headers=ORIGIN)
    assert detail.status_code == 200
    assert detail.json()["data"]["status"] == "failed"
    with import_with_errors["setup"]["db_engine"].connect() as connection:
        failed_job = connection.execute(
            text(
                "SELECT lease_until,next_retry_at FROM job_runs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": import_with_errors["setup"]["tenant"]["id"],
                "id": created["id"],
            },
        ).one()
    assert failed_job.lease_until is None
    assert failed_job.next_retry_at is None
