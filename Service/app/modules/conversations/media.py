"""F06.02B inbound media fetch and scan lifecycle."""

import hashlib
import os
from dataclasses import dataclass
from datetime import datetime, timedelta

import filetype  # type: ignore[import-untyped]
from sqlalchemy import and_, or_, select

from app import db
from app.core.config import Settings
from app.integrations.providers.base import (
    ProviderAdapter,
    ProviderError,
    ProviderMedia,
)
from app.modules.connections.models import BusinessConnection
from app.modules.conversations.models import Message, MessageAttachment
from app.modules.files.models import FileRecord
from app.modules.files.scanner import MalwareScanner, ScanResult
from app.modules.files.storage import LocalPrivateStorage
from app.modules.identity.models import Tenant
from app.modules.identity.services.common import now

MEDIA_LEASE = timedelta(seconds=60)
MEDIA_RETRY_DELAY = timedelta(seconds=5)
MAX_MEDIA_ATTEMPTS = 5
IMAGE_MIMES = frozenset({"image/jpeg", "image/png", "image/webp"})
DOCUMENT_MIMES = frozenset(
    {
        "application/pdf",
        "text/plain",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-powerpoint",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }
)


@dataclass(frozen=True)
class MediaClaim:
    tenant_id: str
    attachment_id: str
    message_id: str
    generation: int
    instance: str
    provider_message_id: str
    media_type: str
    file_id: str | None


def _detected_mime(content: bytes) -> str | None:
    guessed = filetype.guess(content)
    if guessed is not None:
        return guessed.mime
    if not content or b"\x00" in content:
        return None
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return "text/plain"


def _validated_mime(media_type: str, media: ProviderMedia) -> str | None:
    detected = _detected_mime(media.content)
    allowed = IMAGE_MIMES if media_type == "image" else DOCUMENT_MIMES
    if detected not in allowed or detected != media.declared_mime:
        return None
    return detected


def _safe_filename(value: str | None, detected_mime: str, media_type: str) -> str:
    fallback = f"{media_type}.bin"
    if not value:
        return fallback
    cleaned = value.replace("\\", "/").rsplit("/", 1)[-1].replace("\x00", "").strip()
    if not cleaned:
        return fallback
    if "." not in cleaned:
        extension = {
            "image/jpeg": ".jpg",
            "image/png": ".png",
            "image/webp": ".webp",
            "application/pdf": ".pdf",
            "text/plain": ".txt",
        }.get(detected_mime, ".bin")
        cleaned = f"{cleaned}{extension}"
    return cleaned[:255]


def _claimable(current: datetime):
    return or_(
        MessageAttachment.status == "pending_fetch",
        and_(
            MessageAttachment.status == "retrying",
            or_(
                MessageAttachment.next_retry_at.is_(None),
                MessageAttachment.next_retry_at <= current,
            ),
        ),
        and_(
            MessageAttachment.status.in_(("fetching", "scanning")),
            MessageAttachment.lease_until.is_not(None),
            MessageAttachment.lease_until <= current,
        ),
    )


def claim_next_media_attachment() -> MediaClaim | None:
    current = now()
    with db.session() as session:
        row = session.execute(
            select(MessageAttachment, Message)
            .join(
                Message,
                and_(
                    Message.tenant_id == MessageAttachment.tenant_id,
                    Message.id == MessageAttachment.message_id,
                ),
            )
            .where(_claimable(current))
            .order_by(
                MessageAttachment.next_retry_at,
                MessageAttachment.created_at,
                MessageAttachment.id,
            )
            .with_for_update(skip_locked=True)
            .limit(1)
        ).one_or_none()
        if row is None:
            return None
        attachment, message = row
        tenant = session.get(Tenant, attachment.tenant_id)
        if tenant is None or tenant.status != "active":
            attachment.status = "failed"
            attachment.error_code = "TENANT_NOT_ACTIVE"
            attachment.updated_at = current
            attachment.version += 1
            session.commit()
            return None
        connection = session.get(
            BusinessConnection,
            (attachment.tenant_id, message.connection_id),
        )
        if connection is None or not message.external_message_id:
            attachment.status = "failed"
            attachment.error_code = "MEDIA_SOURCE_INVALID"
            attachment.updated_at = current
            attachment.version += 1
            session.commit()
            return None
        if attachment.file_id is None:
            if connection.status != "active":
                attachment.status = "failed"
                attachment.error_code = "CONNECTION_NOT_ACTIVE"
                attachment.updated_at = current
                attachment.version += 1
                session.commit()
                return None
            attachment.fetch_attempt += 1
            attachment.status = "fetching"
        else:
            file_row = session.execute(
                select(FileRecord)
                .where(
                    FileRecord.tenant_id == attachment.tenant_id,
                    FileRecord.id == attachment.file_id,
                )
                .with_for_update()
            ).scalar_one_or_none()
            if (
                file_row is None
                or file_row.status == "deleted"
                or file_row.status not in {"quarantined", "retrying", "scanning"}
            ):
                attachment.status = "failed"
                attachment.error_code = "MEDIA_FILE_DELETED"
                attachment.updated_at = current
                attachment.version += 1
                session.commit()
                return None
            attachment.scan_attempt += 1
            attachment.status = "scanning"
            file_row.status = "scanning"
            file_row.updated_at = current
            file_row.version += 1
        attachment.lease_generation += 1
        attachment.lease_until = current + MEDIA_LEASE
        attachment.next_retry_at = None
        attachment.updated_at = current
        attachment.version += 1
        session.commit()
        return MediaClaim(
            tenant_id=attachment.tenant_id,
            attachment_id=attachment.id,
            message_id=message.id,
            generation=attachment.lease_generation,
            instance=connection.external_business_id or "",
            provider_message_id=message.external_message_id,
            media_type=attachment.media_type,
            file_id=attachment.file_id,
        )


def _retry_fetch(claim: MediaClaim, code: str) -> None:
    current = now()
    with db.session() as session:
        attachment = session.execute(
            select(MessageAttachment)
            .where(
                MessageAttachment.tenant_id == claim.tenant_id,
                MessageAttachment.id == claim.attachment_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if (
            attachment is None
            or attachment.status != "fetching"
            or attachment.lease_generation != claim.generation
        ):
            return
        if attachment.fetch_attempt >= MAX_MEDIA_ATTEMPTS:
            attachment.status = "failed"
            attachment.error_code = "MEDIA_FETCH_EXHAUSTED"
            attachment.next_retry_at = None
        else:
            attachment.status = "retrying"
            attachment.error_code = code
            attachment.next_retry_at = current + MEDIA_RETRY_DELAY
        attachment.lease_until = None
        attachment.updated_at = current
        attachment.version += 1
        session.commit()


def _fail_validation(claim: MediaClaim, code: str) -> None:
    current = now()
    with db.session() as session:
        attachment = session.execute(
            select(MessageAttachment)
            .where(
                MessageAttachment.tenant_id == claim.tenant_id,
                MessageAttachment.id == claim.attachment_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if (
            attachment is None
            or attachment.status != "fetching"
            or attachment.lease_generation != claim.generation
        ):
            return
        attachment.status = "failed"
        attachment.file_id = None
        attachment.error_code = code
        attachment.next_retry_at = None
        attachment.lease_until = None
        attachment.updated_at = current
        attachment.version += 1
        session.commit()


def _write_quarantine(
    storage_key: str,
    content: bytes,
    settings: Settings,
) -> str:
    storage = LocalPrivateStorage(settings.files_private_dir)
    temporary = storage.temporary_upload_path(storage_key)
    try:
        with temporary.open("wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        storage.commit_quarantine(storage_key)
    except Exception:
        storage.delete(storage_key)
        raise
    return storage_key


def _finish_fetch(
    claim: MediaClaim,
    media: ProviderMedia,
    *,
    detected_mime: str,
    settings: Settings,
) -> bool:
    storage_key = (
        f"tenants/{claim.tenant_id}/message-media/"
        f"{claim.attachment_id}-{claim.generation}"
    )
    storage_key = _write_quarantine(
        storage_key,
        content=media.content,
        settings=settings,
    )
    current = now()
    try:
        with db.session() as session:
            attachment = session.execute(
                select(MessageAttachment)
                .where(
                    MessageAttachment.tenant_id == claim.tenant_id,
                    MessageAttachment.id == claim.attachment_id,
                )
                .with_for_update()
            ).scalar_one_or_none()
            message = session.execute(
                select(Message)
                .where(
                    Message.tenant_id == claim.tenant_id,
                    Message.id == claim.message_id,
                )
                .with_for_update()
            ).scalar_one_or_none()
            if (
                attachment is None
                or message is None
                or attachment.status != "fetching"
                or attachment.lease_generation != claim.generation
            ):
                session.rollback()
                LocalPrivateStorage(settings.files_private_dir).delete(storage_key)
                return False
            file_row = FileRecord(
                tenant_id=claim.tenant_id,
                id=claim.attachment_id,
                purpose="message_attachment",
                storage_key=storage_key,
                filename=_safe_filename(
                    media.filename,
                    detected_mime,
                    claim.media_type,
                ),
                declared_mime=media.declared_mime,
                detected_mime=detected_mime,
                size_bytes=len(media.content),
                sha256=hashlib.sha256(media.content).hexdigest(),
                status="quarantined",
                upload_token_hash=None,
                upload_expires_at=None,
                uploaded_at=current,
                expires_at=None,
                scan_engine=None,
                scan_checked_at=None,
                error_code=None,
                created_by=None,
                created_at=current,
                updated_at=current,
                version=1,
            )
            session.add(file_row)
            session.flush()
            attachment.file_id = file_row.id
            attachment.status = "scanning"
            attachment.lease_until = current
            attachment.error_code = None
            attachment.updated_at = current
            attachment.version += 1
            message.file_id = file_row.id
            message.updated_at = current
            message.version += 1
            session.commit()
            return True
    except Exception:
        LocalPrivateStorage(settings.files_private_dir).delete(storage_key)
        raise


def fetch_claim(
    claim: MediaClaim,
    *,
    settings: Settings,
    adapter: ProviderAdapter,
) -> bool:
    try:
        provider_media = adapter.fetch_inbound_media(
            claim.instance,
            claim.provider_message_id,
            max_bytes=settings.file_upload_max_bytes,
        )
    except ProviderError as exc:
        if exc.code == "provider_media_too_large":
            _fail_validation(claim, "MEDIA_TOO_LARGE")
            return True
        if (
            exc.http_status is not None
            and 400 <= exc.http_status < 500
            and exc.http_status != 408
        ):
            _fail_validation(claim, "MEDIA_FETCH_REJECTED")
            return True
        _retry_fetch(claim, exc.code)
        return True
    except Exception:
        _retry_fetch(claim, "MEDIA_FETCH_UNAVAILABLE")
        return True
    if len(provider_media.content) > settings.file_upload_max_bytes:
        _fail_validation(claim, "MEDIA_TOO_LARGE")
        return True
    detected_mime = _validated_mime(claim.media_type, provider_media)
    if detected_mime is None:
        _fail_validation(claim, "MEDIA_TYPE_NOT_ALLOWED")
        return True
    return _finish_fetch(
        claim,
        provider_media,
        detected_mime=detected_mime,
        settings=settings,
    )


def _finish_scan(
    claim: MediaClaim,
    *,
    result: ScanResult,
    settings: Settings,
) -> bool:
    current = now()
    delete_bytes = False
    storage_key = ""
    with db.session() as session:
        attachment = session.execute(
            select(MessageAttachment)
            .where(
                MessageAttachment.tenant_id == claim.tenant_id,
                MessageAttachment.id == claim.attachment_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        file_row = session.execute(
            select(FileRecord)
            .where(
                FileRecord.tenant_id == claim.tenant_id,
                FileRecord.id == claim.file_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if (
            attachment is None
            or file_row is None
            or attachment.status != "scanning"
            or attachment.lease_generation != claim.generation
            or file_row.status != "scanning"
        ):
            return False
        storage_key = file_row.storage_key
        file_row.scan_engine = result.engine
        file_row.scan_checked_at = current
        file_row.updated_at = current
        file_row.version += 1
        attachment.lease_until = None
        attachment.updated_at = current
        attachment.version += 1
        if result.status == "clean":
            file_row.status = "ready"
            file_row.error_code = None
            attachment.status = "ready"
            attachment.error_code = None
            attachment.next_retry_at = None
        elif result.status == "infected":
            file_row.status = "rejected"
            file_row.error_code = "FILE_INFECTED"
            attachment.status = "rejected"
            attachment.error_code = "FILE_INFECTED"
            attachment.next_retry_at = None
            delete_bytes = True
        else:
            code = result.error_code or "FILE_SCAN_UNAVAILABLE"
            file_row.error_code = code
            attachment.error_code = code
            if attachment.scan_attempt >= MAX_MEDIA_ATTEMPTS:
                file_row.status = "failed"
                attachment.status = "failed"
                attachment.next_retry_at = None
            else:
                file_row.status = "retrying"
                attachment.status = "retrying"
                attachment.next_retry_at = current + MEDIA_RETRY_DELAY
        session.commit()
    if delete_bytes:
        try:
            LocalPrivateStorage(settings.files_private_dir).delete(storage_key)
        except (FileNotFoundError, OSError):
            pass
    return True


def scan_claim(
    claim: MediaClaim,
    *,
    settings: Settings,
    scanner: MalwareScanner,
) -> bool:
    try:
        with db.session() as session:
            expected_size, expected_hash, storage_key = session.execute(
                select(
                    FileRecord.size_bytes,
                    FileRecord.sha256,
                    FileRecord.storage_key,
                ).where(
                    FileRecord.tenant_id == claim.tenant_id,
                    FileRecord.id == claim.file_id,
                )
            ).one()
        digest = hashlib.sha256()
        actual_size = 0
        storage = LocalPrivateStorage(settings.files_private_dir)
        with storage.open_quarantine(storage_key) as stream:
            while chunk := stream.read(1024 * 1024):
                actual_size += len(chunk)
                digest.update(chunk)
        if actual_size != expected_size or digest.hexdigest() != expected_hash:
            result = ScanResult(
                status="error",
                error_code="FILE_HASH_MISMATCH",
                engine="storage",
            )
        else:
            with storage.open_quarantine(storage_key) as stream:
                result = scanner.scan(stream)
    except Exception:
        result = ScanResult(
            status="error",
            error_code="FILE_SCAN_UNAVAILABLE",
            engine="storage",
        )
    return _finish_scan(claim, result=result, settings=settings)


def run_once(
    *,
    settings: Settings,
    adapter: ProviderAdapter,
    scanner: MalwareScanner,
) -> bool:
    claim = claim_next_media_attachment()
    if claim is None:
        return False
    if claim.file_id is None:
        return fetch_claim(claim, settings=settings, adapter=adapter)
    return scan_claim(claim, settings=settings, scanner=scanner)
