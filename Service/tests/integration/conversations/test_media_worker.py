"""F06.02B provider fetch, MIME validation and private quarantine."""

import hashlib
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.integrations.providers.base import ProviderError, ProviderMedia
from app.modules.conversations import media
from app.modules.conversations.models import Message, MessageAttachment
from app.modules.files.models import FileRecord
from app.modules.files.scanner import FakeScanner


class _Adapter:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def fetch_inbound_media(self, external_id, provider_message_id, *, max_bytes):
        self.calls.append((external_id, provider_message_id, max_bytes))
        if self.error is not None:
            raise self.error
        return self.result


def _pending_media(db_engine, setup):
    with Session(db_engine) as session:
        message = session.execute(
            select(Message).where(
                Message.tenant_id == setup["tenant"]["id"],
                Message.id == setup["message_id"],
            )
        ).scalar_one()
        attachment = session.execute(
            select(MessageAttachment).where(
                MessageAttachment.tenant_id == setup["tenant"]["id"],
                MessageAttachment.message_id == message.id,
            )
        ).scalar_one()
        return message.id, message.external_message_id, attachment.id


def test_worker_fetches_exact_media_and_creates_quarantined_file(
    inbound_media_setup,
    db_engine,
    tmp_path,
):
    message_id, external_id, attachment_id = _pending_media(
        db_engine, inbound_media_setup
    )
    content = b"\xff\xd8\xff\xe0image"
    adapter = _Adapter(
        ProviderMedia(
            content=content,
            declared_mime="image/jpeg",
            filename="photo.jpg",
            provider_media_type="imageMessage",
        )
    )
    settings = Settings(
        app_env="test",
        files_private_dir=str(tmp_path / "private"),
    )
    assert media.run_once(
        settings=settings,
        adapter=adapter,
        scanner=FakeScanner("clean"),
    ) is True

    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
        message = session.get(
            Message,
            (inbound_media_setup["tenant"]["id"], message_id),
        )
        file_row = session.get(
            FileRecord,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )

    assert adapter.calls == [
        (
            inbound_media_setup["instance"],
            external_id,
            settings.file_upload_max_bytes,
        )
    ]
    assert message.file_id == attachment_id
    assert attachment.status == "scanning"
    assert file_row.status == "quarantined"
    assert file_row.created_by is None
    assert file_row.purpose == "message_attachment"
    assert file_row.detected_mime == "image/jpeg"
    assert file_row.sha256 == hashlib.sha256(content).hexdigest()


def test_worker_marks_mime_mismatch_failed_without_file(
    inbound_media_setup,
    db_engine,
    tmp_path,
):
    _, _, attachment_id = _pending_media(db_engine, inbound_media_setup)
    adapter = _Adapter(
        ProviderMedia(
            content=b"%PDF-1.4",
            declared_mime="image/jpeg",
            filename="wrong.jpg",
            provider_media_type="imageMessage",
        )
    )
    assert media.run_once(
        settings=Settings(
            app_env="test",
            files_private_dir=str(tmp_path / "private"),
        ),
        adapter=adapter,
        scanner=FakeScanner("clean"),
    ) is True
    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
    assert attachment.status == "failed"
    assert attachment.error_code == "MEDIA_TYPE_NOT_ALLOWED"
    assert attachment.file_id is None


def test_worker_rejects_provider_media_type_that_disagrees_with_attachment(
    inbound_media_setup,
    db_engine,
    tmp_path,
):
    _, _, attachment_id = _pending_media(db_engine, inbound_media_setup)
    assert media.run_once(
        settings=Settings(
            app_env="test",
            files_private_dir=str(tmp_path / "private"),
        ),
        adapter=_Adapter(
            ProviderMedia(
                content=b"\xff\xd8\xff\xe0image",
                declared_mime="image/jpeg",
                filename="wrong.jpg",
                provider_media_type="documentMessage",
            )
        ),
        scanner=FakeScanner("clean"),
    )
    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
    assert attachment.status == "failed"
    assert attachment.error_code == "MEDIA_TYPE_NOT_ALLOWED"


