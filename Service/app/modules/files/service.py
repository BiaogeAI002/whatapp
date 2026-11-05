"""Tenant-bound upload intents and one-time private quarantine writes."""

import hashlib
import json
import os
import uuid
from collections.abc import AsyncIterable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import filetype  # type: ignore[import-untyped]
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.core.errors import (
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VERSION_CONFLICT,
)
from app.modules.developer.models import IdempotencyRecord
from app.modules.exports.models import ExportJob
from app.modules.files import schemas as sch
from app.modules.files.models import FileRecord
from app.modules.files.references import (
    file_reference_map,
    list_file_references,
)
from app.modules.files.retention import retention_delete_error
from app.modules.files.scanner import (
    ClamAVScanner,
    MalwareScanner,
    ScanResult,
)
from app.modules.files.storage import LocalPrivateStorage, StorageSecurityError
from app.modules.identity import security as sec
from app.modules.identity.models import JobRun, Membership, Tenant
from app.modules.identity.repository import (
    created_at_cursor_page,
    permissions,
)
from app.modules.identity.services import job_cancel as job_cancel_svc
from app.modules.identity.services import jobs as job_svc
from app.modules.identity.services.common import ServiceError, iso, now

FILE_TOO_LARGE = "FILE_TOO_LARGE"
FILE_TYPE_NOT_ALLOWED = "FILE_TYPE_NOT_ALLOWED"
UPLOAD_TOKEN_INVALID = "UPLOAD_TOKEN_INVALID"
UPLOAD_TOKEN_EXPIRED = "UPLOAD_TOKEN_EXPIRED"
UPLOAD_LENGTH_MISMATCH = "UPLOAD_LENGTH_MISMATCH"
FILE_HASH_MISMATCH = "FILE_HASH_MISMATCH"
FILE_NOT_UPLOADED = "FILE_NOT_UPLOADED"
FILE_STORAGE_UNAVAILABLE = "FILE_STORAGE_UNAVAILABLE"
FILE_INFECTED = "FILE_INFECTED"
FILE_SCAN_UNAVAILABLE = "FILE_SCAN_UNAVAILABLE"
FILE_PERMISSION_REVOKED = "FILE_PERMISSION_REVOKED"
FILE_STATE_CONFLICT = "FILE_STATE_CONFLICT"
RESOURCE_IN_USE = "RESOURCE_IN_USE"

_INTENT_OPERATION = "file.upload_intent.create"
_DELETE_OPERATION = "file.delete"
_INTENT_LIFETIME = timedelta(minutes=15)
_IDEMPOTENCY_LIFETIME = timedelta(hours=24)
_CHUNK_SIZE = 1024 * 1024
_SCAN_LEASE = timedelta(seconds=60)
_SCAN_RETRY_DELAY = timedelta(seconds=5)
_SCAN_MAX_ATTEMPTS = 3
_DELETE_LEASE = timedelta(seconds=60)
_FILE_NOT_FOUND = "文件不存在"


