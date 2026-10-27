"""F10.01-B can consume only a tenant-bound scan-clean file reference."""

import hashlib
import uuid

import pytest

from app.modules.files.service import ServiceError
from tests.integration.files.conftest import ORIGIN

CSV_BODY = b"name,phone\nAlice,+8613800138000\n"


def _headers(csrf: str, *, key: str | None = None) -> dict[str, str]:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


def _uploaded_file(client, actor) -> str:
    created = client.post(
        "/api/v1/files/upload-intents",
        json={
            "filename": "contacts.csv",
            "mime": "text/csv",
            "size_bytes": len(CSV_BODY),
            "purpose": "contact_import",
        },
        headers=_headers(actor["csrf"], key=f"file-handoff-{uuid.uuid4()}"),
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


def _complete(client, actor, file_id: str) -> str:
    completed = client.post(
        f"/api/v1/files/{file_id}/complete",
        json={"sha256": hashlib.sha256(CSV_BODY).hexdigest()},
        headers=_headers(actor["csrf"]),
    )
    assert completed.status_code == 202, completed.text
    return completed.json()["data"]["id"]


def test_ready_file_consumer_returns_only_safe_handoff_fields(client, file_setup):
    from app.modules.files.handoff import get_ready_contact_import_file
    from app.modules.files.scanner import FakeScanner
    from app.modules.files.service import (
        _claim_next_file_scan_job,
        process_file_scan_job,
    )

    admin = file_setup["switch"]("admin")
    file_id = _uploaded_file(client, admin)
    _complete(client, admin, file_id)
    assert process_file_scan_job(
        *_claim_next_file_scan_job(),
        scanner=FakeScanner("clean"),
    )

    reference = get_ready_contact_import_file(file_setup["tenant"]["id"], file_id)
    assert reference == {
        "file_id": file_id,
        "sha256": hashlib.sha256(CSV_BODY).hexdigest(),
        "status": "ready",
    }


def test_handoff_rejects_scanning_rejected_and_cross_tenant_files(client, file_setup):
    from app.modules.files.handoff import get_ready_contact_import_file
    from app.modules.files.scanner import FakeScanner
    from app.modules.files.service import (
        _claim_next_file_scan_job,
        process_file_scan_job,
    )

    admin = file_setup["switch"]("admin")
    scanning_id = _uploaded_file(client, admin)
    _complete(client, admin, scanning_id)
    with pytest.raises(ServiceError) as scanning:
        get_ready_contact_import_file(file_setup["tenant"]["id"], scanning_id)
    assert scanning.value.code == "FILE_NOT_READY"

    rejected_id = _uploaded_file(client, admin)
    _complete(client, admin, rejected_id)
    assert process_file_scan_job(
        *_claim_next_file_scan_job(),
        scanner=FakeScanner("infected", signature="Eicar-Test-Signature"),
    )
    with pytest.raises(ServiceError) as rejected:
        get_ready_contact_import_file(file_setup["tenant"]["id"], rejected_id)
    assert rejected.value.code == "FILE_NOT_READY"

    ready_id = _uploaded_file(client, admin)
    _complete(client, admin, ready_id)
    assert process_file_scan_job(
        *_claim_next_file_scan_job(),
        scanner=FakeScanner("clean"),
    )
    with pytest.raises(ServiceError) as other_tenant:
        get_ready_contact_import_file(file_setup["other_tenant"]["id"], ready_id)
    assert other_tenant.value.code == "RESOURCE_NOT_FOUND"