@pytest.mark.parametrize(
    "content",
    [
        b"<!doctype html><html><script>alert(1)</script></html>",
        b"<?xml version='1.0'?><svg><script>alert(1)</script></svg>",
    ],
)
def test_worker_rejects_active_documents_disguised_as_text_plain(
    inbound_media_setup,
    db_engine,
    tmp_path,
    content,
):
    _, _, attachment_id = _pending_media(db_engine, inbound_media_setup)
    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
        attachment.media_type = "document"
        session.commit()
    assert media.run_once(
        settings=Settings(
            app_env="test",
            files_private_dir=str(tmp_path / "private"),
        ),
        adapter=_Adapter(
            ProviderMedia(
                content=content,
                declared_mime="text/plain",
                filename="active.txt",
                provider_media_type="documentMessage",
            )
        ),
        scanner=FakeScanner("clean"),
    )
    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
        file_row = session.get(
            FileRecord,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
    assert attachment.status == "failed"
    assert attachment.error_code == "MEDIA_TYPE_NOT_ALLOWED"
    assert file_row is None


@pytest.mark.parametrize(
    "content",
    [
        b"<3 plain text",
        b"<customer note>",
    ],
)
def test_worker_accepts_plain_text_that_is_not_active_markup(
    inbound_media_setup,
    db_engine,
    tmp_path,
    content,
):
    _, _, attachment_id = _pending_media(db_engine, inbound_media_setup)
    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
        attachment.media_type = "document"
        session.commit()
    assert media.run_once(
        settings=Settings(
            app_env="test",
            files_private_dir=str(tmp_path / "private"),
        ),
        adapter=_Adapter(
            ProviderMedia(
                content=content,
                declared_mime="text/plain",
                filename="note.txt",
                provider_media_type="documentMessage",
            )
        ),
        scanner=FakeScanner("clean"),
    )
    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
        file_row = session.get(
            FileRecord,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
    assert attachment.status == "scanning"
    assert file_row is not None
    assert file_row.detected_mime == "text/plain"


def test_provider_timeout_retries_five_times_then_fails(
    inbound_media_setup,
    db_engine,
    tmp_path,
):
    _, _, attachment_id = _pending_media(db_engine, inbound_media_setup)
    settings = Settings(
        app_env="test",
        files_private_dir=str(tmp_path / "private"),
    )
    for attempt in range(1, 6):
        assert media.run_once(
            settings=settings,
            adapter=_Adapter(error=ProviderError("provider_unavailable")),
            scanner=FakeScanner("clean"),
        ) is True
        with Session(db_engine) as session:
            attachment = session.get(
                MessageAttachment,
                (inbound_media_setup["tenant"]["id"], attachment_id),
            )
        assert attachment.fetch_attempt == attempt
        if attempt < 5:
            assert attachment.status == "retrying"
            with db.session() as session:
                row = session.get(
                    MessageAttachment,
                    (inbound_media_setup["tenant"]["id"], attachment_id),
                )
                row.next_retry_at = None
                session.commit()
    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
    assert attachment.status == "failed"
    assert attachment.error_code == "MEDIA_FETCH_EXHAUSTED"


@pytest.mark.parametrize("http_status", [408, 425, 429])
def test_transient_http_failures_are_retried(
    inbound_media_setup,
    db_engine,
    tmp_path,
    http_status,
):
    _, _, attachment_id = _pending_media(db_engine, inbound_media_setup)
    assert media.run_once(
        settings=Settings(
            app_env="test",
            files_private_dir=str(tmp_path / "private"),
        ),
        adapter=_Adapter(
            error=ProviderError(
                f"provider_request_failed_{http_status}",
                http_status=http_status,
            )
        ),
        scanner=FakeScanner("clean"),
    )
    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
    assert attachment.status == "retrying"
    assert attachment.error_code == f"provider_request_failed_{http_status}"
    assert attachment.next_retry_at is not None


def test_worker_scans_existing_quarantine_without_refetching(
    inbound_media_setup,
    db_engine,
    tmp_path,
    caplog,
):
    _, _, attachment_id = _pending_media(db_engine, inbound_media_setup)
    settings = Settings(
        app_env="test",
        files_private_dir=str(tmp_path / "private"),
    )
    adapter = _Adapter(
        ProviderMedia(
            content=b"\x89PNG\r\n\x1a\nimage",
            declared_mime="image/png",
            filename="photo.png",
            provider_media_type="imageMessage",
        )
    )
    assert media.run_once(
        settings=settings,
        adapter=adapter,
        scanner=FakeScanner("clean"),
    )
    adapter.calls.clear()
    assert media.run_once(
        settings=settings,
        adapter=adapter,
        scanner=FakeScanner("clean"),
    )
    assert adapter.calls == []

    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
        file_row = session.get(
            FileRecord,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
    assert attachment.status == "ready"
    assert file_row.status == "ready"
    assert file_row.scan_engine == "fake"
    logs = [
        row for row in caplog.records if getattr(row, "event", None) == "media_attachment"
    ]
    ready_logs = [row for row in logs if row.media_state == "ready"]
    assert len(ready_logs) == 1
    assert ready_logs[0].tenant_id == inbound_media_setup["tenant"]["id"]
    assert ready_logs[0].message_id
    assert ready_logs[0].attachment_id == attachment_id
    assert ready_logs[0].error_code is None
    serialized = repr(ready_logs[0].__dict__)
    assert "photo.png" not in serialized
    assert file_row.storage_key not in serialized
    assert file_row.sha256 not in serialized


def test_infected_media_becomes_rejected_and_bytes_are_removed(
    inbound_media_setup,
    db_engine,
    tmp_path,
):
    _, _, attachment_id = _pending_media(db_engine, inbound_media_setup)
    settings = Settings(
        app_env="test",
        files_private_dir=str(tmp_path / "private"),
    )
    adapter = _Adapter(
        ProviderMedia(
            content=b"\x89PNG\r\n\x1a\ninfected",
            declared_mime="image/png",
            filename="infected.png",
            provider_media_type="imageMessage",
        )
    )
    assert media.run_once(
        settings=settings,
        adapter=adapter,
        scanner=FakeScanner("clean"),
    )
    assert media.run_once(
        settings=settings,
        adapter=_Adapter(),
        scanner=FakeScanner("infected"),
    )
    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
        file_row = session.get(
            FileRecord,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
    assert attachment.status == "rejected"
    assert file_row.status == "rejected"
    assert not (tmp_path / "private" / file_row.storage_key).exists()


def test_infected_media_retries_byte_cleanup_without_rescanning(
    inbound_media_setup,
    db_engine,
    tmp_path,
    monkeypatch,
):
    _, _, attachment_id = _pending_media(db_engine, inbound_media_setup)
    settings = Settings(
        app_env="test",
        files_private_dir=str(tmp_path / "private"),
    )
    assert media.run_once(
        settings=settings,
        adapter=_Adapter(
            ProviderMedia(
                content=b"\x89PNG\r\n\x1a\ninfected",
                declared_mime="image/png",
                filename="infected.png",
                provider_media_type="imageMessage",
            )
        ),
        scanner=FakeScanner("clean"),
    )
    with Session(db_engine) as session:
        file_row = session.get(
            FileRecord,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
    storage_path = tmp_path / "private" / file_row.storage_key
    original_delete = media.LocalPrivateStorage.delete

    def fail_delete(self, storage_key):
        raise OSError("synthetic cleanup outage")

    monkeypatch.setattr(media.LocalPrivateStorage, "delete", fail_delete)
    assert media.run_once(
        settings=settings,
        adapter=_Adapter(),
        scanner=FakeScanner("infected"),
    )
    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
        file_row = session.get(
            FileRecord,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
    assert attachment.status == "retrying"
    assert attachment.error_code == "MEDIA_QUARANTINE_DELETE_FAILED"
    assert file_row.status == "retrying"
    assert storage_path.exists()

    monkeypatch.setattr(media.LocalPrivateStorage, "delete", original_delete)
    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
        attachment.next_retry_at = None
        session.commit()

    def scanner_must_not_run(self, stream):
        raise AssertionError("infected cleanup retry must not rescan bytes")

    monkeypatch.setattr(FakeScanner, "scan", scanner_must_not_run)
    assert media.run_once(
        settings=settings,
        adapter=_Adapter(),
        scanner=FakeScanner("clean"),
    )
    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
        file_row = session.get(
            FileRecord,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
    assert attachment.status == "rejected"
    assert file_row.status == "rejected"
    assert not storage_path.exists()


def test_stale_fetch_does_not_delete_newer_generation_bytes(
    inbound_media_setup,
    db_engine,
    tmp_path,
):
    _, external_id, attachment_id = _pending_media(db_engine, inbound_media_setup)
    settings = Settings(
        app_env="test",
        files_private_dir=str(tmp_path / "private"),
    )
    old_claim = media.claim_next_media_attachment()
    assert old_claim is not None

    newer_storage_key = (
        f"tenants/{inbound_media_setup['tenant']['id']}"
        f"/message-media/{attachment_id}"
    )
    newer_path = tmp_path / "private" / newer_storage_key
    newer_path.parent.mkdir(parents=True, exist_ok=True)
    newer_path.write_bytes(b"newer-media")
    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
        session.add(
            FileRecord(
                tenant_id=inbound_media_setup["tenant"]["id"],
                id=attachment_id,
                purpose="message_attachment",
                storage_key=newer_storage_key,
                filename="newer.png",
                declared_mime="image/png",
                detected_mime="image/png",
                size_bytes=10,
                sha256=hashlib.sha256(b"newer-media").hexdigest(),
                status="ready",
                upload_token_hash=None,
                upload_expires_at=None,
                uploaded_at=attachment.created_at,
                expires_at=None,
                scan_engine="test",
                scan_checked_at=attachment.created_at,
                error_code=None,
                created_by=None,
                created_at=attachment.created_at,
                updated_at=attachment.updated_at,
                version=1,
            )
        )
        session.flush()
        attachment.status = "ready"
        attachment.file_id = attachment_id
        attachment.lease_generation = old_claim.generation + 1
        attachment.lease_until = None
        session.commit()

    assert media.fetch_claim(
        old_claim,
        settings=settings,
        adapter=_Adapter(
            ProviderMedia(
                content=b"\x89PNG\r\n\x1a\nstale",
                declared_mime="image/png",
                filename="stale.png",
                provider_media_type="imageMessage",
            )
        ),
    ) is False
    with Session(db_engine) as session:
        file_row = session.get(
            FileRecord,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
    assert file_row.storage_key == newer_storage_key
    assert newer_path.read_bytes() == b"newer-media"


def test_scan_does_not_revive_a_file_deleted_by_privacy(
    inbound_media_setup,
    db_engine,
    tmp_path,
):
    _, _, attachment_id = _pending_media(db_engine, inbound_media_setup)
    settings = Settings(
        app_env="test",
        files_private_dir=str(tmp_path / "private"),
    )
    assert media.run_once(
        settings=settings,
        adapter=_Adapter(
            ProviderMedia(
                content=b"\x89PNG\r\n\x1a\nimage",
                declared_mime="image/png",
                filename="photo.png",
                provider_media_type="imageMessage",
            )
        ),
        scanner=FakeScanner("clean"),
    )
    scan_claim = media.claim_next_media_attachment()
    assert scan_claim is not None
    with Session(db_engine) as session:
        file_row = session.get(
            FileRecord,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
        file_row.status = "deleted"
        session.commit()

    assert media.scan_claim(
        scan_claim,
        settings=settings,
        scanner=FakeScanner("clean"),
    ) is False
    with Session(db_engine) as session:
        file_row = session.get(
            FileRecord,
            (inbound_media_setup["tenant"]["id"], attachment_id),
        )
    assert file_row.status == "deleted"


def test_expired_fifth_fetch_claim_fails_instead_of_overflowing_attempt(
    inbound_media_setup,
    db_engine,
):
    _, _, attachment_id = _pending_media(db_engine, inbound_media_setup)
    tenant_id = inbound_media_setup["tenant"]["id"]
    with Session(db_engine) as session:
        attachment = session.get(MessageAttachment, (tenant_id, attachment_id))
        attachment.status = "fetching"
        attachment.fetch_attempt = 5
        attachment.lease_generation = 1
        attachment.lease_until = (
            datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
        )
        session.commit()

    assert media.claim_next_media_attachment() is None

    with Session(db_engine) as session:
        attachment = session.get(MessageAttachment, (tenant_id, attachment_id))
    assert attachment.status == "failed"
    assert attachment.error_code == "MEDIA_FETCH_EXHAUSTED"
    assert attachment.fetch_attempt == 5


def test_expired_fifth_scan_claim_fails_instead_of_overflowing_attempt(
    inbound_media_ready,
    db_engine,
):
    setup = inbound_media_ready
    tenant_id = setup["tenant"]["id"]
    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (tenant_id, setup["attachment_id"]),
        )
        file_row = session.get(FileRecord, (tenant_id, setup["file_id"]))
        attachment.status = "scanning"
        attachment.scan_attempt = 5
        attachment.lease_generation = 1
        attachment.lease_until = (
            datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
        )
        file_row.status = "scanning"
        session.commit()

    assert media.claim_next_media_attachment() is None

    with Session(db_engine) as session:
        attachment = session.get(
            MessageAttachment,
            (tenant_id, setup["attachment_id"]),
        )
        file_row = session.get(FileRecord, (tenant_id, setup["file_id"]))
    assert attachment.status == "failed"
    assert attachment.scan_attempt == 5
    assert attachment.error_code == "FILE_SCAN_UNAVAILABLE"
    assert file_row.status == "failed"
    assert file_row.error_code == "FILE_SCAN_UNAVAILABLE"
