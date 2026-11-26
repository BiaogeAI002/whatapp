"""AC06.02 media subset: HTTP upload -> scan ready -> outbound worker -> provider.

This file only covers the chain that had no repository test before: a real
upload intent + upload + scan job producing a ready File, then the outbound
HTTP enqueue and the worker hand-off to a mock provider. Error-code mapping and
File-state rejection are already covered by test_media_outbound_enqueue_mysql.py
and test_media_outbound_worker.py.
"""

import base64
import hashlib
import uuid

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.integrations.providers.base import (
    ProviderMediaSend,
    ProviderSendResult,
)
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations.models import Message, QuotaReservation
from app.modules.files.models import FileRecord
from app.modules.files.scanner import FakeScanner
from app.modules.files.service import _claim_next_file_scan_job, process_file_scan_job
from app.workers.message_worker import run_once

ORIGIN = {"Origin": "http://testserver"}

# 1x1 透明 PNG，真实魔数可被 filetype 识别为 image/png。
PNG_BODY = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
PDF_BODY = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


def _headers(csrf: str, *, key: str | None = None) -> dict[str, str]:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


def _grant_files_write(db_engine, setup) -> None:
    """The conversation fixture actor has no files.* permission; grant only files.write."""
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO role_permissions "
                "(tenant_id,id,created_at,updated_at,version,role_id,permission_code) "
                "SELECT UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),UTC_TIMESTAMP(6),"
                "UTC_TIMESTAMP(6),1,mr.role_id,'files.write' "
                "FROM member_roles mr "
                "WHERE mr.tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND mr.membership_id=UNHEX(REPLACE(:member,'-','')) "
                "AND NOT EXISTS (SELECT 1 FROM role_permissions rp "
                "WHERE rp.tenant_id=mr.tenant_id AND rp.role_id=mr.role_id "
                "AND rp.permission_code='files.write')"
            ),
            {
                "tenant": setup["tenant"]["id"],
                "member": setup["member_id"],
                "id": str(uuid.uuid4()),
            },
        )


def _file_status(db_engine, file_id: str) -> str:
    with db_engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT status FROM files WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": file_id},
        ).scalar_one()


def _upload_ready_file(client, db_engine, setup, *, filename: str, mime: str, body: bytes) -> str:
    created = client.post(
        "/api/v1/files/upload-intents",
        json={
            "filename": filename,
            "mime": mime,
            "size_bytes": len(body),
            "purpose": "message_attachment",
        },
        headers=_headers(setup["csrf"], key=f"ac0602-upload-{uuid.uuid4().hex}"),
    )
    assert created.status_code == 201, created.text
    intent = created.json()["data"]

    uploaded = client.put(
        intent["upload_url"],
        content=body,
        headers=_headers(setup["csrf"]),
    )
    assert uploaded.status_code == 204, uploaded.text

    completed = client.post(
        f"/api/v1/files/{intent['file_id']}/complete",
        json={"sha256": hashlib.sha256(body).hexdigest()},
        headers=_headers(setup["csrf"]),
    )
    assert completed.status_code == 202, completed.text

    claim = _claim_next_file_scan_job()
    assert claim is not None
    assert claim[1] == intent["file_id"]
    assert process_file_scan_job(
        *claim,
        settings=client.app.state.settings,
        scanner=FakeScanner("clean"),
    ) is True
    assert _file_status(db_engine, intent["file_id"]) == "ready"
    with Session(db_engine) as session:
        row = session.get(FileRecord, (setup["tenant"]["id"], intent["file_id"]))
        assert row is not None and row.detected_mime == mime
    return intent["file_id"]


def _set_send_media(db_engine, setup, value: str | None) -> None:
    with Session(db_engine) as session:
        connection = session.get(
            BusinessConnection, (setup["tenant"]["id"], setup["connection_id"])
        )
        assert connection is not None
        provider = session.get(
            ProviderConfig, (setup["tenant"]["id"], connection.provider_config_id)
        )
        assert provider is not None
        capabilities = dict(provider.capabilities or {})
        if value is None:
            capabilities.pop("send_media", None)
        else:
            capabilities["send_media"] = value
        provider.capabilities = capabilities
        session.commit()


