"""D10：`MessageView.error_code` 透传消息列值（媒体失败/成功、文本失败）。"""

import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.integrations.providers.base import ProviderSendResult
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations.models import Message
from app.modules.files.models import FileRecord
from app.workers.message_worker import run_once


def _headers(csrf: str, key: str) -> dict[str, str]:
    return {
        "Origin": "http://testserver",
        "X-CSRF-Token": csrf,
        "Idempotency-Key": key,
    }


def _set_send_media(db_engine, setup, value: str) -> None:
    with Session(db_engine) as session:
        connection = session.get(
            BusinessConnection,
            (setup["tenant"]["id"], setup["connection_id"]),
        )
        assert connection is not None
        provider = session.get(
            ProviderConfig,
            (setup["tenant"]["id"], connection.provider_config_id),
        )
        assert provider is not None
        provider.capabilities = {**provider.capabilities, "send_media": value}
        session.commit()


def _add_media_file(client, db_engine, setup, *, status: str = "ready") -> str:
    tenant_id = setup["tenant"]["id"]
    file_id = str(uuid.uuid4())
    content = b"\x89PNG\r\n\x1a\nerror-code"
    storage_key = f"tenants/{tenant_id}/quarantine/{file_id}"
    path = Path(client.app.state.settings.files_private_dir) / storage_key
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_bytes(content)
    now = datetime.now(UTC).replace(tzinfo=None)
    with Session(db_engine) as session:
        session.add(
            FileRecord(
                tenant_id=tenant_id,
                id=file_id,
                purpose="message_attachment",
                storage_key=storage_key,
                filename="photo.png",
                declared_mime="image/png",
                detected_mime="image/png",
                size_bytes=len(content),
                sha256="0" * 64,
                status=status,
                upload_token_hash=None,
                upload_expires_at=None,
                uploaded_at=now,
                expires_at=None,
                scan_engine="test",
                scan_checked_at=now,
                error_code=None,
                created_by=setup["member_id"],
                created_at=now,
                updated_at=now,
                version=1,
            )
        )
        session.commit()
    return file_id


def _enqueue_media(client, setup, file_id: str) -> dict:
    response = client.post(
        f"/api/v1/conversations/{setup['conversation']['id']}/messages",
        json={
            "client_message_id": str(uuid.uuid4()),
            "kind": "media",
            "file_id": file_id,
            "caption": None,
            "purpose": "service",
            "business_basis": {
                "type": "inbound_reply",
                "id": setup["basis_id"],
            },
        },
        headers=_headers(setup["csrf"], f"d10-media-{uuid.uuid4().hex}"),
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]


def _enqueue_text(client, setup, text: str) -> dict:
    response = client.post(
        f"/api/v1/conversations/{setup['conversation']['id']}/messages",
        json={
            "client_message_id": str(uuid.uuid4()),
            "kind": "text",
            "text": text,
            "purpose": "service",
            "business_basis": {
                "type": "inbound_reply",
                "id": setup["basis_id"],
            },
        },
        headers=_headers(setup["csrf"], f"d10-text-{uuid.uuid4().hex}"),
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]


def _listed_message(client, setup, message_id: str) -> dict:
    response = client.get(
        f"/api/v1/conversations/{setup['conversation']['id']}/messages",
        params={"limit": 50},
    )
    assert response.status_code == 200, response.text
    rows = response.json()["data"]
    match = [row for row in rows if row["id"] == message_id]
    assert len(match) == 1, rows
    return match[0]


class _NoCallAdapter:
    def send_text(self, external_id: str, recipient: str, text: str):
        raise AssertionError("失败路径不应调用 provider")

    def send_media(self, external_id: str, recipient: str, media):
        raise AssertionError("失败路径不应调用 provider")


class _MediaAcceptedAdapter:
    def __init__(self) -> None:
        self.calls = 0

    def send_text(self, external_id: str, recipient: str, text: str):
        raise AssertionError("媒体消息不应走文本发送")

    def send_media(self, external_id: str, recipient: str, media):
        self.calls += 1
        return ProviderSendResult(
            external_message_id="wamid.d10-media-accepted",
            status="PENDING",
        )


def test_failed_media_message_exposes_media_file_unavailable(
    client,
    outbound_ready,
    db_engine,
    tmp_path,
):
    object.__setattr__(
        client.app.state.settings,
        "files_private_dir",
        str(tmp_path / "private-files"),
    )
    _set_send_media(db_engine, outbound_ready, "supported")
    file_id = _add_media_file(client, db_engine, outbound_ready)
    queued = _enqueue_media(client, outbound_ready, file_id)
    with Session(db_engine) as session:
        file_row = session.get(
            FileRecord, (outbound_ready["tenant"]["id"], file_id)
        )
        assert file_row is not None
        file_row.status = "rejected"
        session.commit()

    assert (
        run_once(
            settings=client.app.state.settings,
            adapter=_NoCallAdapter(),
        )
        is True
    )

    listed = _listed_message(client, outbound_ready, queued["id"])
    assert listed["status"] == "failed"
    assert listed["error_code"] == "media_file_unavailable"


def test_accepted_media_message_has_no_error_code(
    client,
    outbound_ready,
    db_engine,
    tmp_path,
):
    object.__setattr__(
        client.app.state.settings,
        "files_private_dir",
        str(tmp_path / "private-files"),
    )
    _set_send_media(db_engine, outbound_ready, "supported")
    file_id = _add_media_file(client, db_engine, outbound_ready)
    queued = _enqueue_media(client, outbound_ready, file_id)
    adapter = _MediaAcceptedAdapter()

    assert run_once(settings=client.app.state.settings, adapter=adapter) is True
    assert adapter.calls == 1

    listed = _listed_message(client, outbound_ready, queued["id"])
    assert listed["status"] == "accepted"
    assert listed["error_code"] is None


def test_failed_text_message_exposes_recipient_snapshot_invalid(
    client,
    outbound_ready,
    db_engine,
):
    queued = _enqueue_text(client, outbound_ready, "文本失败也要带码")
    with Session(db_engine) as session:
        message = session.get(
            Message, (outbound_ready["tenant"]["id"], queued["id"])
        )
        assert message is not None
        message.recipient_snapshot_ciphertext = "not-a-valid-ciphertext"
        session.commit()

    assert (
        run_once(
            settings=client.app.state.settings,
            adapter=_NoCallAdapter(),
        )
        is True
    )

    listed = _listed_message(client, outbound_ready, queued["id"])
    assert listed["status"] == "failed"
    assert listed["error_code"] == "recipient_snapshot_invalid"
