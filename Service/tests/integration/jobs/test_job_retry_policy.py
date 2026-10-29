"""F21.02-C local retry policy and resource reset rules."""

import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.core.errors import RESOURCE_NOT_FOUND, STATE_CONFLICT
from app.modules.identity import audit as audit_module
from app.modules.identity.services.common import ServiceError

try:
    from app.modules.identity.services.job_retry import create_retry_job
except ModuleNotFoundError:
    create_retry_job = None


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _insert_file(
    db_engine,
    *,
    tenant_id: str,
    owner_id: str,
    status: str = "failed",
    created_by_id: str | None = None,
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
                "UNHEX(REPLACE(:id,'-','')),:now,:now,3,'contact_import',:key,"
                "'retry.csv','text/csv','text/csv',12,:sha,:status,NULL,:upload_expiry,"
                ":now,NULL,NULL,NULL,:error,UNHEX(REPLACE(:owner,'-','')))"
            ),
            {
                "tenant": tenant_id,
                "id": file_id,
                "now": current,
                "key": f"retry/{uuid.uuid4().hex}.csv",
                "sha": "a" * 64,
                "status": status,
                "upload_expiry": current + timedelta(days=1),
                "error": "FILE_SCAN_UNAVAILABLE" if status == "failed" else None,
                "owner": created_by_id or owner_id,
            },
        )
    return file_id


def _insert_contact_import(
    db_engine,
    *,
    tenant_id: str,
    owner_id: str,
    import_id: str,
    validation_job_id: str | None,
    processing_job_id: str | None,
    status: str = "failed",
) -> None:
    current = _now()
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
                "UNHEX(REPLACE(:owner,'-','')),"
                "CASE WHEN :processing_job IS NULL THEN NULL "
                "ELSE UNHEX(REPLACE(:owner,'-','')) END)"
            ),
            {
                "tenant": tenant_id,
                "id": import_id,
                "now": current,
                "source_hash": "b" * 64,
                "config_hash": "c" * 64,
                "status": status,
                "counts": '{"total":1,"valid":1,"error":0,"duplicate":0,"conflict":0}',
                "validation_job": validation_job_id,
                "processing_job": processing_job_id,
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
    expires_at: datetime | None = None,
    file_id: str | None = None,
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
                "UNHEX(REPLACE(:owner,'-','')),:filters,:fields,"
                "UNHEX(REPLACE(:file,'-','')),:expires)"
            ),
            {
                "tenant": tenant_id,
                "id": export_id,
                "now": current,
                "job": job_id,
                "owner": owner_id,
                "filters": json.dumps({"import_id": str(uuid.uuid4())}),
                "fields": json.dumps(["row_number", "disposition"]),
                "file": file_id,
                "expires": expires_at or current + timedelta(hours=1),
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
                "'range',:from_at,:to_at,:rules,:started,:finished,NULL)"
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
                "finished": current - timedelta(minutes=4),
            },
        )


def _retry(
    *,
    tenant_id: str,
    source_job_id: str,
    caller_id: str,
    version: int = 1,
    key: str = "job-retry-file-scan-0001",
):
    assert create_retry_job is not None, "safe retry service is missing"
    return create_retry_job(
        tenant_id,
        source_job_id,
        caller_id,
        expected_version=version,
        idempotency_key=key,
    )


def _assert_retry_conflict_without_child(
    db_engine,
    *,
    tenant_id: str,
    source_job_id: str,
    caller_id: str,
    key: str,
    expected_code: str = STATE_CONFLICT,
) -> None:
    with pytest.raises(ServiceError) as caught:
        _retry(
            tenant_id=tenant_id,
            source_job_id=source_job_id,
            caller_id=caller_id,
            key=key,
        )
    assert caught.value.code == expected_code
    with db_engine.connect() as connection:
        child_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM job_runs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND retry_of_job_id=UNHEX(REPLACE(:source,'-',''))"
            ),
            {"tenant": tenant_id, "source": source_job_id},
        ).scalar_one()
        idempotency_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM idempotency_records "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND actor_type='member' "
                "AND actor_id=UNHEX(REPLACE(:actor,'-','')) "
                "AND operation='job.retry' AND `key`=:key"
            ),
            {"tenant": tenant_id, "actor": caller_id, "key": key},
        ).scalar_one()
    assert child_count == 0
    assert idempotency_count == 0


