"""F21.02-D worker checkpoints and cancellation race handling."""

import hashlib
import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import text

from app.core.config import Settings
from app.modules.files.scanner import ScanResult
from app.modules.identity.services import job_cancel as job_cancel_svc


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _insert_job(
    db_engine,
    *,
    tenant_id: str,
    owner_id: str,
    job_id: str,
    kind: str,
    status: str,
    resource_type: str,
    resource_id: str,
    lease_until: datetime | None,
    lease_generation: int = 0,
    cancel_requested: bool = False,
    version: int = 1,
) -> None:
    current = _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO job_runs "
                "(tenant_id,id,created_at,updated_at,version,kind,resource_type,"
                "resource_id,initiator_type,initiator_id,expected_resource_version,"
                "result_resource_type,result_resource_id,processed,succeeded,failed,"
                "status,attempt,lease_until,lease_generation,next_retry_at,error_code,"
                "cancel_requested_at,cancel_requested_by) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,:version,:kind,:resource_type,"
                "UNHEX(REPLACE(:resource,'-','')),'member',"
                "UNHEX(REPLACE(:owner,'-','')),1,NULL,NULL,0,0,0,"
                ":status,1,:lease_until,:generation,NULL,NULL,"
                ":requested_at,UNHEX(REPLACE(:requested_by,'-','')))"
            ),
            {
                "tenant": tenant_id,
                "id": job_id,
                "now": current,
                "version": version,
                "kind": kind,
                "resource_type": resource_type,
                "resource": resource_id,
                "owner": owner_id,
                "status": status,
                "lease_until": lease_until,
                "generation": lease_generation,
                "requested_at": current if cancel_requested else None,
                "requested_by": owner_id if cancel_requested else None,
            },
        )


def _insert_file(
    db_engine,
    *,
    tenant_id: str,
    owner_id: str,
    file_id: str,
    storage_key: str,
    content: bytes,
    status: str,
) -> None:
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
                "'cancel.csv','text/csv','text/csv',:size,:sha,:status,NULL,:upload_expiry,"
                ":now,NULL,NULL,NULL,NULL,UNHEX(REPLACE(:owner,'-','')))"
            ),
            {
                "tenant": tenant_id,
                "id": file_id,
                "now": current,
                "key": storage_key,
                "size": len(content),
                "sha": hashlib.sha256(content).hexdigest(),
                "status": status,
                "upload_expiry": current + timedelta(days=1),
                "owner": owner_id,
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
                "counts": '{"total":0,"valid":0,"error":0,"duplicate":0,"conflict":0}',
                "validation_job": job_id if is_validation else None,
                "processing_job": None if is_validation else job_id,
                "owner": owner_id,
            },
        )


def _insert_import_row(
    db_engine,
    *,
    tenant_id: str,
    import_id: str,
) -> str:
    row_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO contact_import_rows "
                "(tenant_id,id,created_at,updated_at,version,import_id,`row_number`,"
                "normalized_contact_ref,phone_ciphertext,display_name,variables,"
                "disposition,selected,error_codes,contact_id) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:import_id,'-','')),1,'+8613800138000',"
                "'ciphertext','Alice','{}','valid',1,'[]',NULL)"
            ),
            {
                "tenant": tenant_id,
                "id": row_id,
                "import_id": import_id,
                "now": _now(),
            },
        )
    return row_id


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
                "'range',:from_at,:to_at,'{}',:started,NULL,NULL)"
            ),
            {
                "tenant": tenant_id,
                "id": scan_id,
                "now": current,
                "job": job_id,
                "owner": owner_id,
                "from_at": current - timedelta(hours=1),
                "to_at": current,
                "started": current - timedelta(minutes=1),
            },
        )


