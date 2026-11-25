"""T04-C T1：出站媒体复用上传三件套直到 ready（成员创建、扫描分支）。"""

import base64
import hashlib
import uuid

from sqlalchemy import text

from tests.integration.files.conftest import ORIGIN

# 1x1 透明 PNG：足够让 filetype 按魔数识别为 image/png。
PNG_BODY = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _headers(csrf: str, *, key: str | None = None) -> dict[str, str]:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


def _file_row(db_engine, file_id: str) -> dict:
    with db_engine.connect() as connection:
        return dict(
            connection.execute(
                text(
                    "SELECT status,purpose,declared_mime,detected_mime,created_by,"
                    "upload_expires_at,scan_engine "
                    "FROM files WHERE id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"id": file_id},
            ).mappings().one()
        )


def test_upload_intent_and_complete_reach_ready(client, file_setup):
    from app.modules.files.scanner import FakeScanner
    from app.modules.files.service import (
        _claim_next_file_scan_job,
        process_file_scan_job,
    )

    actor = file_setup["switch"]("admin")
    created = client.post(
        "/api/v1/files/upload-intents",
        json={
            "filename": "photo.png",
            "mime": "image/png",
            "size_bytes": len(PNG_BODY),
            "purpose": "message_attachment",
        },
        headers=_headers(actor["csrf"], key=f"file-media-{uuid.uuid4()}"),
    )
    assert created.status_code == 201, created.text
    intent = created.json()["data"]

    uploaded = client.put(
        intent["upload_url"],
        content=PNG_BODY,
        headers=_headers(actor["csrf"]),
    )
    assert uploaded.status_code == 204, uploaded.text

    completed = client.post(
        f"/api/v1/files/{intent['file_id']}/complete",
        json={"sha256": hashlib.sha256(PNG_BODY).hexdigest()},
        headers=_headers(actor["csrf"]),
    )
    assert completed.status_code == 202, completed.text
    job_id = completed.json()["data"]["id"]

    claim = _claim_next_file_scan_job()
    assert claim is not None
    assert claim[1] == intent["file_id"]
    assert claim[2] == job_id
    assert process_file_scan_job(*claim, scanner=FakeScanner("clean")) is True

    row = _file_row(file_setup["db_engine"], intent["file_id"])
    assert row["status"] == "ready"
    assert row["purpose"] == "message_attachment"
    assert row["detected_mime"] == "image/png"
    assert row["created_by"] == uuid.UUID(actor["member_id"]).bytes
    assert row["upload_expires_at"] is not None  # 出站上传保留凭据过期时间