def test_file_scan_retry_creates_child_and_preserves_source(
    db_engine,
    insert_job,
    job_retry_setup,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    caller_id = job_retry_setup["retry_operator"]["member_id"]
    file_id = _insert_file(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
    )
    source_id = "60000000-0000-4000-8000-000000000101"
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=source_id,
        created_at=_now() - timedelta(minutes=5),
        kind="file_scan",
        status="failed",
        resource_type="file",
        resource_id=file_id,
    )

    child_view, created = _retry(
        tenant_id=tenant_id,
        source_job_id=source_id,
        caller_id=caller_id,
    )

    assert created is True
    assert child_view["id"] != source_id
    assert child_view["status"] == "pending"
    assert child_view["retry_of_job_id"] == source_id

    with db_engine.connect() as connection:
        source = connection.execute(
            text(
                "SELECT status,version,processed,succeeded,failed,error_code,"
                "lease_until,next_retry_at,retry_of_job_id "
                "FROM job_runs WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": source_id},
        ).mappings().one()
        child = connection.execute(
            text(
                "SELECT status,attempt,version,LOWER(HEX(resource_id)) resource_id_hex,"
                "LOWER(HEX(initiator_id)) initiator_id_hex,"
                "LOWER(HEX(retry_of_job_id)) retry_of_job_id_hex,"
                "processed,succeeded,failed,error_code,lease_until "
                "FROM job_runs WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": child_view["id"]},
        ).mappings().one()
        file_row = connection.execute(
            text(
                "SELECT status,version,error_code FROM files "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": file_id},
        ).mappings().one()
        idempotency = connection.execute(
            text(
                "SELECT operation,LOWER(HEX(resource_id)) resource_id_hex "
                "FROM idempotency_records "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND `key`=:key"
            ),
            {"tenant": tenant_id, "key": "job-retry-file-scan-0001"},
        ).mappings().one()
        audit = connection.execute(
            text(
                "SELECT LOWER(HEX(actor_id)) actor_id_hex,action,resource_type,"
                "LOWER(HEX(resource_id)) resource_id_hex,redacted_diff "
                "FROM audit_logs WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": tenant_id},
        ).mappings().one()

    assert source["status"] == "failed"
    assert source["version"] == 1
    assert source["processed"] == 1
    assert source["succeeded"] == 0
    assert source["failed"] == 1
    assert source["error_code"] == "JOB_FAILED"
    assert source["lease_until"] is None
    assert source["next_retry_at"] is None
    assert source["retry_of_job_id"] is None

    assert child["status"] == "pending"
    assert child["attempt"] == 0
    assert child["version"] == 1
    assert child["resource_id_hex"] == file_id.replace("-", "")
    assert child["initiator_id_hex"] == owner_id.replace("-", "")
    assert child["retry_of_job_id_hex"] == source_id.replace("-", "")
    assert child["processed"] == child["succeeded"] == child["failed"] == 0
    assert child["error_code"] is None
    assert child["lease_until"] is None
    assert file_row == {"status": "retrying", "version": 4, "error_code": None}
    assert idempotency["operation"] == "job.retry"
    assert idempotency["resource_id_hex"] == child_view["id"].replace("-", "")
    assert audit["actor_id_hex"] == caller_id.replace("-", "")
    assert audit["action"] == "job.retry"
    assert audit["resource_type"] == "job"
    assert audit["resource_id_hex"] == child_view["id"].replace("-", "")
    assert json.loads(audit["redacted_diff"]) == {
        "source_job_id": source_id,
        "retried_job_id": child_view["id"],
        "kind": "file_scan",
    }


@pytest.mark.parametrize(
    ("kind", "expected_status", "pointer_prefix"),
    [
        ("contact_import_validate", "validating", "validation"),
        ("contact_import_apply", "processing", "processing"),
    ],
)
def test_contact_import_retry_resets_status_and_job_pointer(
    db_engine,
    insert_job,
    job_retry_setup,
    kind,
    expected_status,
    pointer_prefix,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    caller_id = job_retry_setup["retry_operator"]["member_id"]
    source_id = (
        "60000000-0000-4000-8000-000000000102"
        if kind.endswith("validate")
        else "60000000-0000-4000-8000-000000000103"
    )
    import_id = str(uuid.uuid4())
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=source_id,
        created_at=_now() - timedelta(minutes=3),
        kind=kind,
        status="failed",
        resource_type="contact_import",
        resource_id=import_id,
    )
    _insert_contact_import(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        import_id=import_id,
        validation_job_id=source_id if pointer_prefix == "validation" else None,
        processing_job_id=source_id if pointer_prefix == "processing" else None,
    )

    child, created = _retry(
        tenant_id=tenant_id,
        source_job_id=source_id,
        caller_id=caller_id,
        key=f"job-retry-{kind}-0001",
    )

    assert created is True
    assert child["retry_of_job_id"] == source_id
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT status,version,"
                "LOWER(HEX(validation_job_id)) validation_job_hex,"
                "LOWER(HEX(processing_job_id)) processing_job_hex "
                "FROM contact_imports WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": import_id},
        ).mappings().one()
    assert row["status"] == expected_status
    assert row["version"] == 5
    assert row[f"{pointer_prefix}_job_hex"] == child["id"].replace("-", "")