def test_expired_file_cancel_request_finalizes_without_claiming(
    db_engine,
    job_retry_setup,
    tmp_path,
):
    from app.modules.files.service import _claim_next_file_scan_job

    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    file_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    storage_key = f"tenants/{tenant_id}/quarantine/{file_id}"
    content = b"name,phone\nAlice,+8613800138000\n"
    path = Path(tmp_path) / storage_key
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    _insert_file(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        file_id=file_id,
        storage_key=storage_key,
        content=content,
        status="scanning",
    )
    _insert_job(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind="file_scan",
        status="running",
        resource_type="file",
        resource_id=file_id,
        lease_until=_now() - timedelta(seconds=1),
        lease_generation=1,
        cancel_requested=True,
    )

    assert _claim_next_file_scan_job() is None

    with db_engine.connect() as connection:
        job = connection.execute(
            text(
                "SELECT status,error_code,lease_until,next_retry_at "
                "FROM job_runs WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": job_id},
        ).one()
        file_row = connection.execute(
            text(
                "SELECT status,error_code FROM files "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": file_id},
        ).one()
    assert tuple(job) == ("cancelled", "JOB_CANCELLED", None, None)
    assert tuple(file_row) == ("failed", "FILE_SCAN_CANCELLED")


@pytest.mark.parametrize(
    "kind",
    ["contact_import_validate", "contact_import_apply"],
)
def test_expired_contact_cancel_request_finalizes_without_claiming(
    db_engine,
    job_retry_setup,
    kind,
):
    from app.modules.contact_imports.service import (
        _claim_next_apply_job,
        _claim_next_validation_job,
    )

    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    import_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    _insert_job(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind=kind,
        status="running",
        resource_type="contact_import",
        resource_id=import_id,
        lease_until=_now() - timedelta(seconds=1),
        lease_generation=1,
        cancel_requested=True,
    )
    _insert_contact_import(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        import_id=import_id,
        job_id=job_id,
        kind=kind,
    )

    claim = (
        _claim_next_validation_job()
        if kind.endswith("validate")
        else _claim_next_apply_job()
    )
    assert claim is None

    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT status,version FROM contact_imports "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": import_id},
        ).one()
        job = connection.execute(
            text(
                "SELECT status,error_code FROM job_runs "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": job_id},
        ).one()
    assert tuple(row) == ("cancelled", 5)
    assert tuple(job) == ("cancelled", "JOB_CANCELLED")


def test_expired_export_cancel_request_finalizes_without_claiming(
    db_engine,
    job_retry_setup,
):
    from app.modules.exports.service import _claim_next_export_job

    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    export_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    _insert_job(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind="export_generate",
        status="running",
        resource_type="export",
        resource_id=export_id,
        lease_until=_now() - timedelta(seconds=1),
        lease_generation=1,
        cancel_requested=True,
    )
    _insert_export(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        export_id=export_id,
        job_id=job_id,
    )

    assert _claim_next_export_job() is None

    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT version,file_id FROM export_jobs "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": export_id},
        ).one()
        job = connection.execute(
            text(
                "SELECT status,error_code FROM job_runs "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": job_id},
        ).one()
    assert tuple(row) == (3, None)
    assert tuple(job) == ("cancelled", "JOB_CANCELLED")


def test_expired_keyword_cancel_request_finalizes_without_claiming(
    db_engine,
    job_retry_setup,
):
    from app.modules.keywords.service import _claim_keyword_scan

    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    scan_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    _insert_job(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind="keyword_scan",
        status="running",
        resource_type="keyword_scan",
        resource_id=scan_id,
        lease_until=_now() - timedelta(seconds=1),
        lease_generation=1,
        cancel_requested=True,
    )
    _insert_keyword_scan(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        scan_id=scan_id,
        job_id=job_id,
    )

    assert _claim_keyword_scan() is None

    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT version,finished_at,last_success_watermark "
                "FROM keyword_scan_runs WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": scan_id},
        ).one()
        job = connection.execute(
            text(
                "SELECT status,error_code FROM job_runs "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": job_id},
        ).one()
    assert row[0] == 4
    assert row[1] is not None
    assert row[2] is None
    assert tuple(job) == ("cancelled", "JOB_CANCELLED")


class _BlockingScanner:
    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()

    def scan(self, stream):
        self.started.set()
        assert self.release.wait(timeout=5)
        return ScanResult(status="clean", error_code=None, engine="blocking")


def test_file_scanner_cancel_request_wins_after_scan(
    db_engine,
    job_retry_setup,
    tmp_path,
):
    from app.modules.files.service import process_file_scan_job

    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    actor_id = job_retry_setup["retry_operator"]["member_id"]
    file_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    storage_key = f"tenants/{tenant_id}/quarantine/{file_id}"
    content = b"name,phone\nAlice,+8613800138000\n"
    path = Path(tmp_path) / storage_key
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    _insert_file(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        file_id=file_id,
        storage_key=storage_key,
        content=content,
        status="scanning",
    )
    _insert_job(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind="file_scan",
        status="running",
        resource_type="file",
        resource_id=file_id,
        lease_until=_now() + timedelta(minutes=2),
        lease_generation=1,
    )
    scanner = _BlockingScanner()
    settings = Settings(
        app_env="test",
        files_private_dir=str(tmp_path),
    )

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(
            process_file_scan_job,
            tenant_id,
            file_id,
            job_id,
            1,
            settings=settings,
            scanner=scanner,
        )
        assert scanner.started.wait(timeout=5)
        job, accepted = job_cancel_svc.cancel_job(
            tenant_id,
            job_id,
            actor_id=actor_id,
            expected_version=1,
        )
        assert accepted is True
        assert job["cancel_requested_at"] is not None
        scanner.release.set()
        assert future.result(timeout=10) is True

    with db_engine.connect() as connection:
        file_row = connection.execute(
            text(
                "SELECT status,error_code FROM files "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": file_id},
        ).one()
        job_row = connection.execute(
            text(
                "SELECT status,error_code FROM job_runs "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": job_id},
        ).one()
    assert tuple(file_row) == ("failed", "FILE_SCAN_CANCELLED")
    assert tuple(job_row) == ("cancelled", "JOB_CANCELLED")


@pytest.mark.parametrize(
    ("kind", "function_name"),
    [
        ("contact_import_validate", "process_validation_job"),
        ("contact_import_apply", "process_apply_job"),
    ],
)
def test_contact_worker_stops_before_rows_for_cancel_request(
    db_engine,
    job_retry_setup,
    kind,
    function_name,
):
    from app.modules.contact_imports import service as import_service

    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    import_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    _insert_job(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind=kind,
        status="running",
        resource_type="contact_import",
        resource_id=import_id,
        lease_until=_now() + timedelta(minutes=2),
        lease_generation=1,
        cancel_requested=True,
    )
    _insert_contact_import(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        import_id=import_id,
        job_id=job_id,
        kind=kind,
    )
    process = getattr(import_service, function_name)

    assert process(tenant_id, import_id, job_id, 1) is True
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT status FROM contact_imports "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": import_id},
        ).scalar_one()
        contacts = connection.execute(
            text(
                "SELECT COUNT(*) FROM contacts "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": tenant_id},
        ).scalar_one()
    assert row == "cancelled"
    assert contacts == 0


def test_export_worker_stops_before_generation_for_cancel_request(
    db_engine,
    job_retry_setup,
    tmp_path,
):
    from app.modules.exports.service import process_export_job

    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    export_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    _insert_job(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind="export_generate",
        status="running",
        resource_type="export",
        resource_id=export_id,
        lease_until=_now() + timedelta(minutes=2),
        lease_generation=1,
        cancel_requested=True,
    )
    _insert_export(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        export_id=export_id,
        job_id=job_id,
    )

    assert process_export_job(
        tenant_id,
        export_id,
        job_id,
        1,
        settings=Settings(app_env="test", files_private_dir=str(tmp_path)),
    )
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT file_id FROM export_jobs "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": export_id},
        ).scalar_one()
    assert row is None


