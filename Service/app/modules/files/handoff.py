"""Narrow F10.01-B handoff for trusted contact-import files."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.core.errors import RESOURCE_NOT_FOUND
from app.modules.files.models import FileRecord
from app.modules.files.schemas import ALLOWED_UPLOAD_MIMES
from app.modules.files.storage import LocalPrivateStorage, StorageSecurityError
from app.modules.identity.models import JobRun
from app.modules.identity.services.common import ServiceError


@dataclass(frozen=True)
class ReadyContactImportFile:
    file_id: str
    sha256: str
    detected_mime: str
    version: int


def file_delete_in_progress(
    session: Session,
    tenant_id: str,
    file_id: str,
) -> bool:
    return (
        session.execute(
            select(JobRun.id).where(
                JobRun.tenant_id == tenant_id,
                JobRun.kind == "file_delete",
                JobRun.resource_type == "file",
                JobRun.resource_id == file_id,
                JobRun.status.in_(("pending", "running", "retrying")),
            )
        ).first()
        is not None
    )


def _ready_row(tenant_id: str, file_id: str) -> FileRecord:
    with db.session() as session:
        row = session.execute(
            select(FileRecord).where(
                FileRecord.tenant_id == tenant_id,
                FileRecord.id == file_id,
                FileRecord.purpose == "contact_import",
            )
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "文件不存在", status_code=404)
        if (
            row.status != "ready"
            or row.sha256 is None
            or row.detected_mime not in ALLOWED_UPLOAD_MIMES
        ):
            raise ServiceError(
                "FILE_NOT_READY",
                "联系人文件尚未通过扫描",
                status_code=409,
            )
        # 删除请求建立后 File 仍保持 ready 直到字节移除完成；导入侧必须查看活动删除 Job，
        # 否则字节删除与引用落库之间可能形成指向空对象的 Contact Import。
        if file_delete_in_progress(session, tenant_id, file_id):
            raise ServiceError(
                "FILE_DELETE_IN_PROGRESS",
                "文件正在删除，不能创建联系人导入",
                status_code=409,
            )
        session.expunge(row)
        return row


def get_ready_contact_import_file(tenant_id: str, file_id: str) -> dict[str, str]:
    """Return only the identity, hash and ready status F10.01-B needs."""

    row = _ready_row(tenant_id, file_id)
    return {
        "file_id": row.id,
        "sha256": row.sha256 or "",
        "status": "ready",
    }


@contextmanager
def open_ready_contact_import_file(
    tenant_id: str,
    file_id: str,
    settings: Settings,
) -> Iterator[tuple[ReadyContactImportFile, BinaryIO]]:
    """Open trusted bytes without exposing the storage key outside the files domain."""

    row = _ready_row(tenant_id, file_id)
    storage = LocalPrivateStorage(settings.files_private_dir)
    stream: BinaryIO | None = None
    try:
        stream = storage.open_quarantine(row.storage_key)
        yield (
            ReadyContactImportFile(
                file_id=row.id,
                sha256=row.sha256 or "",
                detected_mime=row.detected_mime or "",
                version=row.version,
            ),
            stream,
        )
    except (FileNotFoundError, OSError, StorageSecurityError) as exc:
        raise ServiceError(
            "FILE_STORAGE_UNAVAILABLE",
            "隔离文件暂不可读取",
            status_code=409,
        ) from exc
    finally:
        if stream is not None:
            stream.close()