def test_export_retry_moves_job_pointer_without_extending_expiry(
    db_engine,
    insert_job,
    job_retry_setup,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    caller_id = job_retry_setup["retry_operator"]["member_id"]
    source_id = "60000000-0000-4000-8000-000000000104"
    export_id = str(uuid.uuid4())
    expires_at = _now() + timedelta(minutes=30)
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=source_id,
        created_at=_now() - timedelta(minutes=2),
        kind="export_generate",
        status="failed",
        resource_type="export",
        resource_id=export_id,
    )
    _insert_export(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        export_id=export_id,
        job_id=source_id,
        expires_at=expires_at,
    )

    child, created = _retry(
        tenant_id=tenant_id,
        source_job_id=source_id,
        caller_id=caller_id,
        key="job-retry-export-generate-0001",
    )

    assert created is True
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT LOWER(HEX(job_id)) job_id_hex,version,expires_at "
                "FROM export_jobs WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": export_id},
        ).mappings().one()
    assert row["job_id_hex"] == child["id"].replace("-", "")
    assert row["version"] == 3
    assert row["expires_at"] == expires_at


def test_keyword_scan_retry_reuses_snapshot_and_clears_run_timestamps(
    db_engine,
    insert_job,
    job_retry_setup,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    caller_id = job_retry_setup["retry_operator"]["member_id"]
    source_id = "60000000-0000-4000-8000-000000000105"
    scan_id = str(uuid.uuid4())
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=source_id,
        created_at=_now() - timedelta(minutes=1),
        kind="keyword_scan",
        status="failed",
        resource_type="keyword_scan",
        resource_id=scan_id,
    )
    _insert_keyword_scan(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        scan_id=scan_id,
        job_id=source_id,
    )

    child, created = _retry(
        tenant_id=tenant_id,
        source_job_id=source_id,
        caller_id=caller_id,
        key="job-retry-keyword-scan-0001",
    )

    assert created is True
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT LOWER(HEX(job_id)) job_id_hex,version,rule_versions,"
                "started_at,finished_at FROM keyword_scan_runs "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": scan_id},
        ).mappings().one()
    assert row["job_id_hex"] == child["id"].replace("-", "")
    assert row["version"] == 4
    assert json.loads(row["rule_versions"]) == {}
    assert row["started_at"] is None
    assert row["finished_at"] is None


