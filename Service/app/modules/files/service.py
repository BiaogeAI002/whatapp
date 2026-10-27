"""Tenant-bound upload intents and one-time private quarantine writes."""

import hashlib
import json
import os
import uuid
from collections.abc import AsyncIterable
from datetime import timedelta
from pathlib import Path
from typing import Any

import filetype  # type: ignore[import-untyped]
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.core.errors import INVALID_REQUEST, STATE_CONFLICT
from app.modules.developer.models import IdempotencyRecord
from app.modules.files import schemas as sch
from app.modules.files.models import FileRecord
from app.modules.files.storage import LocalPrivateStorage
from app.modules.identity import security as sec
from app.modules.identity.services.common import ServiceError, iso, now

FILE_TOO_LARGE = "FILE_TOO_LARGE"
FILE_TYPE_NOT_ALLOWED = "FILE_TYPE_NOT_ALLOWED"
UPLOAD_TOKEN_INVALID = "UPLOAD_TOKEN_INVALID"
UPLOAD_TOKEN_EXPIRED = "UPLOAD_TOKEN_EXPIRED"
UPLOAD_LENGTH_MISMATCH = "UPLOAD_LENGTH_MISMATCH"

_INTENT_OPERATION = "file.upload_intent.create"
_INTENT_LIFETIME = timedelta(minutes=15)
_IDEMPOTENCY_LIFETIME = timedelta(hours=24)
_CHUNK_SIZE = 1024 * 1024


def _request_hash(body: sch.UploadIntentRequest) -> str:
    encoded = json.dumps(
        {
            "filename": body.filename,
            "mime": body.mime,
            "size_bytes": body.size_bytes,
            "purpose": body.purpose,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _storage_key(tenant_id: str, file_id: str) -> str:
    return f"tenants/{tenant_id}/quarantine/{file_id}"


def _upload_url(token: str) -> str:
    return f"/api/v1/file-uploads/{token}"


def _intent_view(row: FileRecord, token: str) -> dict[str, Any]:
    return {
        "file_id": row.id,
        "upload_url": _upload_url(token),
        "expires_at": iso(row.upload_expires_at),
        "version": row.version,
    }


def _idempotency_record(
    session: Session,
    tenant_id: str,
    member_id: str,
    key: str,
    *,
    request_hash: str,
    current: bool = False,
) -> IdempotencyRecord | None:
    lookup = select(IdempotencyRecord).where(
        IdempotencyRecord.tenant_id == tenant_id,
        IdempotencyRecord.actor_type == "member",
        IdempotencyRecord.actor_id == member_id,
        IdempotencyRecord.operation == _INTENT_OPERATION,
        IdempotencyRecord.key == key,
    )
    row = (
        session.execute(lookup.with_for_update()).scalar_one_or_none()
        if current
        else session.execute(lookup).scalar_one_or_none()
    )
    if row is None:
        return None
    if not current:
        row = session.execute(lookup.with_for_update()).scalar_one_or_none()
        if row is None:
            return None
    if row.expires_at <= now():
        session.delete(row)
        session.flush()
        return None
    if row.request_hash != request_hash:
        raise ServiceError(
            STATE_CONFLICT,
            "Idempotency-Key 已用于不同请求",
            status_code=409,
        )
    return row


def _rotate_pending_intent(
    session: Session,
    row: FileRecord,
) -> dict[str, Any]:
    if row.status != "pending_upload":
        raise ServiceError(
            STATE_CONFLICT,
            "该幂等请求的上传凭据已使用，请读取文件状态",
            status_code=409,
        )
    token = sec.new_session_token()
    timestamp = now()
    row.upload_token_hash = sec.token_hash(token)
    row.upload_expires_at = timestamp + _INTENT_LIFETIME
    row.updated_at = timestamp
    row.version += 1
    session.commit()
    return _intent_view(row, token)


def create_upload_intent(
    tenant_id: str,
    member_id: str,
    body: sch.UploadIntentRequest,
    *,
    idempotency_key: str,
    settings: Settings | None = None,
) -> tuple[dict[str, Any], bool]:
    resolved = settings or Settings()
    # rev21 只开放联系人导入：声明范围、字节上限和允许格式必须在创建凭据前收口。
    if body.size_bytes > resolved.file_upload_max_bytes:
        raise ServiceError(FILE_TOO_LARGE, "文件超过 10 MiB", status_code=400)
    if body.mime not in sch.ALLOWED_UPLOAD_MIMES:
        raise ServiceError(
            FILE_TYPE_NOT_ALLOWED,
            "仅允许 CSV、XLS 或 XLSX 联系人文件",
            status_code=400,
        )

    request_hash = _request_hash(body)
    with db.session() as session:
        existing = _idempotency_record(
            session,
            tenant_id,
            member_id,
            idempotency_key,
            request_hash=request_hash,
        )
        if existing is not None:
            if existing.resource_id is None:
                raise ServiceError(STATE_CONFLICT, "幂等结果已失效", status_code=409)
            file_row = session.get(FileRecord, (tenant_id, existing.resource_id))
            if file_row is None:
                raise ServiceError(STATE_CONFLICT, "幂等结果已失效", status_code=409)
            # 明文上传 token 不落库；响应丢失后的安全重试保留同一 File，但轮换旧凭据。
            return _rotate_pending_intent(session, file_row), False

        timestamp = now()
        file_id = str(uuid.uuid4())
        token = sec.new_session_token()
        file_row = FileRecord(
            tenant_id=tenant_id,
            id=file_id,
            purpose=body.purpose,
            storage_key=_storage_key(tenant_id, file_id),
            filename=body.filename,
            declared_mime=body.mime,
            detected_mime=None,
            size_bytes=body.size_bytes,
            sha256=None,
            status="pending_upload",
            upload_token_hash=sec.token_hash(token),
            upload_expires_at=timestamp + _INTENT_LIFETIME,
            uploaded_at=None,
            expires_at=None,
            scan_engine=None,
            scan_checked_at=None,
            error_code=None,
            created_by=member_id,
            created_at=timestamp,
            updated_at=timestamp,
            version=1,
        )
        session.add(file_row)
        session.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                actor_type="member",
                actor_id=member_id,
                operation=_INTENT_OPERATION,
                key=idempotency_key,
                request_hash=request_hash,
                resource_id=file_id,
                http_status=201,
                expires_at=timestamp + _IDEMPOTENCY_LIFETIME,
                created_at=timestamp,
                updated_at=timestamp,
                version=1,
            )
        )
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            existing = _idempotency_record(
                session,
                tenant_id,
                member_id,
                idempotency_key,
                request_hash=request_hash,
                current=True,
            )
            if existing is not None and existing.resource_id is not None:
                file_row = session.get(FileRecord, (tenant_id, existing.resource_id))
                if file_row is not None:
                    return _rotate_pending_intent(session, file_row), False
            raise ServiceError(
                STATE_CONFLICT,
                "上传意图创建冲突",
                status_code=409,
            ) from exc
        return _intent_view(file_row, token), True


