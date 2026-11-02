"""F21.02-D local retrying and running Job cancellation API."""

import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

ORIGIN = {"Origin": "http://testserver"}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _headers(csrf: str, version: int = 1) -> dict[str, str]:
    return {
        **ORIGIN,
        "X-CSRF-Token": csrf,
        "If-Match": f'"{version}"',
    }


def _cancel(client, job_id: str, *, csrf: str, version: int = 1):
    return client.post(
        f"/api/v1/jobs/{job_id}/cancel",
        headers=_headers(csrf, version),
    )


def _insert_file(
    db_engine,
    *,
    tenant_id: str,
    owner_id: str,
    status: str = "retrying",
) -> str:
    file_id = str(uuid.uuid4())
    current = _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO files "
                "(tenant_id,id,created_at,updated_at,version,purpose,storage_key,"
                "filename,declared_mime,detected_mime,size_bytes,sha256,status,"
                "upload_token_hash,upload_expires_at,uploaded_at,expires_at,"
                "scan_engine,scan_checked_at,error_code,created_by) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,4,'contact_import',:key,"
                "'cancel.csv','text/csv','text/csv',12,:sha,:status,NULL,:upload_expiry,"
                ":now,NULL,NULL,NULL,'FILE_SCAN_UNAVAILABLE',"
                "UNHEX(REPLACE(:owner,'-','')))"
            ),
            {
                "tenant": tenant_id,
                "id": file_id,
                "now": current,
                "key": f"cancel/{uuid.uuid4().hex}.csv",
                "sha": "e" * 64,
                "status": status,
                "upload_expiry": current + timedelta(days=1),
                "owner": owner_id,
            },
        )
    return file_id


def _insert_job_row(
    db_engine,
    *,
    tenant_id: str,
    owner_id: str,
    job_id: str,
    kind: str,
    status: str,
    resource_type: str,
    resource_id: str | None = None,
    lease_until: datetime | None = None,
    next_retry_at: datetime | None = None,
) -> None:
    current = _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO job_runs "
                "(tenant_id,id,created_at,updated_at,version,kind,resource_type,"
                "resource_id,initiator_type,initiator_id,expected_resource_version,"
                "result_resource_type,result_resource_id,processed,succeeded,failed,"
                "status,attempt,lease_until,lease_generation,next_retry_at,error_code) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,:kind,:resource_type,"
                "UNHEX(REPLACE(:resource_id,'-','')),'member',"
                "UNHEX(REPLACE(:owner,'-','')),1,NULL,NULL,0,0,0,"
                ":status,0,:lease_until,0,:next_retry_at,"
                "CASE WHEN :status='failed' THEN 'JOB_FAILED' ELSE NULL END)"
            ),
            {
                "tenant": tenant_id,
                "id": job_id,
                "now": current,
                "kind": kind,
                "resource_type": resource_type,
                "resource_id": resource_id or str(uuid.uuid4()),
                "owner": owner_id,
                "status": status,
                "lease_until": lease_until,
                "next_retry_at": next_retry_at,
            },
        )


def _insert_contact_import(
    db_engine,
    *,
    tenant_id: str,
    owner_id: str,
    import_id: str,
    job_id: str,
    kind: str,
) -> None:
    current = _now()
    is_validation = kind == "contact_import_validate"
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO contact_imports "
                "(tenant_id,id,created_at,updated_at,version,source_kind,file_id,"
                "mapping,source_hash,config_hash,default_region,status,counts,"
                "validation_job_id,processing_job_id,initiator_member_id,confirmed_by) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,4,'manual',NULL,NULL,"
                ":source_hash,:config_hash,NULL,:status,:counts,"
                "UNHEX(REPLACE(:validation_job,'-','')),"
                "UNHEX(REPLACE(:processing_job,'-','')),"
                "UNHEX(REPLACE(:owner,'-','')),NULL)"
            ),
            {
                "tenant": tenant_id,
                "id": import_id,
                "now": current,
                "source_hash": "b" * 64,
                "config_hash": "c" * 64,
                "status": "validating" if is_validation else "processing",
                "counts": '{"total":2,"valid":2,"error":0,"duplicate":0,"conflict":0}',
                "validation_job": job_id if is_validation else None,
                "processing_job": None if is_validation else job_id,
                "owner": owner_id,
            },
        )


def _insert_export(
    db_engine,
    *,
    tenant_id: str,
    owner_id: str,
    export_id: str,
    job_id: str,
) -> None:
    current = _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO export_jobs "
                "(tenant_id,id,created_at,updated_at,version,job_id,dataset,"
                "requested_by,filters,fields,file_id,expires_at) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,2,"
                "UNHEX(REPLACE(:job,'-','')),'import_errors',"
                "UNHEX(REPLACE(:owner,'-','')),:filters,:fields,NULL,:expires)"
            ),
            {
                "tenant": tenant_id,
                "id": export_id,
                "now": current,
                "job": job_id,
                "owner": owner_id,
                "filters": json.dumps({"import_id": str(uuid.uuid4())}),
                "fields": json.dumps(["row_number", "disposition"]),
                "expires": current + timedelta(hours=1),
            },
        )