@pytest.mark.parametrize("defect", ["missing", "wrong_status", "wrong_creator"])
def test_file_scan_retry_rejects_invalid_resource_preconditions(
    db_engine,
    insert_job,
    job_retry_setup,
    defect,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    caller_id = job_retry_setup["retry_operator"]["member_id"]
    file_id = str(uuid.uuid4())
    if defect != "missing":
        file_id = _insert_file(
            db_engine,
            tenant_id=tenant_id,
            owner_id=owner_id,
            status="ready" if defect == "wrong_status" else "failed",
            created_by_id=caller_id if defect == "wrong_creator" else None,
        )
    source_id = str(uuid.uuid4())
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=source_id,
        created_at=_now(),
        kind="file_scan",
        status="failed",
        resource_type="file",
        resource_id=file_id,
    )
    key = f"job-retry-file-{defect}-0001"

    _assert_retry_conflict_without_child(
        db_engine,
        tenant_id=tenant_id,
        source_job_id=source_id,
        caller_id=caller_id,
        key=key,
    )
    if defect != "missing":
        with db_engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT status,version,error_code FROM files "
                    "WHERE id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"id": file_id},
            ).mappings().one()
        assert row["status"] == ("ready" if defect == "wrong_status" else "failed")
        assert row["version"] == 3
        assert row["error_code"] == (None if defect == "wrong_status" else "FILE_SCAN_UNAVAILABLE")


@pytest.mark.parametrize(
    "kind",
    ["contact_import_validate", "contact_import_apply"],
)
@pytest.mark.parametrize("defect", ["wrong_pointer", "wrong_status"])
def test_contact_import_retry_rejects_invalid_pointer_and_status(
    db_engine,
    insert_job,
    job_retry_setup,
    kind,
    defect,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    caller_id = job_retry_setup["retry_operator"]["member_id"]
    source_id = str(uuid.uuid4())
    import_id = str(uuid.uuid4())
    pointer_job_id = source_id
    if defect == "wrong_pointer":
        pointer_job_id = str(uuid.uuid4())
        insert_job(
            db_engine,
            tenant_id=tenant_id,
            actor_id=owner_id,
            job_id=pointer_job_id,
            created_at=_now() - timedelta(minutes=1),
            kind="file_scan",
            status="failed",
            resource_type="file",
        )
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=source_id,
        created_at=_now(),
        kind=kind,
        status="failed",
        resource_type="contact_import",
        resource_id=import_id,
    )
    is_validation = kind == "contact_import_validate"
    _insert_contact_import(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        import_id=import_id,
        validation_job_id=pointer_job_id if is_validation else None,
        processing_job_id=None if is_validation else pointer_job_id,
        status="ready" if defect == "wrong_status" else "failed",
    )
    key = f"job-retry-{kind}-{defect}-0001"

    _assert_retry_conflict_without_child(
        db_engine,
        tenant_id=tenant_id,
        source_job_id=source_id,
        caller_id=caller_id,
        key=key,
    )
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT status,version,"
                "LOWER(HEX(validation_job_id)) validation_job_hex,"
                "LOWER(HEX(processing_job_id)) processing_job_hex "
                "FROM contact_imports WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": import_id},
        ).mappings().one()
    assert row["status"] == ("ready" if defect == "wrong_status" else "failed")
    assert row["version"] == 4
    assert row[
        "validation_job_hex" if is_validation else "processing_job_hex"
    ] == pointer_job_id.replace("-", "")


@pytest.mark.parametrize("defect", ["wrong_pointer", "result_file", "expired"])
def test_export_retry_rejects_invalid_pointer_result_and_expiry(
    db_engine,
    insert_job,
    job_retry_setup,
    defect,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    caller_id = job_retry_setup["retry_operator"]["member_id"]
    source_id = str(uuid.uuid4())
    export_id = str(uuid.uuid4())
    export_job_id = source_id
    result_file_id = None
    expires_at = _now() + timedelta(minutes=30)
    if defect == "wrong_pointer":
        export_job_id = str(uuid.uuid4())
        insert_job(
            db_engine,
            tenant_id=tenant_id,
            actor_id=owner_id,
            job_id=export_job_id,
            created_at=_now() - timedelta(minutes=1),
            kind="file_scan",
            status="failed",
            resource_type="file",
        )
    elif defect == "result_file":
        result_file_id = _insert_file(
            db_engine,
            tenant_id=tenant_id,
            owner_id=owner_id,
            status="ready",
        )
    else:
        expires_at = _now() - timedelta(seconds=1)
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=source_id,
        created_at=_now(),
        kind="export_generate",
        status="failed",
        resource_type="export",
        resource_id=export_id,
    )
    _insert_export(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        export_id=export_id,
        job_id=export_job_id,
        expires_at=expires_at,
        file_id=result_file_id,
    )

    _assert_retry_conflict_without_child(
        db_engine,
        tenant_id=tenant_id,
        source_job_id=source_id,
        caller_id=caller_id,
        key=f"job-retry-export-{defect}-0001",
    )
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT LOWER(HEX(job_id)) job_id_hex,version,"
                "LOWER(HEX(file_id)) file_id_hex,expires_at "
                "FROM export_jobs WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": export_id},
        ).mappings().one()
    assert row["job_id_hex"] == export_job_id.replace("-", "")
    assert row["version"] == 2
    assert row["file_id_hex"] == (
        result_file_id.replace("-", "") if result_file_id is not None else None
    )
    assert row["expires_at"] == expires_at