def _detect_mime(prefix: bytes) -> str | None:
    guessed = filetype.guess(prefix)
    if guessed is not None:
        return guessed.mime
    if not prefix or b"\x00" in prefix:
        return None
    try:
        text = prefix.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    first_line = text.splitlines()[0] if text.splitlines() else text
    if any(delimiter in first_line for delimiter in (",", "\t", ";")):
        return "text/csv"
    return None


async def store_upload(
    tenant_id: str,
    member_id: str,
    token: str,
    chunks: AsyncIterable[bytes],
    *,
    content_length: int | None,
    settings: Settings | None = None,
) -> None:
    resolved = settings or Settings()
    storage = LocalPrivateStorage(resolved.files_private_dir)
    token_hash = sec.token_hash(token)

    with db.session() as session:
        # 上传事务锁定创建人、租户和未消费凭据，跨租户、重放和并发抢占统一收敛到同一行状态。
        file_row = session.execute(
            select(FileRecord)
            .where(
                FileRecord.tenant_id == tenant_id,
                FileRecord.created_by == member_id,
                FileRecord.upload_token_hash == token_hash,
                FileRecord.status == "pending_upload",
            )
            .with_for_update()
        ).scalar_one_or_none()
        if file_row is None:
            raise ServiceError(
                UPLOAD_TOKEN_INVALID,
                "上传凭据无效或已使用",
                status_code=404,
            )
        if file_row.upload_expires_at <= now():
            raise ServiceError(
                UPLOAD_TOKEN_EXPIRED,
                "上传凭据已过期",
                status_code=410,
            )
        if content_length is None:
            raise ServiceError(
                INVALID_REQUEST,
                "缺少 Content-Length",
                status_code=400,
            )
        if content_length != file_row.size_bytes:
            code = (
                FILE_TOO_LARGE
                if content_length > file_row.size_bytes
                else UPLOAD_LENGTH_MISMATCH
            )
            status_code = 413 if content_length > file_row.size_bytes else 400
            raise ServiceError(code, "Content-Length 与上传意图不一致", status_code=status_code)

        temporary = storage.temporary_upload_path(file_row.storage_key)
        digest = hashlib.sha256()
        prefix = bytearray()
        received = 0
        try:
            with Path(temporary).open("wb") as stream:
                # 请求体一次写入隔离区临时文件，同时计算 SHA-256 与真实字节数。
                async for chunk in chunks:
                    if not chunk:
                        continue
                    received += len(chunk)
                    if received > resolved.file_upload_max_bytes:
                        raise ServiceError(
                            FILE_TOO_LARGE,
                            "文件超过 10 MiB",
                            status_code=413,
                        )
                    digest.update(chunk)
                    if len(prefix) < _CHUNK_SIZE:
                        prefix.extend(chunk[: _CHUNK_SIZE - len(prefix)])
                    stream.write(chunk)
                if received != content_length or received != file_row.size_bytes:
                    code = (
                        FILE_TOO_LARGE
                        if received > resolved.file_upload_max_bytes
                        else UPLOAD_LENGTH_MISMATCH
                    )
                    raise ServiceError(
                        code,
                        "实际字节数与上传意图不一致",
                        status_code=413 if code == FILE_TOO_LARGE else 400,
                    )
                # 客户端 MIME 只是声明；落为 quarantined 前以字节前缀探测结果再次判定。
                detected_mime = _detect_mime(bytes(prefix))
                if detected_mime != file_row.declared_mime:
                    raise ServiceError(
                        FILE_TYPE_NOT_ALLOWED,
                        "文件内容与声明的 CSV/XLS/XLSX 类型不一致",
                        status_code=400,
                    )
                stream.flush()
                os.fsync(stream.fileno())

            # 只有长度、哈希计算和类型探测全部通过后才原子移入隔离区，再清除一次性凭据。
            storage.commit_quarantine(file_row.storage_key)
            timestamp = now()
            file_row.status = "quarantined"
            file_row.sha256 = digest.hexdigest()
            file_row.detected_mime = detected_mime
            file_row.upload_token_hash = None
            file_row.uploaded_at = timestamp
            file_row.updated_at = timestamp
            file_row.version += 1
            session.commit()
        except Exception:
            session.rollback()
            # 中断、超限或类型不符都不能留下半写对象；token 保持待上传，合法重试仍可使用。
            storage.delete(file_row.storage_key)
            raise