def test_keyword_worker_finishes_cancelled_before_next_hit(
    db_engine,
    job_retry_setup,
):
    from app.modules.keywords.service import _renew_keyword_scan_lease

    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    scan_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    _insert_job(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind="keyword_scan",
        status="running",
        resource_type="keyword_scan",
        resource_id=scan_id,
        lease_until=_now() + timedelta(minutes=2),
        lease_generation=1,
        cancel_requested=True,
    )
    _insert_keyword_scan(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        scan_id=scan_id,
        job_id=job_id,
    )

    with db_engine.connect() as connection:
        assert not connection.in_transaction()
    from app import db

    with db.session() as session:
        assert not _renew_keyword_scan_lease(
            session,
            tenant_id=tenant_id,
            job_id=job_id,
            lease_generation=1,
        )
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT last_success_watermark FROM keyword_scan_runs "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": scan_id},
        ).scalar_one()
    assert row is None


def test_validation_worker_observes_cancel_before_final_commit(
    db_engine,
    job_retry_setup,
    monkeypatch,
):
    from app.modules.contact_imports import service as import_service

    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    actor_id = job_retry_setup["retry_operator"]["member_id"]
    import_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    _insert_job(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind="contact_import_validate",
        status="running",
        resource_type="contact_import",
        resource_id=import_id,
        lease_until=_now() + timedelta(minutes=2),
        lease_generation=1,
    )
    _insert_contact_import(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        import_id=import_id,
        job_id=job_id,
        kind="contact_import_validate",
    )
    entered = threading.Event()
    release = threading.Event()

    def blocking_validate(rows, *, current):
        entered.set()
        assert release.wait(timeout=5)
        return {"total": len(rows), "valid": len(rows), "error": 0, "duplicate": 0, "conflict": 0}

    monkeypatch.setattr(import_service, "_validate_rows", blocking_validate)
    with ThreadPoolExecutor(max_workers=2) as pool:
        worker = pool.submit(
            import_service.process_validation_job,
            tenant_id,
            import_id,
            job_id,
            1,
        )
        assert entered.wait(timeout=5)
        cancel = pool.submit(
            job_cancel_svc.cancel_job,
            tenant_id,
            job_id,
            actor_id=actor_id,
            expected_version=1,
        )
        _, accepted = cancel.result(timeout=5)
        assert accepted is True
        release.set()
        assert worker.result(timeout=10) is True

    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT status FROM contact_imports "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": import_id},
        ).scalar_one()
    assert row == "cancelled"