def test_keyword_scan_retry_rejects_wrong_job_pointer(
    db_engine,
    insert_job,
    job_retry_setup,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    caller_id = job_retry_setup["retry_operator"]["member_id"]
    source_id = str(uuid.uuid4())
    pointer_job_id = str(uuid.uuid4())
    scan_id = str(uuid.uuid4())
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=pointer_job_id,
        created_at=_now() - timedelta(minutes=1),
        kind="file_scan",
        status="failed",
        resource_type="file",
    )
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=source_id,
        created_at=_now(),
        kind="keyword_scan",
        status="failed",
        resource_type="keyword_scan",
        resource_id=scan_id,
    )
    _insert_keyword_scan(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        scan_id=scan_id,
        job_id=pointer_job_id,
    )

    _assert_retry_conflict_without_child(
        db_engine,
        tenant_id=tenant_id,
        source_job_id=source_id,
        caller_id=caller_id,
        key="job-retry-keyword-pointer-0001",
    )
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT LOWER(HEX(job_id)) job_id_hex,version,started_at,finished_at "
                "FROM keyword_scan_runs WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": scan_id},
        ).mappings().one()
    assert row["job_id_hex"] == pointer_job_id.replace("-", "")
    assert row["version"] == 3
    assert row["started_at"] is not None
    assert row["finished_at"] is not None


def test_retry_is_idempotent_and_rejects_key_reuse(
    db_engine,
    insert_job,
    job_retry_setup,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    caller_id = job_retry_setup["retry_operator"]["member_id"]
    file_id = _insert_file(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
    )
    source_id = "60000000-0000-4000-8000-000000000106"
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=source_id,
        created_at=_now(),
        kind="file_scan",
        status="failed",
        resource_type="file",
        resource_id=file_id,
    )
    first, created = _retry(
        tenant_id=tenant_id,
        source_job_id=source_id,
        caller_id=caller_id,
        key="job-retry-replay-0001",
    )
    replay, replayed = _retry(
        tenant_id=tenant_id,
        source_job_id=source_id,
        caller_id=caller_id,
        key="job-retry-replay-0001",
    )

    assert created is True
    assert replayed is False
    assert replay["id"] == first["id"]

    with pytest.raises(ServiceError) as stale:
        _retry(
            tenant_id=tenant_id,
            source_job_id=source_id,
            caller_id=caller_id,
            version=2,
            key="job-retry-replay-0001",
        )
    assert stale.value.code == STATE_CONFLICT

    with pytest.raises(ServiceError) as duplicate:
        _retry(
            tenant_id=tenant_id,
            source_job_id=source_id,
            caller_id=caller_id,
            key="job-retry-replay-0002",
        )
    assert duplicate.value.code == STATE_CONFLICT


def test_concurrent_same_key_replay_returns_one_child(
    db_engine,
    insert_job,
    job_retry_setup,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    caller_id = job_retry_setup["retry_operator"]["member_id"]
    file_id = _insert_file(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
    )
    source_id = "60000000-0000-4000-8000-000000000108"
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=source_id,
        created_at=_now(),
        kind="file_scan",
        status="failed",
        resource_type="file",
        resource_id=file_id,
    )
    barrier = threading.Barrier(2)

    def call_retry():
        barrier.wait(timeout=5)
        return _retry(
            tenant_id=tenant_id,
            source_job_id=source_id,
            caller_id=caller_id,
            key="job-retry-concurrent-0001",
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [
            future.result(timeout=10)
            for future in [pool.submit(call_retry), pool.submit(call_retry)]
        ]

    assert len({result[0]["id"] for result in results}) == 1
    assert sorted(result[1] for result in results) == [False, True]
    with db_engine.connect() as connection:
        child_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM job_runs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND retry_of_job_id=UNHEX(REPLACE(:source,'-',''))"
            ),
            {"tenant": tenant_id, "source": source_id},
        ).scalar_one()
    assert child_count == 1


