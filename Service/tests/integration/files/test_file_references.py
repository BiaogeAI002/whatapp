"""F20.02-A file reference projections are safe and tenant scoped."""

import hashlib
import uuid
from datetime import timedelta

from app import db
from app.modules.contact_imports.models import ContactImport
from app.modules.exports.models import ExportJob
from app.modules.files.models import FileRecord
from app.modules.identity.models import JobRun
from app.modules.identity.services.common import now
from tests.integration.files.conftest import ORIGIN


def _seed_file(
    file_setup,
    *,
    purpose: str,
    filename: str,
) -> str:
    timestamp = now()
    file_id = str(uuid.uuid4())
    with db.session() as session:
        session.add(
            FileRecord(
                tenant_id=file_setup["tenant"]["id"],
                id=file_id,
                purpose=purpose,
                storage_key=f"tenants/{file_setup['tenant']['id']}/{file_id}",
                filename=filename,
                declared_mime="text/csv",
                detected_mime="text/csv",
                size_bytes=32,
                sha256=hashlib.sha256(file_id.encode()).hexdigest(),
                status="ready",
                upload_token_hash=None,
                upload_expires_at=(
                    timestamp if purpose == "contact_import" else None
                ),
                uploaded_at=timestamp,
                expires_at=(
                    timestamp + timedelta(hours=24)
                    if purpose == "export"
                    else None
                ),
                scan_engine="test",
                scan_checked_at=timestamp,
                error_code=None,
                created_by=file_setup["actors"]["admin"]["member_id"],
                created_at=timestamp,
                updated_at=timestamp,
                version=1,
            )
        )
        session.commit()
    return file_id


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
                filters={"tag": "vip"},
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


def test_file_views_expose_whitelisted_references_only(client, file_setup):
    admin = file_setup["switch"]("admin")
    unreferenced_id = _seed_file(
        file_setup,
        purpose="contact_import",
        filename="unreferenced.csv",
    )
    imported_id = _seed_file(
        file_setup,
        purpose="contact_import",
        filename="imported.csv",
    )
    exported_id = _seed_file(
        file_setup,
        purpose="export",
        filename="contacts.csv",
    )
    import_id = _seed_import_reference(file_setup, imported_id)
    export_id = _seed_export_reference(file_setup, exported_id)
    assert admin["member_id"]

    unreferenced = client.get(
        f"/api/v1/files/{unreferenced_id}",
        headers=ORIGIN,
    )
    imported = client.get(f"/api/v1/files/{imported_id}", headers=ORIGIN)
    exported = client.get(f"/api/v1/files/{exported_id}", headers=ORIGIN)
    assert unreferenced.status_code == imported.status_code == exported.status_code == 200
    assert unreferenced.json()["data"]["references"] == []
    assert unreferenced.json()["data"]["expires_at"] is None
    assert imported.json()["data"]["references"] == [
        {
            "type": "contact_import",
            "id": import_id,
            "status": "ready",
        }
    ]
    assert exported.json()["data"]["references"] == [
        {
            "type": "export",
            "id": export_id,
            "status": "succeeded",
        }
    ]
    assert exported.json()["data"]["expires_at"] is not None
    for response in (unreferenced, imported, exported):
        serialized = response.text
        assert "storage_key" not in serialized
        assert "storage" not in serialized

    files = client.get(
        "/api/v1/files?purpose=export&limit=20",
        headers=ORIGIN,
    )
    assert files.status_code == 200
    assert [item["id"] for item in files.json()["data"]] == [exported_id]
