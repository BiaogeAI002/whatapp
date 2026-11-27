"""F10.01-B ready-file inspection and import API."""

import hashlib
import json
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

from app import db
from app.modules.contact_imports import schemas as import_schemas
from app.modules.contact_imports.file_parser import parse_import_file
from app.modules.contact_imports.service import (
    _file_source_kind,
    _persist_import,
)
from app.modules.files.handoff import open_ready_contact_import_file
from app.modules.identity.services.common import ServiceError
from app.workers.contact_import_worker import run_once
from app.workers.file_delete_worker import run_once as run_delete_once
from tests.integration.contact_imports.conftest import ORIGIN

CSV = b"Phone,Name,Company\n13800138000,Alice,Acme\n"
MAPPING = {
    "phone": "Phone",
    "display_name": "Name",
    "custom": {"company": "Company"},
}


def _headers(csrf: str, *, key: str | None = None) -> dict[str, str]:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


def _create(
    client,
    actor,
    file_id: str,
    *,
    mapping: dict | None = None,
    key: str = "f10b-file-import-123456",
):
    return client.post(
        "/api/v1/contact-imports",
        json={
            "file_id": file_id,
            "mapping": mapping or MAPPING,
            "default_region": "CN",
        },
        headers=_headers(actor["csrf"], key=key),
    )