def stage_generated_file(
    session: Session,
    tenant_id: str,
    member_id: str,
    *,
    purpose: str,
    filename: str,
    content: bytes,
    expires_at: datetime,
    suffix: str,
    declared_mime: str,
    detected_mime: str,
    scan_engine: str,
    settings: Settings,
) -> FileRecord:
    """Write a generated private object and stage its tenant-scoped metadata."""

    timestamp = now()
    file_id = str(uuid.uuid4())
    if not suffix.startswith(".") or "/" in suffix:
        raise ValueError("generated file suffix must be a local extension")
    storage_key = f"tenants/{tenant_id}/exports/{file_id}{suffix}"
    storage = LocalPrivateStorage(settings.files_private_dir)
    try:
        temporary = storage.temporary_upload_path(storage_key)
        with temporary.open("wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        storage.commit_quarantine(storage_key)
    except Exception:
        storage.delete(storage_key)
        raise
    row = FileRecord(
        tenant_id=tenant_id,
        id=file_id,
        purpose=purpose,
        storage_key=storage_key,
        filename=filename,
        declared_mime=declared_mime,
        detected_mime=detected_mime,
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        status="ready",
        upload_token_hash=None,
        upload_expires_at=None,
        uploaded_at=timestamp,
        expires_at=expires_at,
        scan_engine=scan_engine,
        scan_checked_at=timestamp,
        error_code=None,
        created_by=member_id,
        created_at=timestamp,
        updated_at=timestamp,
        version=1,
    )
    session.add(row)
    try:
        session.flush()
    except Exception:
        storage.delete(storage_key)
        raise
    return row


def stage_generated_export_file(
    session: Session,
    tenant_id: str,
    member_id: str,
    *,
    filename: str,
    content: bytes,
    expires_at: datetime,
    settings: Settings,
) -> FileRecord:
    """Compatibility wrapper for existing CSV export callers."""

    return stage_generated_file(
        session,
        tenant_id,
        member_id,
        purpose="export",
        filename=filename,
        content=content,
        expires_at=expires_at,
        suffix=".csv",
        declared_mime="text/csv",
        detected_mime="text/csv",
        scan_engine="internal_csv",
        settings=settings,
    )


def delete_generated_export_file(
    storage_key: str,
    settings: Settings,
) -> None:
    """Best-effort cleanup for a generated File after a failed DB transaction."""

    try:
        LocalPrivateStorage(settings.files_private_dir).delete(storage_key)
    except (OSError, StorageSecurityError):
        pass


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
    if row.upload_expires_at is None:
        raise ServiceError(
            STATE_CONFLICT,
            "上传凭据状态异常",
            status_code=409,
        )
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
    operation: str = _INTENT_OPERATION,
    request_hash: str,
    current: bool = False,
) -> IdempotencyRecord | None:
    lookup = select(IdempotencyRecord).where(
        IdempotencyRecord.tenant_id == tenant_id,
        IdempotencyRecord.actor_type == "member",
        IdempotencyRecord.actor_id == member_id,
        IdempotencyRecord.operation == operation,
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


def _delete_request_hash(file_id: str, expected_version: int) -> str:
    encoded = json.dumps(
        {
            "file_id": file_id,
            "expected_version": expected_version,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


def _latest_delete_job(
    session: Session,
    tenant_id: str,
    file_id: str,
    *,
    statuses: tuple[str, ...] | None = None,
) -> JobRun | None:
    statement = (
        select(JobRun)
        .where(
            JobRun.tenant_id == tenant_id,
            JobRun.kind == "file_delete",
            JobRun.resource_type == "file",
            JobRun.resource_id == file_id,
        )
    )
    if statuses is not None:
        statement = statement.where(JobRun.status.in_(statuses))
    return session.execute(
        statement
        .order_by(JobRun.created_at.desc(), JobRun.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def request_file_deletion(
    tenant_id: str,
    member_id: str,
    file_id: str,
    *,
    expected_version: int,
    idempotency_key: str,
) -> dict[str, Any]:
    current = now()
    request_hash = _delete_request_hash(file_id, expected_version)
    with db.session() as session:
        file_row = session.execute(
            select(FileRecord)
            .where(
                FileRecord.tenant_id == tenant_id,
                FileRecord.id == file_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if file_row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _FILE_NOT_FOUND, status_code=404)

        existing_record = _idempotency_record(
            session,
            tenant_id,
            member_id,
            idempotency_key,
            operation=_DELETE_OPERATION,
            request_hash=request_hash,
        )
        if existing_record is not None:
            if existing_record.resource_id is None:
                raise ServiceError(STATE_CONFLICT, "删除幂等结果已失效", status_code=409)
            job = session.get(JobRun, (tenant_id, existing_record.resource_id))
            if job is None:
                raise ServiceError(STATE_CONFLICT, "删除作业已失效", status_code=409)
            return job_svc.get_job(tenant_id, job.id)

        if file_row.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "版本冲突", status_code=409)

        if file_row.status == "deleted":
            latest_job = _latest_delete_job(
                session,
                tenant_id,
                file_id,
                statuses=("succeeded",),
            )
            if latest_job is not None:
                return job_svc.get_job(tenant_id, latest_job.id)
            latest_job = JobRun(
                tenant_id=tenant_id,
                kind="file_delete",
                resource_type="file",
                resource_id=file_id,
                initiator_type="member",
                initiator_id=member_id,
                expected_resource_version=expected_version,
                result_resource_type="file",
                result_resource_id=file_id,
                status="succeeded",
                processed=1,
                succeeded=1,
                failed=0,
                attempt=1,
                created_at=current,
                updated_at=current,
                version=2,
            )
            session.add(latest_job)
            session.flush()
        elif file_row.status not in {"ready", "rejected", "failed"}:
            raise ServiceError(
                FILE_STATE_CONFLICT,
                "文件仍在处理中，不能删除",
                status_code=409,
            )
        else:
            references = list_file_references(session, tenant_id, file_id)
            if references:
                raise ServiceError(
                    RESOURCE_IN_USE,
                    "文件仍被业务记录引用",
                    status_code=409,
                    details=references,
                )
            latest_job = _latest_delete_job(
                session,
                tenant_id,
                file_id,
                statuses=("pending", "running", "retrying"),
            )
            if latest_job is None:
                latest_job = JobRun(
                    tenant_id=tenant_id,
                    kind="file_delete",
                    resource_type="file",
                    resource_id=file_id,
                    initiator_type="member",
                    initiator_id=member_id,
                    expected_resource_version=expected_version,
                    status="pending",
                    processed=0,
                    succeeded=0,
                    failed=0,
                    attempt=0,
                    created_at=current,
                    updated_at=current,
                    version=1,
                )
                session.add(latest_job)
                session.flush()

        session.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                actor_type="member",
                actor_id=member_id,
                operation=_DELETE_OPERATION,
                key=idempotency_key,
                request_hash=request_hash,
                resource_id=latest_job.id,
                http_status=202,
                expires_at=current + _IDEMPOTENCY_LIFETIME,
                created_at=current,
                updated_at=current,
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
                operation=_DELETE_OPERATION,
                request_hash=request_hash,
                current=True,
            )
            if existing is not None and existing.resource_id is not None:
                return job_svc.get_job(tenant_id, existing.resource_id)
            raise ServiceError(STATE_CONFLICT, "删除请求冲突", status_code=409) from exc
        return job_svc.get_job(tenant_id, latest_job.id)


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
        if file_row.upload_expires_at is None:
            raise ServiceError(
                STATE_CONFLICT,
                "上传凭据状态异常",
                status_code=409,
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


def _file_view(
    row: FileRecord,
    *,
    references: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    return {
        "id": row.id,
        "purpose": row.purpose,
        "filename": row.filename,
        "declared_mime": row.declared_mime,
        "detected_mime": row.detected_mime,
        "size_bytes": row.size_bytes,
        "sha256": row.sha256,
        "status": row.status,
        "scan_engine": row.scan_engine,
        "scan_checked_at": iso(row.scan_checked_at) if row.scan_checked_at else None,
        "error_code": row.error_code,
        "references": references or [],
        "expires_at": iso(row.expires_at) if row.expires_at else None,
        "created_at": iso(row.created_at),
        "updated_at": iso(row.updated_at),
        "version": row.version,
    }


def _quarantine_digest(storage_key: str, settings: Settings) -> tuple[int, str]:
    storage = LocalPrivateStorage(settings.files_private_dir)
    digest = hashlib.sha256()
    size = 0
    with storage.open_quarantine(storage_key) as stream:
        while chunk := stream.read(_CHUNK_SIZE):
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def complete_file(
    tenant_id: str,
    member_id: str,
    file_id: str,
    body: sch.CompleteFileRequest,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    resolved = settings or Settings()
    current = now()
    with db.session() as session:
        file_row = session.execute(
            select(FileRecord)
            .where(
                FileRecord.tenant_id == tenant_id,
                FileRecord.id == file_id,
                FileRecord.created_by == member_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if file_row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _FILE_NOT_FOUND, status_code=404)
        if file_row.status == "pending_upload":
            raise ServiceError(FILE_NOT_UPLOADED, "文件尚未完成上传", status_code=409)
        if file_row.sha256 is None or body.sha256 != file_row.sha256:
            raise ServiceError(FILE_HASH_MISMATCH, "文件 SHA-256 不一致", status_code=409)

        if file_row.status == "quarantined":
            # complete 不只相信上传时记录，必须重新读取隔离对象并核对大小与 SHA-256。
            try:
                actual_size, actual_hash = _quarantine_digest(
                    file_row.storage_key,
                    resolved,
                )
            except (FileNotFoundError, OSError) as exc:
                raise ServiceError(
                    FILE_STORAGE_UNAVAILABLE,
                    "隔离文件暂不可读取",
                    status_code=409,
                ) from exc
            if actual_size != file_row.size_bytes or actual_hash != file_row.sha256:
                raise ServiceError(
                    FILE_HASH_MISMATCH,
                    "隔离文件完整性校验失败",
                    status_code=409,
                )

            file_row.status = "scanning"
            file_row.updated_at = current
            file_row.version += 1
            job = JobRun(
                tenant_id=tenant_id,
                kind="file_scan",
                resource_type="file",
                resource_id=file_id,
                initiator_type="member",
                initiator_id=member_id,
                expected_resource_version=file_row.version,
                status="pending",
                processed=0,
                succeeded=0,
                failed=0,
                attempt=0,
                created_at=current,
                updated_at=current,
                version=1,
            )
            session.add(job)
            session.commit()
            return job_svc.get_job(tenant_id, job.id)

        existing_job = session.execute(
            select(JobRun)
            .where(
                JobRun.tenant_id == tenant_id,
                JobRun.kind == "file_scan",
                JobRun.resource_type == "file",
                JobRun.resource_id == file_id,
            )
            .order_by(JobRun.created_at.desc(), JobRun.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if existing_job is None:
            raise ServiceError(STATE_CONFLICT, "文件扫描作业已失效", status_code=409)
        return job_svc.get_job(tenant_id, existing_job.id)


def get_file(tenant_id: str, file_id: str) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(FileRecord).where(
                FileRecord.tenant_id == tenant_id,
                FileRecord.id == file_id,
                ~select(ExportJob.id)
                .where(
                    ExportJob.tenant_id == tenant_id,
                    ExportJob.file_id == file_id,
                    ExportJob.dataset == "privacy_contact",
                )
                .exists(),
            )
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _FILE_NOT_FOUND, status_code=404)
        return _file_view(
            row,
            references=list_file_references(session, tenant_id, file_id),
        )


def file_usage(tenant_id: str) -> dict[str, int]:
    """统计已占用私有存储的文件；未上传和已删除文件不占当前字节配额。"""

    stored_statuses = {
        "quarantined",
        "scanning",
        "ready",
        "rejected",
        "retrying",
        "failed",
    }
    processing_statuses = {"quarantined", "scanning", "retrying"}
    with db.session() as session:
        rows = session.execute(
            select(
                FileRecord.status,
                func.count(FileRecord.id),
                func.coalesce(func.sum(FileRecord.size_bytes), 0),
            )
            .where(FileRecord.tenant_id == tenant_id)
            .group_by(FileRecord.status)
        ).all()
    by_status = {
        str(status): (int(count), int(total_bytes))
        for status, count, total_bytes in rows
    }

    def totals(statuses: set[str]) -> tuple[int, int]:
        return (
            sum(by_status.get(status, (0, 0))[0] for status in statuses),
            sum(by_status.get(status, (0, 0))[1] for status in statuses),
        )

    stored_count, stored_bytes = totals(stored_statuses)
    ready_count, ready_bytes = totals({"ready"})
    processing_count, processing_bytes = totals(processing_statuses)
    return {
        "stored_file_count": stored_count,
        "stored_bytes": stored_bytes,
        "ready_file_count": ready_count,
        "ready_bytes": ready_bytes,
        "processing_file_count": processing_count,
        "processing_bytes": processing_bytes,
    }


def list_files(
    tenant_id: str,
    *,
    purpose: str | None,
    status: str | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    conditions = [
        ~select(ExportJob.id)
        .where(
            ExportJob.tenant_id == tenant_id,
            ExportJob.file_id == FileRecord.id,
            ExportJob.dataset == "privacy_contact",
        )
        .exists()
    ]
    if purpose is not None:
        conditions.append(FileRecord.purpose == purpose)
    if status is not None:
        conditions.append(FileRecord.status == status)
    with db.session() as session:
        rows, next_cursor = created_at_cursor_page(
            session,
            FileRecord,
            tenant_id,
            limit=limit,
            cursor=cursor,
            extra_conditions=tuple(conditions),
        )
        references = file_reference_map(
            session,
            tenant_id,
            [row.id for row in rows],
        )
        return [
            _file_view(
                row,
                references=references.get(row.id, []),
            )
            for row in rows
        ], next_cursor


def _claimable_delete_job(current: datetime):
    return or_(
        JobRun.status == "pending",
        and_(
            JobRun.status == "retrying",
            or_(
                JobRun.next_retry_at.is_(None),
                JobRun.next_retry_at <= current,
            ),
        ),
        and_(
            JobRun.status == "running",
            JobRun.lease_until.is_not(None),
            JobRun.lease_until <= current,
        ),
    )


def _claim_next_file_delete_job() -> tuple[str, str, str, int] | None:
    current = now()
    with db.session() as session:
        job = session.execute(
            select(JobRun)
            .where(
                JobRun.kind == "file_delete",
                JobRun.resource_type == "file",
                _claimable_delete_job(current),
            )
            .order_by(JobRun.created_at, JobRun.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        ).scalar_one_or_none()
        if job is None:
            return None
        file_row = session.execute(
            select(FileRecord)
            .where(
                FileRecord.tenant_id == job.tenant_id,
                FileRecord.id == job.resource_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if file_row is None:
            job.status = "cancelled"
            job.error_code = "FILE_DELETE_RESOURCE_MISSING"
            job.lease_until = None
            job.updated_at = current
            job.version += 1
            session.commit()
            return None

        # 删除 Job 只推进租约 generation，不改 File 版本；版本仍是用户提交 If-Match 时的资源快照。
        job.status = "running"
        job.attempt += 1
        job.lease_generation += 1
        job.lease_until = current + _DELETE_LEASE
        job.next_retry_at = None
        job.updated_at = current
        job.version += 1
        session.commit()
        return (
            str(job.tenant_id),
            str(job.resource_id),
            str(job.id),
            job.lease_generation,
        )


def _fail_file_delete(
    *,
    job: JobRun,
    current: datetime,
    code: str,
) -> None:
    job.status = "failed"
    job.processed = 1
    job.succeeded = 0
    job.failed = 1
    job.error_code = code
    job.lease_until = None
    job.next_retry_at = None
    job.result_resource_type = "file"
    job.result_resource_id = job.resource_id
    job.updated_at = current
    job.version += 1


def _delete_job_is_running(
    job: JobRun | None,
    *,
    generation: int,
    current: datetime,
) -> bool:
    return (
        job is not None
        and job.status == "running"
        and job.lease_generation == generation
        and job.lease_until is not None
        and job.lease_until > current
    )


def _delete_preflight_error(
    session: Session,
    *,
    job: JobRun,
    file_row: FileRecord,
    tenant_id: str,
    current: datetime,
) -> str | None:
    if file_row.version != job.expected_resource_version:
        return VERSION_CONFLICT
    if job.initiator_type == "system":
        return retention_delete_error(
            session,
            tenant_id=tenant_id,
            file_row=file_row,
            expected_version=job.expected_resource_version,
            current=current,
        )
    if job.initiator_type == "member":
        if not _scan_member_allowed(
            session,
            tenant_id,
            job.initiator_id,
        ):
            return FILE_PERMISSION_REVOKED
        if file_row.status not in {"ready", "rejected", "failed"}:
            return FILE_STATE_CONFLICT
        if list_file_references(session, tenant_id, file_row.id):
            return RESOURCE_IN_USE
        return None
    return FILE_PERMISSION_REVOKED


def process_file_delete_job(
    tenant_id: str,
    file_id: str,
    job_id: str,
    generation: int,
    *,
    settings: Settings | None = None,
) -> bool:
    resolved = settings or Settings()
    current = now()
    storage_key: str
    with db.session() as session:
        job = session.execute(
            select(JobRun)
            .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            .with_for_update()
        ).scalar_one_or_none()
        file_row = session.execute(
            select(FileRecord)
            .where(FileRecord.tenant_id == tenant_id, FileRecord.id == file_id)
            .with_for_update()
        ).scalar_one_or_none()
        if job is None or not _delete_job_is_running(
            job,
            generation=generation,
            current=current,
        ):
            return False
        if file_row is None:
            _fail_file_delete(
                job=job,
                current=current,
                code="FILE_DELETE_RESOURCE_MISSING",
            )
            session.commit()
            return True
        error_code = _delete_preflight_error(
            session,
            job=job,
            file_row=file_row,
            tenant_id=tenant_id,
            current=current,
        )
        if error_code is not None:
            _fail_file_delete(
                job=job,
                current=current,
                code=error_code,
            )
            session.commit()
            return True
        storage_key = file_row.storage_key

    storage_error: str | None = None
    try:
        LocalPrivateStorage(resolved.files_private_dir).delete(storage_key)
    except FileNotFoundError:
        # 私有字节已不存在时删除目标已达成，重复 worker 仍可安全收口元数据。
        storage_error = None
    except (OSError, StorageSecurityError):
        storage_error = "FILE_DELETE_FAILED"

    current = now()
    with db.session() as session:
        job = session.execute(
            select(JobRun)
            .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            .with_for_update()
        ).scalar_one_or_none()
        file_row = session.execute(
            select(FileRecord)
            .where(FileRecord.tenant_id == tenant_id, FileRecord.id == file_id)
            .with_for_update()
        ).scalar_one_or_none()
        if job is None or not _delete_job_is_running(
            job,
            generation=generation,
            current=current,
        ):
            return False
        if storage_error is not None:
            _fail_file_delete(
                job=job,
                current=current,
                code=storage_error,
            )
            session.commit()
            return True
        if file_row is None:
            _fail_file_delete(
                job=job,
                current=current,
                code="FILE_DELETE_RESOURCE_MISSING",
            )
            session.commit()
            return True
        error_code = _delete_preflight_error(
            session,
            job=job,
            file_row=file_row,
            tenant_id=tenant_id,
            current=current,
        )
        if error_code is not None:
            _fail_file_delete(
                job=job,
                current=current,
                code=error_code,
            )
            session.commit()
            return True

        # 字节删除完成后再次锁定同一 Job/File，防止过期租约或并发引用把成功结果写回旧资源。
        file_row.status = "deleted"
        file_row.updated_at = current
        file_row.version += 1
        job.status = "succeeded"
        job.processed = 1
        job.succeeded = 1
        job.failed = 0
        job.error_code = None
        job.lease_until = None
        job.next_retry_at = None
        job.result_resource_type = "file"
        job.result_resource_id = file_id
        job.updated_at = current
        job.version += 1
        session.commit()
    return True


def _claimable_scan_job(current: datetime):
    return or_(
        JobRun.status == "pending",
        and_(
            JobRun.status == "retrying",
            or_(
                JobRun.next_retry_at.is_(None),
                JobRun.next_retry_at <= current,
            ),
        ),
        and_(
            JobRun.status == "running",
            JobRun.lease_until.is_not(None),
            JobRun.lease_until <= current,
        ),
    )


def has_pending_file_scan() -> bool:
    current = now()
    with db.session() as session:
        return (
            session.execute(
                select(JobRun.id)
                .where(
                    JobRun.kind == "file_scan",
                    JobRun.resource_type == "file",
                    _claimable_scan_job(current),
                )
                .limit(1)
            ).scalar_one_or_none()
            is not None
        )


def _claim_next_file_scan_job() -> tuple[str, str, str, int] | None:
    while True:
        current = now()
        with db.session() as session:
            job = session.execute(
                select(JobRun)
                .where(
                    JobRun.kind == "file_scan",
                    JobRun.resource_type == "file",
                    _claimable_scan_job(current),
                )
                .order_by(JobRun.created_at, JobRun.id)
                .with_for_update(skip_locked=True)
                .limit(1)
            ).scalar_one_or_none()
            if job is None:
                return None
            file_row = session.execute(
                select(FileRecord)
                .where(
                    FileRecord.tenant_id == job.tenant_id,
                    FileRecord.id == job.resource_id,
                )
                .with_for_update()
            ).scalar_one_or_none()
            if job.cancel_requested_at is not None:
                job_cancel_svc.finalize_cancelled_job(
                    session,
                    job,
                    file_row,
                    reason_code="FILE_SCAN_CANCELLED",
                )
                session.commit()
                continue
            if file_row is None or file_row.status not in {"scanning", "retrying"}:
                job.status = "cancelled"
                job.error_code = "FILE_SCAN_RESOURCE_INVALID"
                job.lease_until = None
                job.updated_at = current
                job.version += 1
                session.commit()
                continue

            # 作业租约与 generation 同时推进；过时 worker 即使晚到也不能写 File 终态。
            job.status = "running"
            job.attempt += 1
            job.lease_generation += 1
            job.lease_until = current + _SCAN_LEASE
            job.next_retry_at = None
            job.updated_at = current
            job.version += 1
            file_row.status = "scanning"
            file_row.updated_at = current
            file_row.version += 1
            session.commit()
            return (
                str(job.tenant_id),
                str(job.resource_id),
                str(job.id),
                job.lease_generation,
            )


def _scan_member_allowed(
    session: Session,
    tenant_id: str,
    member_id: str,
) -> bool:
    # 已排队的扫描和成员删除也受租户停用约束，不能凭排队时的权限继续执行。
    tenant = session.get(Tenant, tenant_id, populate_existing=True)
    member = session.get(Membership, (tenant_id, member_id))
    return (
        tenant is not None
        and tenant.status == "active"
        and member is not None
        and member.status == "active"
        and "files.write" in permissions(session, tenant_id, member_id)
    )


def _fail_scan(
    *,
    file_row: FileRecord,
    job: JobRun,
    current: datetime,
    code: str,
) -> None:
    file_row.status = "failed"
    file_row.error_code = code
    file_row.updated_at = current
    file_row.version += 1
    job.status = "failed"
    job.processed = 1
    job.succeeded = 0
    job.failed = 1
    job.error_code = code
    job.lease_until = None
    job.next_retry_at = None
    job.result_resource_type = "file"
    job.result_resource_id = file_row.id
    job.updated_at = current
    job.version += 1


def process_file_scan_job(
    tenant_id: str,
    file_id: str,
    job_id: str,
    generation: int,
    *,
    settings: Settings | None = None,
    scanner: MalwareScanner | None = None,
) -> bool:
    resolved = settings or Settings()
    current = now()
    storage_key: str
    with db.session() as session:
        job = session.execute(
            select(JobRun)
            .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            .with_for_update()
        ).scalar_one_or_none()
        file_row = session.execute(
            select(FileRecord)
            .where(FileRecord.tenant_id == tenant_id, FileRecord.id == file_id)
            .with_for_update()
        ).scalar_one_or_none()
        if (
            job is None
            or file_row is None
            or job.status != "running"
            or job.lease_generation != generation
            or job.lease_until is None
            or job.lease_until <= current
        ):
            return False
        if job.cancel_requested_at is not None:
            job_cancel_svc.finalize_cancelled_job(
                session,
                job,
                file_row,
                reason_code="FILE_SCAN_CANCELLED",
            )
            session.commit()
            return True
        # 扫描开始前及最终落状态前都按当前角色重新验权，撤权后不得把文件推成 ready。
        if not _scan_member_allowed(session, tenant_id, file_row.created_by):
            _fail_scan(
                file_row=file_row,
                job=job,
                current=current,
                code=FILE_PERMISSION_REVOKED,
            )
            session.commit()
            return True
        storage_key = file_row.storage_key

    storage_error: str | None = None
    try:
        size, digest = _quarantine_digest(storage_key, resolved)
        with db.session() as session:
            expected = session.execute(
                select(FileRecord.size_bytes, FileRecord.sha256).where(
                    FileRecord.tenant_id == tenant_id,
                    FileRecord.id == file_id,
                )
            ).one()
        if size != expected[0] or digest != expected[1]:
            storage_error = FILE_HASH_MISMATCH
    except (FileNotFoundError, OSError):
        storage_error = FILE_SCAN_UNAVAILABLE

    if storage_error is not None:
        scan_result = ScanResult(
            status="error",
            error_code=storage_error,
            engine="storage",
        )
    else:
        active_scanner = scanner or ClamAVScanner(
            host=resolved.clamav_host,
            port=resolved.clamav_port,
            timeout=resolved.clamav_timeout_seconds,
        )
        try:
            storage = LocalPrivateStorage(resolved.files_private_dir)
            with storage.open_quarantine(storage_key) as stream:
                scan_result = active_scanner.scan(stream)
        except Exception:
            scan_result = ScanResult(
                status="error",
                error_code=FILE_SCAN_UNAVAILABLE,
                engine="clamav",
            )

    current = now()
    delete_quarantine = False
    with db.session() as session:
        job = session.execute(
            select(JobRun)
            .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            .with_for_update()
        ).scalar_one_or_none()
        file_row = session.execute(
            select(FileRecord)
            .where(FileRecord.tenant_id == tenant_id, FileRecord.id == file_id)
            .with_for_update()
        ).scalar_one_or_none()
        if (
            job is None
            or file_row is None
            or job.status != "running"
            or job.lease_generation != generation
            or job.lease_until is None
            or job.lease_until <= current
        ):
            return False
        if job.cancel_requested_at is not None:
            job_cancel_svc.finalize_cancelled_job(
                session,
                job,
                file_row,
                reason_code="FILE_SCAN_CANCELLED",
            )
            session.commit()
            return True
        # 扫描耗时期间可能已被新租约接管；最终写入前再次比较 generation 和租约期限。
        if not _scan_member_allowed(session, tenant_id, file_row.created_by):
            _fail_scan(
                file_row=file_row,
                job=job,
                current=current,
                code=FILE_PERMISSION_REVOKED,
            )
            session.commit()
            return True

        file_row.scan_engine = scan_result.engine
        file_row.scan_checked_at = current
        file_row.updated_at = current
        file_row.version += 1
        job.processed = 1
        job.lease_until = None
        job.updated_at = current
        job.version += 1
        job.result_resource_type = "file"
        job.result_resource_id = file_id

        if scan_result.status == "clean":
            file_row.status = "ready"
            file_row.error_code = None
            job.status = "succeeded"
            job.succeeded = 1
            job.failed = 0
            job.error_code = None
            job.next_retry_at = None
        elif scan_result.status == "infected":
            # 感染文件保留可审计元数据，但字节立即移出隔离区且永远不能满足 ready 交接。
            file_row.status = "rejected"
            file_row.error_code = FILE_INFECTED
            job.status = "succeeded"
            job.succeeded = 0
            job.failed = 1
            job.error_code = FILE_INFECTED
            job.next_retry_at = None
            delete_quarantine = True
        else:
            # 扫描器或隔离存储不可用按固定次数退避重试，耗尽后 failed，绝不降级放行。
            error_code = scan_result.error_code or FILE_SCAN_UNAVAILABLE
            job.error_code = error_code
            job.succeeded = 0
            job.failed = 1
            if job.attempt >= _SCAN_MAX_ATTEMPTS:
                file_row.status = "failed"
                file_row.error_code = error_code
                job.status = "failed"
                job.next_retry_at = None
            else:
                file_row.status = "retrying"
                file_row.error_code = error_code
                job.status = "retrying"
                job.next_retry_at = current + _SCAN_RETRY_DELAY
        session.commit()

    if delete_quarantine:
        try:
            LocalPrivateStorage(resolved.files_private_dir).delete(storage_key)
        except (FileNotFoundError, OSError):
            pass
    return True
