"""F20.02-A deletion command validation and idempotency."""

import hashlib
import uuid
from datetime import timedelta

from sqlalchemy import text

from app import db
from app.modules.contact_imports.models import ContactImport
from app.modules.exports.models import ExportJob
from app.modules.files.models import FileRecord
from app.modules.identity.models import JobRun
from app.modules.identity.services.common import now
from tests.integration.files.conftest import ORIGIN


def _headers(
    actor: dict,
    key: str | None,
    *,
    version: int = 1,
) -> dict[str, str]:
    headers = {
        **ORIGIN,
        "X-CSRF-Token": actor["csrf"],
        "If-Match": f'"{version}"',
    }
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


def _delete(
    client,
    actor: dict,
    file_id: str,
    *,
    key: str | None,
    version: int = 1,
):
    return client.delete(
        f"/api/v1/files/{file_id}",
        headers=_headers(actor, key, version=version),
    )


def _seed_import_reference(file_setup, file_id: str) -> str:
    timestamp = now()
    import_id = str(uuid.uuid4())
    with db.session() as session:
        session.add(
            ContactImport(
                tenant_id=file_setup["tenant"]["id"],
                id=import_id,
                source_kind="csv",
                file_id=file_id,
                mapping={"phone": "phone"},
                source_hash=hashlib.sha256(b"source").hexdigest(),
                config_hash=hashlib.sha256(b"config").hexdigest(),
                default_region="CN",
                status="ready",
                counts={
                    "total": 1,
                    "valid": 1,
                    "error": 0,
                    "duplicate": 0,
                    "conflict": 0,
                },
                validation_job_id=None,
                processing_job_id=None,
                initiator_member_id=file_setup["actors"]["admin"]["member_id"],
                confirmed_by=None,
                created_at=timestamp,
                updated_at=timestamp,
                version=1,
            )
        )
        session.commit()
    return import_id


def _seed_export_reference(file_setup, file_id: str) -> str:
    timestamp = now()
    export_id = str(uuid.uuid4())
    with db.session() as session:
        job = JobRun(
            tenant_id=file_setup["tenant"]["id"],
            kind="export_generate",
            resource_type="export",
            resource_id=export_id,
            initiator_type="member",
            initiator_id=file_setup["actors"]["admin"]["member_id"],
            expected_resource_version=1,
            status="succeeded",
            processed=1,
            succeeded=1,
            failed=0,
            attempt=1,
            created_at=timestamp,
            updated_at=timestamp,
            version=2,
        )
        session.add(job)
        session.flush()
        session.add(
            ExportJob(
                tenant_id=file_setup["tenant"]["id"],
                id=export_id,
                job_id=job.id,
                dataset="contacts",
                requested_by=file_setup["actors"]["admin"]["member_id"],
                filters={},
                fields=["contact_id"],
                file_id=file_id,
                expires_at=timestamp + timedelta(hours=24),
                created_at=timestamp,
                updated_at=timestamp,
                version=2,
            )
        )
        session.commit()
    return export_id