def _insert_keyword_scan(
    db_engine,
    *,
    tenant_id: str,
    owner_id: str,
    scan_id: str,
    job_id: str,
) -> None:
    current = _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO keyword_scan_runs "
                "(tenant_id,id,created_at,updated_at,version,job_id,requested_by,"
                "mode,from_at,to_at,rule_versions,started_at,finished_at,"
                "last_success_watermark) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,3,"
                "UNHEX(REPLACE(:job,'-','')),UNHEX(REPLACE(:owner,'-','')),"
                "'range',:from_at,:to_at,:rules,:started,NULL,NULL)"
            ),
            {
                "tenant": tenant_id,
                "id": scan_id,
                "now": current,
                "job": job_id,
                "owner": owner_id,
                "from_at": current - timedelta(hours=1),
                "to_at": current,
                "rules": "{}",
                "started": current - timedelta(minutes=5),
            },
        )


def test_retrying_local_job_cancels_immediately_and_finalizes_file(
    client,
    job_setup,
    db_engine,
    switch_job_actor,
):
    tenant_id = job_setup["tenant"]["id"]
    owner_id = job_setup["actors"]["reader"]["member_id"]
    job_id = str(uuid.uuid4())
    file_id = _insert_file(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
    )
    _insert_job_row(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind="file_scan",
        status="retrying",
        resource_type="file",
        resource_id=file_id,
        next_retry_at=_now() + timedelta(minutes=1),
    )
    operator = switch_job_actor(job_setup["actors"]["cancel_operator"])

    response = _cancel(client, job_id, csrf=operator["csrf"])

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["status"] == "cancelled"
    assert data["version"] == 2
    assert data["error_code"] == "JOB_CANCELLED"
    assert data["cancel_requested_at"] is None
    with db_engine.connect() as connection:
        file_row = connection.execute(
            text(
                "SELECT status,version,error_code FROM files "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": file_id},
        ).mappings().one()
        job_row = connection.execute(
            text(
                "SELECT status,version,next_retry_at,lease_until "
                "FROM job_runs WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": job_id},
        ).mappings().one()
        audit = connection.execute(
            text(
                "SELECT action,resource_type FROM audit_logs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": tenant_id},
        ).one()
    assert file_row == {
        "status": "failed",
        "version": 5,
        "error_code": "FILE_SCAN_CANCELLED",
    }
    assert job_row["status"] == "cancelled"
    assert job_row["version"] == 2
    assert job_row["next_retry_at"] is None
    assert job_row["lease_until"] is None
    assert tuple(audit) == ("job.cancel", "job")


def test_retrying_contact_import_cancels_without_deleting_snapshots(
    client,
    job_setup,
    db_engine,
    switch_job_actor,
):
    tenant_id = job_setup["tenant"]["id"]
    owner_id = job_setup["actors"]["reader"]["member_id"]
    job_id = str(uuid.uuid4())
    import_id = str(uuid.uuid4())
    _insert_job_row(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind="contact_import_apply",
        status="retrying",
        resource_type="contact_import",
        resource_id=import_id,
        next_retry_at=_now() + timedelta(minutes=1),
    )
    _insert_contact_import(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        import_id=import_id,
        job_id=job_id,
        kind="contact_import_apply",
    )
    operator = switch_job_actor(job_setup["actors"]["cancel_operator"])

    response = _cancel(client, job_id, csrf=operator["csrf"])

    assert response.status_code == 200, response.text
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT status,version,counts,LOWER(HEX(processing_job_id)) pointer "
                "FROM contact_imports WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": import_id},
        ).mappings().one()
    assert row["status"] == "cancelled"
    assert row["version"] == 5
    assert json.loads(row["counts"])["total"] == 2
    assert row["pointer"] == job_id.replace("-", "")


def test_retrying_export_cancels_without_creating_result_file(
    client,
    job_setup,
    db_engine,
    switch_job_actor,
):
    tenant_id = job_setup["tenant"]["id"]
    owner_id = job_setup["actors"]["reader"]["member_id"]
    job_id = str(uuid.uuid4())
    export_id = str(uuid.uuid4())
    _insert_job_row(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind="export_generate",
        status="retrying",
        resource_type="export",
        resource_id=export_id,
        next_retry_at=_now() + timedelta(minutes=1),
    )
    _insert_export(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        export_id=export_id,
        job_id=job_id,
    )
    operator = switch_job_actor(job_setup["actors"]["cancel_operator"])

    response = _cancel(client, job_id, csrf=operator["csrf"])

    assert response.status_code == 200, response.text
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT version,file_id,LOWER(HEX(job_id)) pointer "
                "FROM export_jobs WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": export_id},
        ).mappings().one()
    assert row["version"] == 3
    assert row["file_id"] is None
    assert row["pointer"] == job_id.replace("-", "")


