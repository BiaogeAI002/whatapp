"""T04-C T5：媒体外发 claim 载荷、隔离区读取与按 kind 分派。"""

import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.providers.base import (
    ProviderError,
    ProviderMediaSend,
    ProviderSendResult,
)
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations.models import (
    DeliveryAttempt,
    Message,
    QuotaReservation,
)
from app.modules.conversations.outbound import _claim_next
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


def _add_media_file(
    client,
    db_engine,
    setup,
    *,
    content: bytes = b"\x89PNG\r\n\x1a\noutbound-media",
    filename: str = "photo.png",
    detected_mime: str = "image/png",
    status: str = "ready",
) -> str:
    tenant_id = setup["tenant"]["id"]
    file_id = str(uuid.uuid4())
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
                filename=filename,
                declared_mime=detected_mime,
                detected_mime=detected_mime,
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


def _enqueue_media(client, setup, file_id: str, *, caption: str | None) -> dict:
    response = client.post(
        f"/api/v1/conversations/{setup['conversation']['id']}/messages",
        json={
            "client_message_id": str(uuid.uuid4()),
            "kind": "media",
            "file_id": file_id,
            "caption": caption,
            "purpose": "service",
            "business_basis": {
                "type": "inbound_reply",
                "id": setup["basis_id"],
            },
        },
        headers=_headers(setup["csrf"], f"media-worker-{uuid.uuid4().hex}"),
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]


def test_claim_media_message_carries_file_and_caption(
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
    queued = _enqueue_media(client, outbound_ready, file_id, caption="订单截图")

    processed, claim = _claim_next(client.app.state.settings)

    assert processed is True
    assert claim is not None
    assert claim.kind == "media"
    assert claim.file_id == file_id
    assert claim.caption == "订单截图"
    assert claim.text == ""
    with Session(db_engine) as session:
        message = session.get(
            Message,
            (outbound_ready["tenant"]["id"], queued["id"]),
        )
    assert message is not None
    assert message.status == "submitting"
    assert message.dispatch_generation == 1


class RejectingMediaAdapter:
    def __init__(self, status_code: int, code: str) -> None:
        self.status_code = status_code
        self.code = code
        self.calls: list[ProviderMediaSend] = []

    def send_text(self, external_id: str, recipient: str, text: str) -> ProviderSendResult:
        raise AssertionError("media message must not be sent as text")

    def send_media(
        self,
        external_id: str,
        recipient: str,
        media: ProviderMediaSend,
    ) -> ProviderSendResult:
        del external_id, recipient
        self.calls.append(media)
        raise ProviderError(self.code, http_status=self.status_code)


def _rows(db_engine, tenant_id: str, message_id: str):
    with Session(db_engine) as session:
        message = session.get(Message, (tenant_id, message_id))
        attempt = session.execute(
            select(DeliveryAttempt).where(
                DeliveryAttempt.tenant_id == tenant_id,
                DeliveryAttempt.message_id == message_id,
            )
        ).scalar_one()
        reservation = session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == tenant_id,
                QuotaReservation.operation_id == message_id,
            )
        ).scalar_one()
    return message, attempt, reservation


def test_send_media_maps_4xx_failed_and_5xx_unknown(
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
    first_file = _add_media_file(
        client, db_engine, outbound_ready, content=b"\x89PNG\r\n\x1a\nfirst"
    )
    second_file = _add_media_file(
        client, db_engine, outbound_ready, content=b"\x89PNG\r\n\x1a\nsecond"
    )
    first = _enqueue_media(client, outbound_ready, first_file, caption="第一条")
    second = _enqueue_media(client, outbound_ready, second_file, caption=None)

    settings = client.app.state.settings
    rejected = RejectingMediaAdapter(400, "provider_request_failed_400")
    assert run_once(settings=settings, adapter=rejected) is True
    message, attempt, reservation = _rows(
        db_engine, outbound_ready["tenant"]["id"], first["id"]
    )
    assert rejected.calls and rejected.calls[0].content == b"\x89PNG\r\n\x1a\nfirst"
    assert rejected.calls[0].caption == "第一条"
    assert rejected.calls[0].media_type == "image"
    assert rejected.calls[0].filename == "photo.png"
    assert message is not None and message.status == "failed"
    assert message.error_code == "provider_request_failed_400"
    assert attempt.outcome == "rejected"
    assert reservation.status == "released"

    unknown = RejectingMediaAdapter(500, "provider_unavailable")
    assert run_once(settings=settings, adapter=unknown) is True
    message, attempt, reservation = _rows(
        db_engine, outbound_ready["tenant"]["id"], second["id"]
    )
    assert unknown.calls and unknown.calls[0].content == b"\x89PNG\r\n\x1a\nsecond"
    assert unknown.calls[0].caption is None
    assert message is not None and message.status == "unknown"
    assert attempt.outcome == "unknown"
    assert reservation.status == "reconciliation_required"


class RecordingMediaAdapter:
    def __init__(self) -> None:
        self.calls: list[ProviderMediaSend] = []

    def send_text(self, external_id: str, recipient: str, text: str) -> ProviderSendResult:
        raise AssertionError("media message must not be sent as text")

    def send_media(
        self,
        external_id: str,
        recipient: str,
        media: ProviderMediaSend,
    ) -> ProviderSendResult:
        del external_id, recipient
        self.calls.append(media)
        return ProviderSendResult(external_message_id="wamid.media-accepted")


def test_not_ready_or_deleted_file_fails_without_provider_call(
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
    # 入队后文件被扫描降级，claim 之后的复检必须判 failed 并释放预留。
    file_id = _add_media_file(client, db_engine, outbound_ready)
    queued = _enqueue_media(client, outbound_ready, file_id, caption="稍后删除")
    with Session(db_engine) as session:
        file_row = session.get(FileRecord, (outbound_ready["tenant"]["id"], file_id))
        assert file_row is not None
        file_row.status = "rejected"
        session.commit()
    adapter = RecordingMediaAdapter()

    assert run_once(settings=client.app.state.settings, adapter=adapter) is True

    message, attempt, reservation = _rows(
        db_engine, outbound_ready["tenant"]["id"], queued["id"]
    )
    assert adapter.calls == []
    assert message is not None and message.status == "failed"
    assert message.error_code == "media_file_unavailable"
    assert attempt.outcome == "rejected"
    assert reservation.status == "released"