def test_expired_retry_key_is_removed_and_cannot_create_another_child(
    db_engine,
    insert_job,
    job_retry_setup,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    caller_id = job_retry_setup["retry_operator"]["member_id"]
    file_id = _insert_file(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
    )
    source_id = "60000000-0000-4000-8000-000000000109"
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=source_id,
        created_at=_now(),
        kind="file_scan",
        status="failed",
        resource_type="file",
        resource_id=file_id,
    )
    first, created = _retry(
        tenant_id=tenant_id,
        source_job_id=source_id,
        caller_id=caller_id,
        key="job-retry-expired-0001",
    )
    assert created is True
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE idempotency_records SET expires_at=UTC_TIMESTAMP(6) - "
                "INTERVAL 1 SECOND "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND `key`='job-retry-expired-0001'"
            ),
            {"tenant": tenant_id},
        )

    with pytest.raises(ServiceError) as expired:
        _retry(
            tenant_id=tenant_id,
            source_job_id=source_id,
            caller_id=caller_id,
            key="job-retry-expired-0001",
        )
    assert expired.value.code == STATE_CONFLICT
    with db_engine.connect() as connection:
        records = connection.execute(
            text(
                "SELECT COUNT(*) FROM idempotency_records "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND `key`='job-retry-expired-0001'"
            ),
            {"tenant": tenant_id},
        ).scalar_one()
        children = connection.execute(
            text(
                "SELECT COUNT(*) FROM job_runs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND retry_of_job_id=UNHEX(REPLACE(:source,'-',''))"
            ),
            {"tenant": tenant_id, "source": source_id},
        ).scalar_one()
    assert records == 0
    assert children == 1


@pytest.mark.parametrize(
    ("status", "lease_until", "next_retry_at"),
    [
        ("pending", None, None),
        ("running", _now() + timedelta(minutes=1), None),
        ("retrying", None, _now() + timedelta(minutes=1)),
        ("succeeded", None, None),
        ("cancelled", None, None),
        ("failed", _now() + timedelta(minutes=1), None),
        ("failed", None, _now() + timedelta(minutes=1)),
    ],
)
def test_retry_source_state_gate(
    db_engine,
    insert_job,
    job_retry_setup,
    status,
    lease_until,
    next_retry_at,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    caller_id = job_retry_setup["retry_operator"]["member_id"]
    file_id = _insert_file(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
    )
    source_id = str(uuid.uuid4())
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=source_id,
        created_at=_now(),
        kind="file_scan",
        status=status,
        resource_type="file",
        resource_id=file_id,
        lease_until=lease_until,
        next_retry_at=next_retry_at,
    )

    with pytest.raises(ServiceError) as caught:
        _retry(
            tenant_id=tenant_id,
            source_job_id=source_id,
            caller_id=caller_id,
            key=f"job-retry-state-{uuid.uuid4().hex}",
        )
    assert caught.value.code == STATE_CONFLICT


@pytest.mark.parametrize(
    "kind",
    [
        "connection_check",
        "connection_revoke",
        "file_delete",
        "domain_verification",
        "password_reset_notice",
        "member_invitation",
    ],
)
def test_external_or_destructive_kinds_are_never_retried(
    db_engine,
    insert_job,
    job_retry_setup,
    kind,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    caller_id = job_retry_setup["retry_operator"]["member_id"]
    source_id = str(uuid.uuid4())
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=source_id,
        created_at=_now(),
        kind=kind,
        status="failed",
        resource_type="unsupported",
    )

    with pytest.raises(ServiceError) as caught:
        _retry(
            tenant_id=tenant_id,
            source_job_id=source_id,
            caller_id=caller_id,
            key=f"job-retry-unsupported-{uuid.uuid4().hex}",
        )
    assert caught.value.code == STATE_CONFLICT