def test_apply_worker_rolls_back_uncommitted_contacts_on_cancel(
    db_engine,
    job_retry_setup,
    monkeypatch,
):
    from app.modules.contact_imports import service as import_service

    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    actor_id = job_retry_setup["retry_operator"]["member_id"]
    import_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    _insert_job(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind="contact_import_apply",
        status="running",
        resource_type="contact_import",
        resource_id=import_id,
        lease_until=_now() + timedelta(minutes=2),
        lease_generation=1,
    )
    _insert_contact_import(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        import_id=import_id,
        job_id=job_id,
        kind="contact_import_apply",
    )
    _insert_import_row(
        db_engine,
        tenant_id=tenant_id,
        import_id=import_id,
    )
    entered = threading.Event()
    release = threading.Event()

    def blocking_decrypt(*args, **kwargs):
        entered.set()
        assert release.wait(timeout=5)
        return "+8613800138000"

    monkeypatch.setattr(import_service, "decrypt_import_phone", blocking_decrypt)
    with ThreadPoolExecutor(max_workers=2) as pool:
        worker = pool.submit(
            import_service.process_apply_job,
            tenant_id,
            import_id,
            job_id,
            1,
            settings=Settings(app_env="test"),
        )
        assert entered.wait(timeout=5)
        cancel = pool.submit(
            job_cancel_svc.cancel_job,
            tenant_id,
            job_id,
            actor_id=actor_id,
            expected_version=1,
        )
        _, accepted = cancel.result(timeout=5)
        assert accepted is True
        release.set()
        assert worker.result(timeout=10) is True

    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT status FROM contact_imports "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": import_id},
        ).scalar_one()
        contacts = connection.execute(
            text(
                "SELECT COUNT(*) FROM contacts "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": tenant_id},
        ).scalar_one()
    assert row == "cancelled"
    assert contacts == 0


@pytest.mark.parametrize(
    "kind",
    [
        "file_scan",
        "contact_import_validate",
        "contact_import_apply",
        "export_generate",
        "keyword_scan",
    ],
)
def test_two_workers_claim_each_local_job_once(
    db_engine,
    job_retry_setup,
    kind,
):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    resource_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    expired = _now() - timedelta(seconds=1)
    resource_type = {
        "file_scan": "file",
        "contact_import_validate": "contact_import",
        "contact_import_apply": "contact_import",
        "export_generate": "export",
        "keyword_scan": "keyword_scan",
    }[kind]
    _insert_job(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind=kind,
        status="running",
        resource_type=resource_type,
        resource_id=resource_id,
        lease_until=expired,
        lease_generation=1,
    )

    if kind == "file_scan":
        from app.modules.files.service import _claim_next_file_scan_job

        _insert_file(
            db_engine,
            tenant_id=tenant_id,
            owner_id=owner_id,
            file_id=resource_id,
            storage_key=f"recovery/{job_id}.csv",
            content=b"name,phone\nAlice,+8613800138000\n",
            status="scanning",
        )
        claim_function = _claim_next_file_scan_job
    elif kind.startswith("contact_import_"):
        from app.modules.contact_imports.service import (
            _claim_next_apply_job,
            _claim_next_validation_job,
        )

        _insert_contact_import(
            db_engine,
            tenant_id=tenant_id,
            owner_id=owner_id,
            import_id=resource_id,
            job_id=job_id,
            kind=kind,
        )
        claim_function = (
            _claim_next_validation_job
            if kind.endswith("validate")
            else _claim_next_apply_job
        )
    elif kind == "export_generate":
        from app.modules.exports.service import _claim_next_export_job

        _insert_export(
            db_engine,
            tenant_id=tenant_id,
            owner_id=owner_id,
            export_id=resource_id,
            job_id=job_id,
        )
        claim_function = _claim_next_export_job
    else:
        from app.modules.keywords.service import _claim_keyword_scan

        _insert_keyword_scan(
            db_engine,
            tenant_id=tenant_id,
            owner_id=owner_id,
            scan_id=resource_id,
            job_id=job_id,
        )
        claim_function = _claim_keyword_scan

    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(lambda _: claim_function(), range(2)))

    assert sum(claim is not None for claim in claims) == 1, claims
    winning_generation = next(
        claim[-2] if kind == "keyword_scan" else claim[-1]
        for claim in claims
        if claim is not None
    )
    assert winning_generation == 2
    with db_engine.connect() as connection:
        job = connection.execute(
            text(
                "SELECT status,attempt,lease_generation,lease_until "
                "FROM job_runs WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": job_id},
        ).one()
    assert tuple(job[:3]) == ("running", 2, 2)
    assert job.lease_until > _now()


