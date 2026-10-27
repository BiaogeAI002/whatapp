"""F10.01-B ready-file inspection and import API."""

import hashlib
import json
import uuid

from sqlalchemy import text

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