def test_retrying_keyword_scan_cancels_without_advancing_watermark(
    client,
    job_setup,
    db_engine,
    switch_job_actor,
):
    tenant_id = job_setup["tenant"]["id"]
    owner_id = job_setup["actors"]["reader"]["member_id"]
    job_id = str(uuid.uuid4())
    scan_id = str(uuid.uuid4())
    _insert_job_row(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind="keyword_scan",
        status="retrying",
        resource_type="keyword_scan",
        resource_id=scan_id,
        next_retry_at=_now() + timedelta(minutes=1),
    )
    _insert_keyword_scan(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        scan_id=scan_id,
        job_id=job_id,
    )
    operator = switch_job_actor(job_setup["actors"]["cancel_operator"])

    response = _cancel(client, job_id, csrf=operator["csrf"])

    assert response.status_code == 200, response.text
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT version,finished_at,last_success_watermark,"
                "LOWER(HEX(job_id)) pointer FROM keyword_scan_runs "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": scan_id},
        ).mappings().one()
    assert row["version"] == 4
    assert row["finished_at"] is not None
    assert row["last_success_watermark"] is None
    assert row["pointer"] == job_id.replace("-", "")


def test_running_local_job_records_idempotent_cancel_request(
    client,
    job_setup,
    db_engine,
    switch_job_actor,
):
    tenant_id = job_setup["tenant"]["id"]
    owner_id = job_setup["actors"]["reader"]["member_id"]
    job_id = str(uuid.uuid4())
    lease_until = _now() + timedelta(minutes=2)
    _insert_job_row(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind="contact_import_apply",
        status="running",
        resource_type="contact_import",
        lease_until=lease_until,
    )
    operator = switch_job_actor(job_setup["actors"]["cancel_operator"])

    accepted = _cancel(client, job_id, csrf=operator["csrf"])
    replay = _cancel(client, job_id, csrf=operator["csrf"], version=2)

    assert accepted.status_code == 202, accepted.text
    first = accepted.json()["data"]
    assert first["status"] == "running"
    assert first["version"] == 2
    assert first["cancel_requested_at"] is not None
    assert accepted.headers["etag"] == '"2"'
    assert replay.status_code == 202
    second = replay.json()["data"]
    assert second["version"] == 2
    assert second["cancel_requested_at"] == first["cancel_requested_at"]
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT status,version,lease_until,"
                "cancel_requested_at IS NOT NULL requested,"
                "LOWER(HEX(cancel_requested_by)) requested_by_hex "
                "FROM job_runs WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": job_id},
        ).mappings().one()
        audits = connection.execute(
            text(
                "SELECT action FROM audit_logs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "ORDER BY created_at,id"
            ),
            {"tenant": tenant_id},
        ).scalars().all()
    assert row["status"] == "running"
    assert row["version"] == 2
    assert row["lease_until"] == lease_until
    assert row["requested"] == 1
    assert row["requested_by_hex"] == (
        job_setup["actors"]["cancel_operator"]["member_id"].replace("-", "")
    )
    assert audits == ["job.cancel_request"]


def test_cancel_gate_rejects_terminal_external_stale_and_foreign_jobs(
    client,
    job_setup,
    db_engine,
    switch_job_actor,
):
    tenant_id = job_setup["tenant"]["id"]
    owner_id = job_setup["actors"]["reader"]["member_id"]
    actor = switch_job_actor(job_setup["actors"]["cancel_operator"])
    reader = switch_job_actor(job_setup["actors"]["reader"])
    reader_denied = _cancel(
        client,
        job_setup["jobs"]["running"],
        csrf=reader["csrf"],
    )
    assert reader_denied.status_code == 403

    actor = switch_job_actor(job_setup["actors"]["cancel_operator"])
    rejected = []
    for kind, status in (
        ("file_scan", "succeeded"),
        ("file_scan", "cancelled"),
        ("connection_check", "running"),
        ("file_delete", "retrying"),
    ):
        job_id = str(uuid.uuid4())
        _insert_job_row(
            db_engine,
            tenant_id=tenant_id,
            owner_id=owner_id,
            job_id=job_id,
            kind=kind,
            status=status,
            resource_type="unsupported",
            lease_until=(
                _now() + timedelta(minutes=1) if status == "running" else None
            ),
        )
        rejected.append(_cancel(client, job_id, csrf=actor["csrf"]))
    assert [response.status_code for response in rejected] == [409, 409, 409, 409]

    running_id = str(uuid.uuid4())
    _insert_job_row(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=running_id,
        kind="keyword_scan",
        status="running",
        resource_type="keyword_scan",
        lease_until=_now() + timedelta(minutes=1),
    )
    stale = _cancel(client, running_id, csrf=actor["csrf"], version=9)
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"

    foreign_id = job_setup["jobs"]["other"]
    foreign = _cancel(client, foreign_id, csrf=actor["csrf"])
    assert foreign.status_code == 404
