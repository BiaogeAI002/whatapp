"""F20.01-A upload capability and one-time private PUT acceptance."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import text

from tests.integration.files.conftest import ORIGIN

MAX_BYTES = 10 * 1024 * 1024
CSV_BODY = b"name,phone\nAlice,+8613800138000\n"


def _headers(csrf: str, *, key: str | None = None) -> dict[str, str]:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


def _intent_body(
    *,
    size_bytes: int = len(CSV_BODY),
    mime: str = "text/csv",
    filename: str = "contacts.csv",
) -> dict:
    return {
        "filename": filename,
        "mime": mime,
        "size_bytes": size_bytes,
        "purpose": "contact_import",
    }


def _create_intent(
    client,
    actor,
    *,
    key: str | None = None,
    body: dict | None = None,
):
    return client.post(
        "/api/v1/files/upload-intents",
        json=body or _intent_body(),
        headers=_headers(actor["csrf"], key=key or f"file-intent-{uuid.uuid4()}"),
    )


def _file_row(db_engine, file_id: str) -> dict:
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT storage_key,filename,declared_mime,detected_mime,size_bytes,"
                "sha256,status,upload_token_hash,uploaded_at,version "
                "FROM files WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": file_id},
        ).mappings().one()
        return dict(row)


def test_intent_guards_and_request_boundaries(client, file_setup):
    client.cookies.clear()
    anonymous = client.post(
        "/api/v1/files/upload-intents",
        json=_intent_body(),
        headers=_headers("invalid", key="file-anonymous-123456"),
    )
    assert anonymous.status_code == 401

    denied = file_setup["switch"]("no_permission")
    assert _create_intent(client, denied).status_code == 403

    reader = file_setup["switch"]("reader")
    assert _create_intent(client, reader).status_code == 403

    admin = file_setup["switch"]("admin")
    missing_csrf = client.post(
        "/api/v1/files/upload-intents",
        json=_intent_body(),
        headers={**ORIGIN, "Idempotency-Key": "file-missing-csrf-123456"},
    )
    assert missing_csrf.status_code == 403

    missing_key = client.post(
        "/api/v1/files/upload-intents",
        json=_intent_body(),
        headers=_headers(admin["csrf"]),
    )
    assert missing_key.status_code == 400

    invalid_mime = _create_intent(
        client,
        admin,
        body=_intent_body(mime="image/png"),
    )
    assert invalid_mime.status_code == 400
    assert invalid_mime.json()["error"]["code"] == "FILE_TYPE_NOT_ALLOWED"

    oversized = _create_intent(
        client,
        admin,
        body=_intent_body(size_bytes=MAX_BYTES + 1),
    )
    assert oversized.status_code == 400
    assert oversized.json()["error"]["code"] == "FILE_TOO_LARGE"

    traversal_name = _create_intent(
        client,
        admin,
        body=_intent_body(filename="../../contacts.csv"),
    )
    assert traversal_name.status_code == 422
    assert traversal_name.json()["error"]["code"] == "VALIDATION_FAILED"

    selected_storage = _create_intent(
        client,
        admin,
        body={**_intent_body(), "storage_key": "../../escape"},
    )
    assert selected_storage.status_code == 422


def test_one_time_private_upload_commits_quarantine_without_leaking_storage(client, file_setup):
    admin = file_setup["switch"]("admin")
    created = _create_intent(
        client,
        admin,
        key="file-upload-once-123456",
    )
    assert created.status_code == 201, created.text
    payload = created.json()["data"]
    assert set(payload) == {"file_id", "upload_url", "expires_at", "version"}
    assert payload["version"] == 1
    assert str(payload["file_id"]) not in payload["upload_url"]
    assert "storage" not in payload["upload_url"]
    assert "private-files" not in payload["upload_url"]

    token = payload["upload_url"].rsplit("/", 1)[-1]
    before = _file_row(file_setup["db_engine"], payload["file_id"])
    assert before["status"] == "pending_upload"
    assert before["upload_token_hash"] == hashlib.sha256(token.encode()).hexdigest()
    assert before["storage_key"] not in created.text
    assert before["upload_token_hash"] not in created.text

    uploaded = client.put(
        payload["upload_url"],
        content=CSV_BODY,
        headers=_headers(admin["csrf"]),
    )
    assert uploaded.status_code == 204, uploaded.text
    after = _file_row(file_setup["db_engine"], payload["file_id"])
    assert after["status"] == "quarantined"
    assert after["sha256"] == hashlib.sha256(CSV_BODY).hexdigest()
    assert after["detected_mime"] == "text/csv"
    assert after["upload_token_hash"] is None
    assert after["uploaded_at"] is not None
    assert after["version"] == 2

    quarantine = Path(file_setup["root"]) / after["storage_key"]
    assert quarantine.read_bytes() == CSV_BODY
    assert not quarantine.with_name(f"{quarantine.name}.part").exists()

    replay = client.put(
        payload["upload_url"],
        content=CSV_BODY,
        headers=_headers(admin["csrf"]),
    )
    assert replay.status_code == 404
    assert replay.json()["error"]["code"] == "UPLOAD_TOKEN_INVALID"


def test_intent_idempotency_reuses_file_and_rotates_pending_capability(client, file_setup):
    admin = file_setup["switch"]("admin")
    key = "file-intent-replay-123456"
    first = _create_intent(client, admin, key=key)
    second = _create_intent(client, admin, key=key)
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["data"]["file_id"] == second.json()["data"]["file_id"]
    assert first.json()["data"]["upload_url"] != second.json()["data"]["upload_url"]

    old_token = client.put(
        first.json()["data"]["upload_url"],
        content=CSV_BODY,
        headers=_headers(admin["csrf"]),
    )
    assert old_token.status_code == 404

    current_token = client.put(
        second.json()["data"]["upload_url"],
        content=CSV_BODY,
        headers=_headers(admin["csrf"]),
    )
    assert current_token.status_code == 204

    changed = _create_intent(
        client,
        admin,
        key=key,
        body=_intent_body(filename="different.csv"),
    )
    assert changed.status_code == 409


def test_upload_rejects_cross_tenant_expired_mime_mismatch_and_overlimit(client, file_setup):
    admin = file_setup["switch"]("admin")

    cross = _create_intent(client, admin)
    file_setup["switch"]("other")
    hidden = client.put(
        cross.json()["data"]["upload_url"],
        content=CSV_BODY,
        headers=_headers(
            client.get("/api/v1/auth/csrf").json()["data"]["token"]
        ),
    )
    assert hidden.status_code == 404
    assert hidden.json()["error"]["code"] == "UPLOAD_TOKEN_INVALID"

    admin = file_setup["switch"]("admin")
    expired = _create_intent(client, admin)
    expired_id = expired.json()["data"]["file_id"]
    with file_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE files SET upload_expires_at=:expired "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "expired": datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1),
                "id": expired_id,
            },
        )
    expired_put = client.put(
        expired.json()["data"]["upload_url"],
        content=CSV_BODY,
        headers=_headers(admin["csrf"]),
    )
    assert expired_put.status_code == 410
    assert expired_put.json()["error"]["code"] == "UPLOAD_TOKEN_EXPIRED"

    mismatched = _create_intent(
        client,
        admin,
        body=_intent_body(size_bytes=len(b"\x89PNG\r\n\x1a\nnot-a-real-png")),
    )
    mismatch_put = client.put(
        mismatched.json()["data"]["upload_url"],
        content=b"\x89PNG\r\n\x1a\nnot-a-real-png",
        headers=_headers(admin["csrf"]),
    )
    assert mismatch_put.status_code == 400
    assert mismatch_put.json()["error"]["code"] == "FILE_TYPE_NOT_ALLOWED"
    mismatched_row = _file_row(
        file_setup["db_engine"],
        mismatched.json()["data"]["file_id"],
    )
    assert mismatched_row["status"] == "pending_upload"
    mismatched_path = Path(file_setup["root"]) / mismatched_row["storage_key"]
    assert not mismatched_path.exists()
    assert not mismatched_path.with_name(f"{mismatched_path.name}.part").exists()

    over = _create_intent(
        client,
        admin,
        body=_intent_body(size_bytes=MAX_BYTES),
    )
    oversized_body = b"name,phone\n" + b"a" * (MAX_BYTES - len(b"name,phone\n") + 1)
    over_put = client.put(
        over.json()["data"]["upload_url"],
        content=oversized_body,
        headers=_headers(admin["csrf"]),
    )
    assert over_put.status_code == 413
    assert over_put.json()["error"]["code"] == "FILE_TOO_LARGE"
    over_row = _file_row(file_setup["db_engine"], over.json()["data"]["file_id"])
    over_path = Path(file_setup["root"]) / over_row["storage_key"]
    assert not over_path.exists()
    assert not over_path.with_name(f"{over_path.name}.part").exists()


def test_exact_maximum_csv_size_is_accepted(client, file_setup):
    admin = file_setup["switch"]("admin")
    prefix = b"name,phone\n"
    maximum_body = prefix + b"a" * (MAX_BYTES - len(prefix))
    created = _create_intent(
        client,
        admin,
        body=_intent_body(size_bytes=MAX_BYTES),
    )
    uploaded = client.put(
        created.json()["data"]["upload_url"],
        content=maximum_body,
        headers=_headers(admin["csrf"]),
    )
    assert uploaded.status_code == 204, uploaded.text
    row = _file_row(file_setup["db_engine"], created.json()["data"]["file_id"])
    assert row["size_bytes"] == MAX_BYTES
    assert row["status"] == "quarantined"
