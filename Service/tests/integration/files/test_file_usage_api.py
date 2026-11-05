"""Tenant file storage usage aggregate."""

import uuid
from datetime import UTC, datetime, timedelta

from app import db
from app.modules.files.models import FileRecord

ORIGIN = {"Origin": "http://testserver"}


def _stored_file(
    file_setup,
    *,
    tenant_id: str | None = None,
    status: str,
    size_bytes: int,
) -> str:
    file_id = str(uuid.uuid4())
    tenant_id = tenant_id or file_setup["tenant"]["id"]
    actor = (
        file_setup["actors"]["admin"]
        if tenant_id == file_setup["tenant"]["id"]
        else file_setup["actors"]["other"]
    )
    timestamp = datetime.now(UTC).replace(tzinfo=None)
    pending = status == "pending_upload"
    with db.session() as session:
        session.add(
            FileRecord(
                tenant_id=tenant_id,
                id=file_id,
                purpose="contact_import",
                storage_key=f"tenants/{tenant_id}/quarantine/{file_id}",
                filename=f"{file_id}.csv",
                declared_mime="text/csv",
                detected_mime=None if pending else "text/csv",
                size_bytes=size_bytes,
                sha256=None if pending else "a" * 64,
                status=status,
                upload_token_hash="b" * 64 if pending else None,
                upload_expires_at=timestamp + timedelta(minutes=15),
                uploaded_at=None if pending else timestamp,
                expires_at=None,
                scan_engine=None,
                scan_checked_at=None,
                error_code="FILE_INFECTED" if status == "rejected" else None,
                created_by=actor["member_id"],
                created_at=timestamp,
                updated_at=timestamp,
                version=1,
            )
        )
        session.commit()
    return file_id


def test_file_usage_counts_stored_ready_and_processing_bytes(
    client,
    file_setup,
):
    file_setup["switch"]("admin")
    _stored_file(file_setup, status="ready", size_bytes=5)
    _stored_file(file_setup, status="scanning", size_bytes=7)
    _stored_file(file_setup, status="rejected", size_bytes=11)
    _stored_file(file_setup, status="deleted", size_bytes=13)
    _stored_file(file_setup, status="pending_upload", size_bytes=17)

    response = client.get("/api/v1/files/usage", headers=ORIGIN)

    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.json()["data"] == {
        "stored_file_count": 3,
        "stored_bytes": 23,
        "ready_file_count": 1,
        "ready_bytes": 5,
        "processing_file_count": 1,
        "processing_bytes": 7,
    }


def test_file_usage_empty_and_tenant_isolated(client, file_setup):
    admin = file_setup["switch"]("admin")
    empty = client.get("/api/v1/files/usage", headers=ORIGIN)
    assert empty.status_code == 200
    assert empty.json()["data"] == {
        "stored_file_count": 0,
        "stored_bytes": 0,
        "ready_file_count": 0,
        "ready_bytes": 0,
        "processing_file_count": 0,
        "processing_bytes": 0,
    }

    _stored_file(file_setup, status="ready", size_bytes=19)
    _stored_file(
        file_setup,
        tenant_id=file_setup["other_tenant"]["id"],
        status="ready",
        size_bytes=29,
    )
    visible = client.get("/api/v1/files/usage", headers=ORIGIN)
    assert visible.status_code == 200
    assert visible.json()["data"]["stored_bytes"] == 19
    assert visible.json()["data"]["ready_bytes"] == 19

    file_setup["switch"]("other")
    other = client.get("/api/v1/files/usage", headers=ORIGIN)
    assert other.status_code == 200
    assert other.json()["data"]["stored_bytes"] == 29
    assert other.json()["data"]["ready_bytes"] == 29
    assert admin["tenant"]["id"] != file_setup["other_tenant"]["id"]


def test_file_usage_requires_read_permission_and_has_strict_shape(
    client,
    file_setup,
):
    file_setup["switch"]("no_permission")
    assert client.get("/api/v1/files/usage", headers=ORIGIN).status_code == 403

    reader = file_setup["switch"]("reader")
    _stored_file(file_setup, status="ready", size_bytes=31)
    response = client.get("/api/v1/files/usage", headers=ORIGIN)
    assert response.status_code == 200
    assert set(response.json()["data"]) == {
        "stored_file_count",
        "stored_bytes",
        "ready_file_count",
        "ready_bytes",
        "processing_file_count",
        "processing_bytes",
    }
    assert "storage_key" not in response.text
    assert "filename" not in response.text
    assert reader["csrf"]