def _media_body(setup, file_id: str, *, client_message_id: str, caption: str | None):
    return {
        "client_message_id": client_message_id,
        "kind": "media",
        "file_id": file_id,
        "caption": caption,
        "purpose": "service",
        "business_basis": {"type": "inbound_reply", "id": setup["basis_id"]},
    }


def _post_media(client, setup, body, *, key: str):
    return client.post(
        f"/api/v1/conversations/{setup['conversation']['id']}/messages",
        json=body,
        headers=_headers(setup["csrf"], key=key),
    )


class MockMediaAdapter:
    def __init__(self, external_id: str) -> None:
        self.external_id = external_id
        self.calls: list[ProviderMediaSend] = []

    def send_text(self, external_id, recipient, text):
        raise AssertionError("media message must not be sent as text")

    def send_media(self, external_id, recipient, media):
        self.calls.append(media)
        return ProviderSendResult(external_message_id=self.external_id)


def _message(db_engine, tenant_id: str, message_id: str):
    with Session(db_engine) as session:
        return session.get(Message, (tenant_id, message_id))


def _reservation(db_engine, tenant_id: str, message_id: str):
    with Session(db_engine) as session:
        return session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == tenant_id,
                QuotaReservation.operation_id == message_id,
            )
        ).scalar_one()


def _outbound_count(db_engine, tenant_id: str) -> int:
    with Session(db_engine) as session:
        return session.execute(
            select(func.count())
            .select_from(Message)
            .where(Message.tenant_id == tenant_id, Message.direction == "outbound")
        ).scalar_one()


def test_image_upload_scan_send_reaches_provider(client, outbound_ready, db_engine, tmp_path):
    object.__setattr__(client.app.state.settings, "files_private_dir", str(tmp_path / "private"))
    _grant_files_write(db_engine, outbound_ready)
    _set_send_media(db_engine, outbound_ready, "supported")
    file_id = _upload_ready_file(
        client, db_engine, outbound_ready,
        filename="photo.png", mime="image/png", body=PNG_BODY,
    )

    queued = _post_media(
        client, outbound_ready,
        _media_body(
            outbound_ready, file_id,
            client_message_id=str(uuid.uuid4()), caption="订单截图",
        ),
        key=f"ac0602-image-{uuid.uuid4().hex}",
    )
    assert queued.status_code == 202, queued.text
    message_id = queued.json()["data"]["id"]

    adapter = MockMediaAdapter("wamid.qa-image")
    assert run_once(settings=client.app.state.settings, adapter=adapter) is True

    message = _message(db_engine, outbound_ready["tenant"]["id"], message_id)
    reservation = _reservation(db_engine, outbound_ready["tenant"]["id"], message_id)
    assert message is not None and message.status == "accepted"
    assert message.external_message_id == "wamid.qa-image"
    assert message.error_code is None
    assert reservation.status == "consumed"
    assert len(adapter.calls) == 1
    sent = adapter.calls[0]
    assert sent.media_type == "image"
    assert sent.mime == "image/png"
    assert sent.filename == "photo.png"
    assert sent.caption == "订单截图"
    assert sent.content == PNG_BODY


def test_document_upload_scan_send_reaches_provider(client, outbound_ready, db_engine, tmp_path):
    object.__setattr__(client.app.state.settings, "files_private_dir", str(tmp_path / "private"))
    _grant_files_write(db_engine, outbound_ready)
    _set_send_media(db_engine, outbound_ready, "supported")
    file_id = _upload_ready_file(
        client, db_engine, outbound_ready,
        filename="report.pdf", mime="application/pdf", body=PDF_BODY,
    )

    queued = _post_media(
        client, outbound_ready,
        _media_body(
            outbound_ready, file_id,
            client_message_id=str(uuid.uuid4()), caption=None,
        ),
        key=f"ac0602-document-{uuid.uuid4().hex}",
    )
    assert queued.status_code == 202, queued.text
    message_id = queued.json()["data"]["id"]

    adapter = MockMediaAdapter("wamid.qa-document")
    assert run_once(settings=client.app.state.settings, adapter=adapter) is True

    message = _message(db_engine, outbound_ready["tenant"]["id"], message_id)
    reservation = _reservation(db_engine, outbound_ready["tenant"]["id"], message_id)
    assert message is not None and message.status == "accepted"
    assert message.external_message_id == "wamid.qa-document"
    assert reservation.status == "consumed"
    assert len(adapter.calls) == 1
    sent = adapter.calls[0]
    assert sent.media_type == "document"
    assert sent.mime == "application/pdf"
    assert sent.filename == "report.pdf"
    assert sent.caption is None
    assert sent.content == PDF_BODY