def _file_row(file_setup, file_id: str) -> dict:
    with file_setup["db_engine"].connect() as connection:
        return dict(
            connection.execute(
                text(
                    "SELECT status,version,storage_key FROM files "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {
                    "tenant": file_setup["tenant"]["id"],
                    "id": file_id,
                },
            ).mappings().one()
        )


def test_delete_rejects_references_busy_states_and_missing_preconditions(
    client,
    file_setup,
    ready_file_factory,
):
    import_file_id = ready_file_factory()
    export_file_id = ready_file_factory(purpose="export")
    scanning_file_id = ready_file_factory(status="scanning")
    _seed_import_reference(file_setup, import_file_id)
    _seed_export_reference(file_setup, export_file_id)
    admin = file_setup["switch"]("admin")

    imported = _delete(
        client,
        admin,
        import_file_id,
        key="delete-import-reference-0001",
    )
    exported = _delete(
        client,
        admin,
        export_file_id,
        key="delete-export-reference-0001",
    )
    scanning = _delete(
        client,
        admin,
        scanning_file_id,
        key="delete-scanning-file-0001",
    )
    assert imported.status_code == exported.status_code == 409
    assert imported.json()["error"]["code"] == "RESOURCE_IN_USE"
    assert exported.json()["error"]["code"] == "RESOURCE_IN_USE"
    assert scanning.status_code == 409
    assert scanning.json()["error"]["code"] == "FILE_STATE_CONFLICT"

    ready_id = ready_file_factory()
    missing_idempotency = client.delete(
        f"/api/v1/files/{ready_id}",
        headers={
            **ORIGIN,
            "X-CSRF-Token": admin["csrf"],
            "If-Match": '"1"',
        },
    )
    assert missing_idempotency.status_code == 400

    missing_match = client.delete(
        f"/api/v1/files/{ready_id}",
        headers={
            **ORIGIN,
            "X-CSRF-Token": admin["csrf"],
            "Idempotency-Key": "delete-missing-if-match",
        },
    )
    assert missing_match.status_code in {400, 428}

    reader = file_setup["switch"]("reader")
    denied = _delete(client, reader, ready_id, key="delete-reader-0001")
    assert denied.status_code == 403


def test_unreferenced_files_create_idempotent_delete_job(
    client,
    file_setup,
    ready_file_factory,
):
    admin = file_setup["switch"]("admin")
    ready_id = ready_file_factory()
    rejected_id = ready_file_factory(status="rejected")
    failed_id = ready_file_factory(status="failed")

    for file_id, key in (
        (ready_id, "delete-ready-file-0001"),
        (rejected_id, "delete-rejected-file-0001"),
        (failed_id, "delete-failed-file-0001"),
    ):
        response = _delete(client, admin, file_id, key=key)
        assert response.status_code == 202, response.text
        body = response.json()["data"]
        assert body["kind"] == "file_delete"
        assert body["status"] == "pending"
        assert body["resource"] == {
            "type": "file",
            "id": file_id,
            "url": f"/api/v1/files/{file_id}",
        }
        assert _file_row(file_setup, file_id)["status"] != "deleted"

    first = _delete(client, admin, ready_id, key="delete-replay-file-0001")
    replay = _delete(client, admin, ready_id, key="delete-replay-file-0001")
    assert first.status_code == replay.status_code == 202
    assert first.json()["data"]["id"] == replay.json()["data"]["id"]

    other = file_setup["switch"]("other")
    hidden = _delete(client, other, ready_id, key="delete-other-tenant-0001")
    assert hidden.status_code == 404


def test_failed_delete_job_is_replaced_by_a_new_request(
    client,
    file_setup,
    ready_file_factory,
):
    admin = file_setup["switch"]("admin")
    file_id = ready_file_factory()
    timestamp = now()
    with db.session() as session:
        failed_job = JobRun(
            tenant_id=file_setup["tenant"]["id"],
            kind="file_delete",
            resource_type="file",
            resource_id=file_id,
            initiator_type="member",
            initiator_id=admin["member_id"],
            expected_resource_version=1,
            status="failed",
            processed=0,
            succeeded=0,
            failed=1,
            error_code="FILE_DELETE_FAILED",
            attempt=1,
            created_at=timestamp,
            updated_at=timestamp,
            version=2,
        )
        session.add(failed_job)
        session.commit()
        failed_job_id = failed_job.id

    response = _delete(
        client,
        admin,
        file_id,
        key="delete-after-failed-job-0001",
    )
    assert response.status_code == 202, response.text
    body = response.json()["data"]
    assert body["id"] != failed_job_id
    assert body["status"] == "pending"


def test_delete_idempotency_key_rejects_changed_file_or_version(
    client,
    file_setup,
    ready_file_factory,
):
    admin = file_setup["switch"]("admin")
    first_file_id = ready_file_factory()
    second_file_id = ready_file_factory()
    key = "delete-changed-intent-0001"

    accepted = _delete(client, admin, first_file_id, key=key)
    assert accepted.status_code == 202, accepted.text

    changed_file = _delete(client, admin, second_file_id, key=key)
    assert changed_file.status_code == 409
    assert changed_file.json()["error"]["code"] == "STATE_CONFLICT"

    with db.session() as session:
        row = session.get(
            FileRecord,
            (file_setup["tenant"]["id"], first_file_id),
        )
        assert row is not None
        row.version += 1
        session.commit()
    changed_version = _delete(
        client,
        admin,
        first_file_id,
        key=key,
        version=2,
    )
    assert changed_version.status_code == 409
    assert changed_version.json()["error"]["code"] == "STATE_CONFLICT"


def test_delete_file_without_if_match_is_428(client, file_setup, ready_file_factory):
    """DELETE /files/{id} 缺 If-Match → 428 PRECONDITION_REQUIRED；带正确版本 → 202。

    同一文件里已有断言写的是 `status_code in {400, 428}`，它既不锁 428，
    也不看 error.code；这条严格版专门补那两处。
    """

    admin = file_setup["switch"]("admin")
    ready_id = ready_file_factory()

    missing = client.delete(
        f"/api/v1/files/{ready_id}",
        headers={
            **ORIGIN,
            "X-CSRF-Token": admin["csrf"],
            "Idempotency-Key": "delete-strict-428-0001",
        },
    )
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    accepted = _delete(client, admin, ready_id, key="delete-strict-428-0002")
    assert accepted.status_code != 428, accepted.text
    assert accepted.status_code == 202, accepted.text
