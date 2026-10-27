"""Narrow F10.01-B handoff for trusted contact-import files."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import BinaryIO

from sqlalchemy import select

from app import db
from app.core.config import Settings
from app.core.errors import RESOURCE_NOT_FOUND
from app.modules.files.models import FileRecord
from app.modules.files.schemas import ALLOWED_UPLOAD_MIMES
from app.modules.files.storage import LocalPrivateStorage, StorageSecurityError
from app.modules.identity.services.common import ServiceError


@dataclass(frozen=True)
class ReadyContactImportFile:
    file_id: str
    sha256: str
    detected_mime: str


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