def _import_row(db_engine, import_id: str) -> dict:
    with db_engine.connect() as connection:
        return dict(
            connection.execute(
                text(
                    "SELECT source_kind,file_id,source_hash,config_hash,mapping,status "
                    "FROM contact_imports "
                    "WHERE id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"id": import_id},
            ).mappings().one()
        )


def test_file_import_permissions_csrf_and_tenant_boundary(
    client,
    import_setup,
    make_ready_contact_file,
):
    admin = import_setup["switch"]("admin")
    file_id = make_ready_contact_file(actor=admin, content=CSV)

    client.cookies.clear()
    assert _create(client, {"csrf": "invalid"}, file_id).status_code == 401

    denied = import_setup["switch"]("no_permission")
    assert _create(client, denied, file_id).status_code == 403

    reader = import_setup["switch"]("reader")
    assert _create(client, reader, file_id).status_code == 403
    assert (
        client.get(
            f"/api/v1/contact-imports/files/{file_id}/columns",
            headers=ORIGIN,
        ).status_code
        == 403
    )

    admin = import_setup["switch"]("admin")
    missing_csrf = client.post(
        "/api/v1/contact-imports",
        json={"file_id": file_id, "mapping": MAPPING},
        headers={**ORIGIN, "Idempotency-Key": "f10b-missing-csrf-123456"},
    )
    assert missing_csrf.status_code == 403
    missing_key = client.post(
        "/api/v1/contact-imports",
        json={"file_id": file_id, "mapping": MAPPING},
        headers=_headers(admin["csrf"]),
    )
    assert missing_key.status_code == 400

    other = import_setup["switch"]("other")
    hidden = _create(client, other, file_id)
    assert hidden.status_code == 404
    hidden_columns = client.get(
        f"/api/v1/contact-imports/files/{file_id}/columns",
        headers=ORIGIN,
    )
    assert hidden_columns.status_code == 404


def test_file_import_creates_shared_validation_job_and_is_idempotent(
    client,
    import_setup,
    make_ready_contact_file,
):
    admin = import_setup["switch"]("admin")
    file_id = make_ready_contact_file(actor=admin, content=CSV)
    key = "f10b-file-import-create-0001"

    first = _create(client, admin, file_id, key=key)
    assert first.status_code == 202, first.text
    assert first.json()["data"]["kind"] == "contact_import_validate"
    import_id = first.json()["data"]["resource"]["id"]
    stored = _import_row(import_setup["db_engine"], import_id)
    assert stored["source_kind"] == "csv"
    assert stored["file_id"] == uuid.UUID(file_id).bytes
    assert stored["source_hash"] == hashlib.sha256(CSV).hexdigest()
    assert json.loads(stored["mapping"]) == MAPPING

    replay = _create(client, admin, file_id, key=key)
    assert replay.status_code == 202
    assert replay.json()["data"]["id"] == first.json()["data"]["id"]
    assert replay.json()["data"]["resource"]["id"] == import_id

    changed_mapping = {
        "phone": "Phone",
        "display_name": "Company",
    }
    conflict = _create(
        client,
        admin,
        file_id,
        mapping=changed_mapping,
        key=key,
    )
    assert conflict.status_code == 409

    detail = client.get(
        f"/api/v1/contact-imports/{import_id}",
        headers=ORIGIN,
    )
    assert detail.status_code == 200
    assert detail.json()["data"]["file_id"] == file_id
    assert detail.json()["data"]["mapping"] == MAPPING
    assert len(detail.json()["data"]["mapping_hash"]) == 64


def test_file_import_rejects_unready_missing_columns_and_bad_rows(
    client,
    import_setup,
    make_ready_contact_file,
):
    admin = import_setup["switch"]("admin")

    scanning_id = make_ready_contact_file(
        actor=admin,
        content=CSV,
        status="scanning",
    )
    unready = _create(client, admin, scanning_id)
    assert unready.status_code == 409
    assert unready.json()["error"]["code"] == "FILE_NOT_READY"

    ready_id = make_ready_contact_file(actor=admin, content=CSV)
    missing_column = _create(
        client,
        admin,
        ready_id,
        mapping={"phone": "Missing"},
    )
    assert missing_column.status_code == 422
    assert missing_column.json()["error"]["code"] == "FILE_MAPPING_INVALID"

    invalid_rows = b"Phone,Name\n,Alice\xff\n"
    invalid_id = make_ready_contact_file(
        actor=admin,
        content=invalid_rows,
    )
    invalid = _create(
        client,
        admin,
        invalid_id,
        mapping={"phone": "Phone", "display_name": "Name"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "FILE_FORMAT_INVALID"


def test_custom_columns_can_be_inspected_and_explicitly_imported(
    client, import_setup, make_ready_contact_file,
):
    admin = import_setup["switch"]("admin")
    file_id = make_ready_contact_file(
        actor=admin, content="手机号,姓名\n13800138000,Alice\n".encode(),
    )
    response = client.get(f"/api/v1/contact-imports/files/{file_id}/columns", headers=ORIGIN)
    assert response.status_code == 200, response.text
    assert response.json()["data"] == {
        "file_id": file_id, "columns": ["手机号", "姓名"], "suggested_mapping": None,
    }
    created = _create(client, admin, file_id, mapping={"phone": "手机号", "display_name": "姓名"})
    assert created.status_code == 202, created.text


def test_file_column_inspection_returns_header_only(
    client,
    import_setup,
    make_ready_contact_file,
):
    admin = import_setup["switch"]("admin")
    file_id = make_ready_contact_file(actor=admin, content=CSV)
    response = client.get(
        f"/api/v1/contact-imports/files/{file_id}/columns",
        headers=ORIGIN,
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"] == {
        "file_id": file_id,
        "columns": ["Phone", "Name", "Company"],
        "suggested_mapping": {
            "phone": "Phone",
            "display_name": "Name",
            "first_name": None,
            "last_name": None,
            "other": None,
            "custom": {},
        },
    }


def test_file_import_keeps_mapped_input_errors_on_rows(
    client,
    import_setup,
    make_ready_contact_file,
):
    admin = import_setup["switch"]("admin")
    content = (
        b"Phone,Name\n"
        b",Missing phone\n"
        b"13800138000,"
        + b"x" * 81
        + b"\n"
        b"13800138001,Valid name\n"
    )
    file_id = make_ready_contact_file(actor=admin, content=content)
    created = _create(
        client,
        admin,
        file_id,
        mapping={"phone": "Phone", "display_name": "Name"},
    )
    assert created.status_code == 202, created.text
    import_id = created.json()["data"]["resource"]["id"]
    assert run_once(settings=client.app.state.settings) is True

    detail = client.get(
        f"/api/v1/contact-imports/{import_id}",
        headers=ORIGIN,
    )
    assert detail.status_code == 200
    assert detail.json()["data"]["status"] == "ready"
    assert detail.json()["data"]["counts"] == {
        "total": 3,
        "valid": 1,
        "error": 2,
        "duplicate": 0,
        "conflict": 0,
    }
    rows = client.get(
        f"/api/v1/contact-imports/{import_id}/rows?disposition=error",
        headers=ORIGIN,
    ).json()["data"]
    assert [row["error_codes"] for row in rows] == [
        ["PHONE_REQUIRED"],
        ["DISPLAY_NAME_TOO_LONG"],
    ]


def test_file_import_reports_missing_private_storage(
    client,
    import_setup,
    make_ready_contact_file,
):
    admin = import_setup["switch"]("admin")
    file_id = make_ready_contact_file(actor=admin, content=CSV)
    with import_setup["db_engine"].connect() as connection:
        storage_key = connection.execute(
            text(
                "SELECT storage_key FROM files "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": file_id},
        ).scalar_one()
    (Path(client.app.state.settings.files_private_dir) / storage_key).unlink()

    response = _create(client, admin, file_id)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "FILE_STORAGE_UNAVAILABLE"


def test_expired_file_import_idempotency_creates_a_new_import(
    client,
    import_setup,
    make_ready_contact_file,
):
    admin = import_setup["switch"]("admin")
    file_id = make_ready_contact_file(actor=admin, content=CSV)
    key = "f10b-expired-idempotency-0001"
    first = _create(client, admin, file_id, key=key)
    assert first.status_code == 202, first.text
    first_import_id = first.json()["data"]["resource"]["id"]

    with import_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE idempotency_records "
                "SET expires_at=UTC_TIMESTAMP(6)-INTERVAL 1 SECOND "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND operation='contact_import.create.file' "
                "AND `key`=:key"
            ),
            {"tenant": import_setup["tenant"]["id"], "key": key},
        )

    replay = _create(client, admin, file_id, key=key)
    assert replay.status_code == 202, replay.text
    assert replay.json()["data"]["resource"]["id"] != first_import_id


def test_active_delete_job_blocks_a_new_file_import_reference(
    client,
    import_setup,
    make_ready_contact_file,
):
    admin = import_setup["switch"]("admin")
    file_id = make_ready_contact_file(actor=admin, content=CSV)
    deletion = client.delete(
        f"/api/v1/files/{file_id}",
        headers={
            **ORIGIN,
            "X-CSRF-Token": admin["csrf"],
            "If-Match": '"1"',
            "Idempotency-Key": "f10b-delete-reference-race-0001",
        },
    )
    assert deletion.status_code == 202, deletion.text

    blocked = _create(
        client,
        admin,
        file_id,
        key="f10b-import-after-delete-request-0001",
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "FILE_DELETE_IN_PROGRESS"


def test_parsed_file_import_cannot_persist_after_file_deletion(
    client,
    import_setup,
    make_ready_contact_file,
):
    admin = import_setup["switch"]("admin")
    file_id = make_ready_contact_file(actor=admin, content=CSV)
    mapping = import_schemas.ImportMapping.model_validate(MAPPING)
    with open_ready_contact_import_file(
        import_setup["tenant"]["id"],
        file_id,
        client.app.state.settings,
    ) as (source_file, stream):
        parsed = parse_import_file(stream, source_file.detected_mime, mapping)

    deletion = client.delete(
        f"/api/v1/files/{file_id}",
        headers={
            **ORIGIN,
            "X-CSRF-Token": admin["csrf"],
            "If-Match": '"1"',
            "Idempotency-Key": "f10b-parsed-after-delete-0001",
        },
    )
    assert deletion.status_code == 202, deletion.text
    assert run_delete_once(settings=client.app.state.settings) is True
    assert not Path(
        client.app.state.settings.files_private_dir,
        f"tests/{import_setup['tenant']['id']}/{file_id}",
    ).exists()

    with pytest.raises(ServiceError) as raised:
        with db.session() as session:
            _persist_import(
                session,
                tenant_id=import_setup["tenant"]["id"],
                member_id=admin["member_id"],
                rows=parsed.rows,
                source_kind=_file_source_kind(source_file.detected_mime),
                source_hash=source_file.sha256,
                file_id=source_file.file_id,
                source_file=source_file,
                mapping=mapping,
                default_region="CN",
                idempotency_key="f10b-parsed-persist-delete-0001",
                operation="contact_import.create.file",
                request_hash="a" * 64,
                settings=client.app.state.settings,
            )
    assert raised.value.code == "FILE_NOT_READY"
    with import_setup["db_engine"].connect() as connection:
        count = connection.execute(
            text(
                "SELECT COUNT(*) FROM contact_imports "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND file_id=UNHEX(REPLACE(:file,'-',''))"
            ),
            {
                "tenant": import_setup["tenant"]["id"],
                "file": file_id,
            },
        ).scalar_one()
    assert count == 0


def test_import_rows_with_unreadable_phone_snapshot_is_409(
    client, import_setup, make_ready_contact_file, db_engine
):
    """号码快照解不开 → 409 STATE_CONFLICT（contact_imports/service.py:647 `_row_view`）。"""

    admin = import_setup["switch"]("admin")
    file_id = make_ready_contact_file(
        actor=admin, content=b"Phone,Name\n13800138000,Alice\n"
    )
    created = _create(
        client,
        admin,
        file_id,
        mapping={"phone": "Phone", "display_name": "Name"},
        key="rows-cipher-000001",
    )
    assert created.status_code == 202, created.text
    import_id = created.json()["data"]["resource"]["id"]
    assert run_once(settings=client.app.state.settings) is True

    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE contact_import_rows SET phone_ciphertext='v1:AAAA' "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND import_id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": import_setup["tenant"]["id"], "id": import_id},
        )

    blocked = client.get(
        f"/api/v1/contact-imports/{import_id}/rows", headers=ORIGIN
    )
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["error"]["code"] == "STATE_CONFLICT"