@pytest.mark.parametrize(
    "kind",
    [
        "contact_import_validate",
        "contact_import_apply",
        "export_generate",
    ],
)
def test_stale_generation_cannot_commit_import_or_export_job(
    db_engine,
    job_retry_setup,
    tmp_path,
    kind,
):
    from app.modules.contact_imports.service import (
        _claim_next_apply_job,
        _claim_next_validation_job,
        process_apply_job,
        process_validation_job,
    )
    from app.modules.exports.service import (
        _claim_next_export_job,
        process_export_job,
    )

    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    resource_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    resource_type = (
        "contact_import"
        if kind.startswith("contact_import_")
        else "export"
    )
    _insert_job(
        db_engine,
        tenant_id=tenant_id,
        owner_id=owner_id,
        job_id=job_id,
        kind=kind,
        status="running",
        resource_type=resource_type,
        resource_id=resource_id,
        lease_until=_now() - timedelta(seconds=1),
        lease_generation=1,
    )

    if kind.startswith("contact_import_"):
        _insert_contact_import(
            db_engine,
            tenant_id=tenant_id,
            owner_id=owner_id,
            import_id=resource_id,
            job_id=job_id,
            kind=kind,
        )
        claim_function = (
            _claim_next_validation_job
            if kind.endswith("validate")
            else _claim_next_apply_job
        )
    else:
        _insert_export(
            db_engine,
            tenant_id=tenant_id,
            owner_id=owner_id,
            export_id=resource_id,
            job_id=job_id,
        )
        claim_function = _claim_next_export_job
    claim = claim_function()
    assert claim is not None
    claimed_tenant, claimed_resource, claimed_job, stale_generation = claim
    assert claimed_tenant == tenant_id
    assert claimed_resource == resource_id
    assert claimed_job == job_id

    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs "
                "SET lease_generation=lease_generation+1,lease_until=:future "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": job_id, "future": _now() + timedelta(minutes=2)},
        )

    if kind == "contact_import_validate":
        processed = process_validation_job(
            tenant_id,
            resource_id,
            job_id,
            stale_generation,
        )
    elif kind == "contact_import_apply":
        processed = process_apply_job(
            tenant_id,
            resource_id,
            job_id,
            stale_generation,
            settings=Settings(app_env="test"),
        )
    else:
        processed = process_export_job(
            tenant_id,
            resource_id,
            job_id,
            stale_generation,
            settings=Settings(
                app_env="test",
                files_private_dir=str(tmp_path),
            ),
        )

    assert processed is False
    with db_engine.connect() as connection:
        job = connection.execute(
            text(
                "SELECT status,attempt,lease_generation "
                "FROM job_runs WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": job_id},
        ).one()
        if kind.startswith("contact_import_"):
            resource = connection.execute(
                text(
                    "SELECT status FROM contact_imports "
                    "WHERE id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"id": resource_id},
            ).scalar_one()
        else:
            resource = connection.execute(
                text(
                    "SELECT file_id FROM export_jobs "
                    "WHERE id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"id": resource_id},
            ).scalar_one()
    assert tuple(job) == ("running", 2, 3)
    assert resource == (
        "validating"
        if kind == "contact_import_validate"
        else "processing"
        if kind == "contact_import_apply"
        else None
    )
