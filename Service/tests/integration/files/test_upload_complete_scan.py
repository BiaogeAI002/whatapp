"""F20.01-A complete, scan, retry, and safe metadata reads."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import text

from tests.integration.files.conftest import ORIGIN

CSV_BODY = b"name,phone\nAlice,+8613800138000\n"


@pytest.mark.parametrize("status", ["suspended", "expired", "archived"])
def test_scan_stops_when_tenant_is_no_longer_active(client, file_setup, status, monkeypatch):
    from app import db
    from app.modules.files.scanner import FakeScanner
    from app.modules.files.service import _claim_next_file_scan_job, process_file_scan_job
    from app.modules.identity.models import Tenant

    actor = file_setup["switch"]("admin")
    file_id = _create_and_upload(client, actor)
    completed = _complete(client, actor, file_id)
    assert completed.status_code == 202
    with db.session() as session:
        tenant = session.get(Tenant, file_setup["tenant"]["id"])
        assert tenant is not None
        tenant.status = status
        session.commit()
    claim = _claim_next_file_scan_job()
    assert claim is not None
    scanner = FakeScanner("clean")
    from unittest.mock import Mock

    scan = Mock(wraps=scanner.scan)
    monkeypatch.setattr(scanner, "scan", scan)
    assert process_file_scan_job(*claim, scanner=scanner) is True
    assert _file_row(file_setup["db_engine"], file_id)["status"] == "failed"
    scan.assert_not_called()


def _headers(csrf: str, *, key: str | None = None) -> dict[str, str]:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


def _create_and_upload(client, actor, *, filename: str = "contacts.csv") -> str:
    created = client.post(
        "/api/v1/files/upload-intents",
        json={
            "filename": filename,
            "mime": "text/csv",
            "size_bytes": len(CSV_BODY),
            "purpose": "contact_import",
        },
        headers=_headers(
            actor["csrf"],
            key=f"file-scan-{uuid.uuid4()}",
        ),
    )
    assert created.status_code == 201, created.text
    intent = created.json()["data"]
    uploaded = client.put(
        intent["upload_url"],
        content=CSV_BODY,
        headers=_headers(actor["csrf"]),
    )
    assert uploaded.status_code == 204, uploaded.text
    return intent["file_id"]


def _complete(client, actor, file_id: str, *, sha256: str | None = None):
    return client.post(
        f"/api/v1/files/{file_id}/complete",
        json={"sha256": sha256 or hashlib.sha256(CSV_BODY).hexdigest()},
        headers=_headers(actor["csrf"]),
    )


def _file_row(db_engine, file_id: str) -> dict:
    with db_engine.connect() as connection:
        return dict(
            connection.execute(
                text(
                    "SELECT storage_key,status,sha256,size_bytes,detected_mime,"
                    "scan_engine,scan_checked_at,error_code,version "
                    "FROM files WHERE id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"id": file_id},
            ).mappings().one()
        )


def _job_row(db_engine, job_id: str) -> dict:
    with db_engine.connect() as connection:
        return dict(
            connection.execute(
                text(
                    "SELECT status,processed,succeeded,failed,attempt,lease_generation,"
                    "lease_until,next_retry_at,error_code,result_resource_type,"
                    "BIN_TO_UUID(result_resource_id) AS result_resource_id FROM job_runs "
                    "WHERE id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"id": job_id},
            ).mappings().one()
        )


def _revoke_files_permission(db_engine, tenant_id: str) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "DELETE rp FROM role_permissions rp "
                "JOIN roles r ON r.tenant_id=rp.tenant_id AND r.id=rp.role_id "
                "JOIN member_roles mr ON mr.tenant_id=rp.tenant_id "
                "AND mr.role_id=rp.role_id "
                "WHERE rp.tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND rp.permission_code='files.write'"
            ),
            {"tenant": tenant_id},
        )


def test_complete_hash_mismatch_repeat_and_tenant_boundary(client, file_setup):
    admin = file_setup["switch"]("admin")
    file_id = _create_and_upload(client, admin)

    mismatch = _complete(client, admin, file_id, sha256="0" * 64)
    assert mismatch.status_code == 409
    assert mismatch.json()["error"]["code"] == "FILE_HASH_MISMATCH"
    assert _file_row(file_setup["db_engine"], file_id)["status"] == "quarantined"

    accepted = _complete(client, admin, file_id)
    assert accepted.status_code == 202, accepted.text
    job_id = accepted.json()["data"]["id"]
    assert accepted.json()["data"]["status"] == "pending"
    assert accepted.json()["data"]["resource"] == {
        "type": "file",
        "id": file_id,
        "url": f"/api/v1/files/{file_id}",
    }
    assert _file_row(file_setup["db_engine"], file_id)["status"] == "scanning"

    replay = _complete(client, admin, file_id)
    assert replay.status_code == 202
    assert replay.json()["data"]["id"] == job_id

    file_setup["switch"]("other")
    other_csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    hidden_complete = client.post(
        f"/api/v1/files/{file_id}/complete",
        json={"sha256": hashlib.sha256(CSV_BODY).hexdigest()},
        headers=_headers(other_csrf),
    )
    assert hidden_complete.status_code == 404
    hidden_detail = client.get(f"/api/v1/files/{file_id}", headers=ORIGIN)
    assert hidden_detail.status_code == 404


def test_clean_scan_becomes_ready_and_safe_reads_are_cursor_scoped(client, file_setup):
    from app.modules.files.scanner import FakeScanner
    from app.modules.files.service import (
        _claim_next_file_scan_job,
        process_file_scan_job,
    )

    admin = file_setup["switch"]("admin")
    file_id = _create_and_upload(client, admin)
    completed = _complete(client, admin, file_id)
    job_id = completed.json()["data"]["id"]

    claim = _claim_next_file_scan_job()
    assert claim is not None
    tenant_id, claimed_file_id, claimed_job_id, generation = claim
    assert tenant_id == file_setup["tenant"]["id"]
    assert claimed_file_id == file_id
    assert claimed_job_id == job_id
    assert process_file_scan_job(
        tenant_id,
        claimed_file_id,
        claimed_job_id,
        generation,
        scanner=FakeScanner("clean"),
    )

    file_row = _file_row(file_setup["db_engine"], file_id)
    job_row = _job_row(file_setup["db_engine"], job_id)
    assert file_row["status"] == "ready"
    assert file_row["scan_engine"] == "fake"
    assert file_row["scan_checked_at"] is not None
    assert job_row["status"] == "succeeded"
    assert job_row["processed"] == 1
    assert job_row["succeeded"] == 1
    assert job_row["failed"] == 0
    assert job_row["result_resource_type"] == "file"
    assert job_row["result_resource_id"] == file_id

    detail = client.get(f"/api/v1/files/{file_id}", headers=ORIGIN)
    assert detail.status_code == 200, detail.text
    data = detail.json()["data"]
    assert data["status"] == "ready"
    assert data["sha256"] == hashlib.sha256(CSV_BODY).hexdigest()
    assert set(data) == {
        "id",
        "purpose",
        "filename",
        "declared_mime",
        "detected_mime",
        "size_bytes",
        "sha256",
        "status",
        "scan_engine",
        "scan_checked_at",
        "error_code",
        "references",
        "expires_at",
        "created_at",
        "updated_at",
        "version",
    }
    serialized = detail.text
    assert file_row["storage_key"] not in serialized
    assert "upload_url" not in serialized
    assert str(Path(file_setup["root"])) not in serialized

    first = client.get("/api/v1/files?limit=1", headers=ORIGIN)
    assert first.status_code == 200
    assert [item["id"] for item in first.json()["data"]] == [file_id]

    _create_and_upload(client, admin, filename="contacts-2.csv")
    first = client.get("/api/v1/files?limit=1", headers=ORIGIN)
    cursor = first.json()["page"]["next_cursor"]
    assert cursor
    second = client.get(f"/api/v1/files?limit=1&cursor={cursor}", headers=ORIGIN)
    assert second.status_code == 200
    assert second.json()["data"][0]["id"] != first.json()["data"][0]["id"]

    file_setup["switch"]("other")
    assert client.get("/api/v1/files", headers=ORIGIN).json()["data"] == []

    reader = file_setup["switch"]("reader")
    assert client.get("/api/v1/files", headers=ORIGIN).status_code == 200
    assert client.get(f"/api/v1/files/{file_id}", headers=ORIGIN).status_code == 200
    denied = file_setup["switch"]("no_permission")
    assert client.get("/api/v1/files", headers=ORIGIN).status_code == 403
    assert reader["member_id"] and denied["member_id"]

    admin = file_setup["switch"]("admin")
    replay = _complete(client, admin, file_id)
    assert replay.status_code == 202
    assert replay.json()["data"]["id"] == job_id
    assert replay.json()["data"]["status"] == "succeeded"


def test_infected_scan_rejects_and_removes_quarantine(client, file_setup):
    from app.modules.files.scanner import FakeScanner
    from app.modules.files.service import (
        _claim_next_file_scan_job,
        process_file_scan_job,
    )

    admin = file_setup["switch"]("admin")
    file_id = _create_and_upload(client, admin)
    job_id = _complete(client, admin, file_id).json()["data"]["id"]
    claim = _claim_next_file_scan_job()
    assert claim is not None
    tenant_id, claimed_file_id, claimed_job_id, generation = claim

    assert process_file_scan_job(
        tenant_id,
        claimed_file_id,
        claimed_job_id,
        generation,
        scanner=FakeScanner(
            "infected",
            signature="Eicar-Test-Signature",
        ),
    )
    file_row = _file_row(file_setup["db_engine"], file_id)
    job_row = _job_row(file_setup["db_engine"], job_id)
    assert file_row["status"] == "rejected"
    assert file_row["error_code"] == "FILE_INFECTED"
    assert job_row["status"] == "succeeded"
    assert job_row["failed"] == 1
    assert job_row["error_code"] == "FILE_INFECTED"
    quarantine = Path(file_setup["root"]) / file_row["storage_key"]
    assert not quarantine.exists()


def test_scanner_error_retries_then_fails_without_ready(client, file_setup):
    from app.modules.files.scanner import FakeScanner
    from app.modules.files.service import (
        _claim_next_file_scan_job,
        process_file_scan_job,
    )

    admin = file_setup["switch"]("admin")
    file_id = _create_and_upload(client, admin)
    job_id = _complete(client, admin, file_id).json()["data"]["id"]

    for expected_attempt in (1, 2):
        claim = _claim_next_file_scan_job()
        assert claim is not None
        assert process_file_scan_job(
            *claim,
            scanner=FakeScanner(
                "error",
                error_code="FILE_SCAN_UNAVAILABLE",
            ),
        )
        file_row = _file_row(file_setup["db_engine"], file_id)
        job_row = _job_row(file_setup["db_engine"], job_id)
        assert file_row["status"] == "retrying"
        assert job_row["status"] == "retrying"
        assert job_row["attempt"] == expected_attempt
        assert job_row["error_code"] == "FILE_SCAN_UNAVAILABLE"
        with file_setup["db_engine"].begin() as connection:
            connection.execute(
                text(
                    "UPDATE job_runs SET next_retry_at=:past "
                    "WHERE id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {
                    "past": datetime.now(UTC).replace(tzinfo=None)
                    - timedelta(seconds=1),
                    "id": job_id,
                },
            )

    claim = _claim_next_file_scan_job()
    assert claim is not None
    assert process_file_scan_job(
        *claim,
        scanner=FakeScanner(
            "error",
            error_code="FILE_SCAN_UNAVAILABLE",
        ),
    )
    file_row = _file_row(file_setup["db_engine"], file_id)
    job_row = _job_row(file_setup["db_engine"], job_id)
    assert file_row["status"] == "failed"
    assert job_row["status"] == "failed"
    assert job_row["attempt"] == 3
    assert file_row["status"] != "ready"


def test_stale_generation_and_revoked_permission_cannot_finalize(client, file_setup):
    from app.modules.files.scanner import FakeScanner
    from app.modules.files.service import (
        _claim_next_file_scan_job,
        process_file_scan_job,
    )

    admin = file_setup["switch"]("admin")
    stale_file = _create_and_upload(client, admin, filename="stale.csv")
    stale_job = _complete(client, admin, stale_file).json()["data"]["id"]
    stale_claim = _claim_next_file_scan_job()
    assert stale_claim is not None
    stale_tenant, stale_file_id, stale_job_id, stale_generation = stale_claim
    with file_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET lease_generation=lease_generation+1 "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": stale_job},
        )
    assert not process_file_scan_job(
        stale_tenant,
        stale_file_id,
        stale_job_id,
        stale_generation,
        scanner=FakeScanner("clean"),
    )
    assert _file_row(file_setup["db_engine"], stale_file)["status"] == "scanning"

    revoked_file = _create_and_upload(client, admin, filename="revoked.csv")
    _complete(client, admin, revoked_file)
    revoked_claim = _claim_next_file_scan_job()
    assert revoked_claim is not None
    revoked_tenant, revoked_file_id, revoked_job_id, revoked_generation = revoked_claim
    _revoke_files_permission(file_setup["db_engine"], file_setup["tenant"]["id"])
    assert process_file_scan_job(
        revoked_tenant,
        revoked_file_id,
        revoked_job_id,
        revoked_generation,
        scanner=FakeScanner("clean"),
    )
    assert _file_row(file_setup["db_engine"], revoked_file)["status"] == "failed"
    assert _file_row(file_setup["db_engine"], revoked_file)["error_code"] == (
        "FILE_PERMISSION_REVOKED"
    )


def test_empty_clamav_response_does_not_release_private_file(client, file_setup, monkeypatch):
    import clamd

    from app.modules.files.scanner import ClamAVScanner
    from app.modules.files.service import _claim_next_file_scan_job, process_file_scan_job

    class EmptyScannerClient:
        def instream(self, stream):
            assert stream.read() == CSV_BODY
            return None

    monkeypatch.setattr(clamd, "ClamdNetworkSocket", lambda **kwargs: EmptyScannerClient())
    admin = file_setup["switch"]("admin")
    file_id = _create_and_upload(client, admin)
    job_id = _complete(client, admin, file_id).json()["data"]["id"]
    claim = _claim_next_file_scan_job()
    assert claim is not None
    assert process_file_scan_job(*claim, scanner=ClamAVScanner(host="clamav"))
    file_row = _file_row(file_setup["db_engine"], file_id)
    job_row = _job_row(file_setup["db_engine"], job_id)
    assert file_row["status"] == "retrying"
    assert file_row["error_code"] == "FILE_SCAN_INVALID_RESPONSE"
    assert job_row["status"] == "retrying"
    assert job_row["error_code"] == "FILE_SCAN_INVALID_RESPONSE"