def test_media_replay_returns_original_and_sends_once(client, outbound_ready, db_engine, tmp_path):
    object.__setattr__(client.app.state.settings, "files_private_dir", str(tmp_path / "private"))
    _grant_files_write(db_engine, outbound_ready)
    _set_send_media(db_engine, outbound_ready, "supported")
    file_id = _upload_ready_file(
        client, db_engine, outbound_ready,
        filename="replay.png", mime="image/png", body=PNG_BODY,
    )
    client_message_id = str(uuid.uuid4())
    body = _media_body(
        outbound_ready, file_id, client_message_id=client_message_id, caption="replay",
    )
    first = _post_media(client, outbound_ready, body, key=f"ac0602-replay-a-{uuid.uuid4().hex}")
    replay = _post_media(client, outbound_ready, body, key=f"ac0602-replay-b-{uuid.uuid4().hex}")
    assert first.status_code == 202, first.text
    # 重放恒为 202：POST /conversations/{id}/messages 的 decorator 固定 status_code=202，
    # handler 用 `row, _ = ...` 丢弃 created 标志，不存在按 created 返回 200 的分支。
    assert replay.status_code == 202, replay.text
    assert replay.json()["data"]["id"] == first.json()["data"]["id"]
    message_id = first.json()["data"]["id"]

    with Session(db_engine) as session:
        message_rows = session.execute(
            select(func.count())
            .select_from(Message)
            .where(
                Message.tenant_id == outbound_ready["tenant"]["id"],
                Message.client_message_id == client_message_id,
            )
        ).scalar_one()
    assert message_rows == 1

    adapter = MockMediaAdapter("wamid.qa-replay")
    assert run_once(settings=client.app.state.settings, adapter=adapter) is True
    with Session(db_engine) as session:
        reservations = session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == outbound_ready["tenant"]["id"],
                QuotaReservation.operation_id == message_id,
            )
        ).scalars().all()
    assert len(reservations) == 1
    assert reservations[0].status == "consumed"
    assert len(adapter.calls) == 1
    assert _message(db_engine, outbound_ready["tenant"]["id"], message_id).status == "accepted"

    conflict_body = {**body, "caption": "different caption"}
    conflict = _post_media(
        client, outbound_ready, conflict_body, key=f"ac0602-conflict-{uuid.uuid4().hex}"
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "STATE_CONFLICT"


def test_unsupported_capability_is_explicit_409_without_message(
    client, outbound_ready, db_engine, tmp_path
):
    object.__setattr__(client.app.state.settings, "files_private_dir", str(tmp_path / "private"))
    _grant_files_write(db_engine, outbound_ready)
    file_id = _upload_ready_file(
        client, db_engine, outbound_ready,
        filename="blocked.png", mime="image/png", body=PNG_BODY,
    )

    _set_send_media(db_engine, outbound_ready, "unsupported")
    unsupported = _post_media(
        client, outbound_ready,
        _media_body(outbound_ready, file_id, client_message_id=str(uuid.uuid4()), caption=None),
        key=f"ac0602-unsupported-{uuid.uuid4().hex}",
    )
    assert unsupported.status_code == 409
    assert unsupported.json()["error"]["code"] == "PROVIDER_CAPABILITY_UNSUPPORTED"
    assert "不支持" in unsupported.json()["error"]["message"]
    assert _outbound_count(db_engine, outbound_ready["tenant"]["id"]) == 0

    _set_send_media(db_engine, outbound_ready, None)  # missing -> unverified
    unverified = _post_media(
        client, outbound_ready,
        _media_body(outbound_ready, file_id, client_message_id=str(uuid.uuid4()), caption=None),
        key=f"ac0602-unverified-{uuid.uuid4().hex}",
    )
    assert unverified.status_code == 409
    assert unverified.json()["error"]["code"] == "PROVIDER_CAPABILITY_UNSUPPORTED"
    assert "未验证" in unverified.json()["error"]["message"]
    assert "不支持" not in unverified.json()["error"]["message"]
    assert _outbound_count(db_engine, outbound_ready["tenant"]["id"]) == 0