def test_retry_rejects_revoked_original_permission_and_unknown_source(
    db_engine,
    insert_job,
    job_retry_setup,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    caller_id = job_retry_setup["retry_operator"]["member_id"]
    file_id = _insert_file(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
    )
    source_id = "60000000-0000-4000-8000-000000000107"
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=source_id,
        created_at=_now(),
        kind="file_scan",
        status="failed",
        resource_type="file",
        resource_id=file_id,
    )
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "DELETE rp FROM role_permissions rp "
                "JOIN member_roles mr "
                "ON mr.tenant_id=rp.tenant_id AND mr.role_id=rp.role_id "
                "WHERE mr.tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND mr.membership_id=UNHEX(REPLACE(:owner,'-','')) "
                "AND rp.permission_code='files.write'"
            ),
            {"tenant": tenant_id, "owner": owner_id},
        )

    with pytest.raises(ServiceError) as revoked:
        _retry(
            tenant_id=tenant_id,
            source_job_id=source_id,
            caller_id=caller_id,
            key="job-retry-revoked-0001",
        )
    assert revoked.value.code == STATE_CONFLICT

    with pytest.raises(ServiceError) as missing:
        _retry(
            tenant_id=tenant_id,
            source_job_id=str(uuid.uuid4()),
            caller_id=caller_id,
            key="job-retry-missing-0001",
        )
    assert missing.value.code == RESOURCE_NOT_FOUND


def test_retry_rejects_inactive_original_initiator(
    db_engine,
    insert_job,
    job_retry_setup,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    caller_id = job_retry_setup["retry_operator"]["member_id"]
    file_id = _insert_file(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
    )
    source_id = str(uuid.uuid4())
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=source_id,
        created_at=_now(),
        kind="file_scan",
        status="failed",
        resource_type="file",
        resource_id=file_id,
    )
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE memberships SET status='disabled' "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:owner,'-',''))"
            ),
            {"tenant": tenant_id, "owner": owner_id},
        )

    _assert_retry_conflict_without_child(
        db_engine,
        tenant_id=tenant_id,
        source_job_id=source_id,
        caller_id=caller_id,
        key="job-retry-inactive-owner-0001",
    )
    with db_engine.connect() as connection:
        file_row = connection.execute(
            text(
                "SELECT status,version,error_code FROM files "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": file_id},
        ).mappings().one()
    assert file_row == {
        "status": "failed",
        "version": 3,
        "error_code": "FILE_SCAN_UNAVAILABLE",
    }


def test_audit_failure_rolls_back_child_and_resource_reset(
    db_engine,
    insert_job,
    job_retry_setup,
    monkeypatch,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    caller_id = job_retry_setup["retry_operator"]["member_id"]
    file_id = _insert_file(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
    )
    source_id = str(uuid.uuid4())
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=source_id,
        created_at=_now(),
        kind="file_scan",
        status="failed",
        resource_type="file",
        resource_id=file_id,
    )

    def fail_audit(*args, **kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(audit_module, "record_tenant_audit", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        _retry(
            tenant_id=tenant_id,
            source_job_id=source_id,
            caller_id=caller_id,
            key="job-retry-audit-failure-0001",
        )

    with db_engine.connect() as connection:
        child_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM job_runs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND retry_of_job_id=UNHEX(REPLACE(:source,'-',''))"
            ),
            {"tenant": tenant_id, "source": source_id},
        ).scalar_one()
        idempotency_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM idempotency_records "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND operation='job.retry' "
                "AND `key`='job-retry-audit-failure-0001'"
            ),
            {"tenant": tenant_id},
        ).scalar_one()
        audit_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM audit_logs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": tenant_id},
        ).scalar_one()
        file_row = connection.execute(
            text(
                "SELECT status,version,error_code FROM files "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": file_id},
        ).mappings().one()
    assert child_count == 0
    assert idempotency_count == 0
    assert audit_count == 0
    assert file_row == {
        "status": "failed",
        "version": 3,
        "error_code": "FILE_SCAN_UNAVAILABLE",
    }
