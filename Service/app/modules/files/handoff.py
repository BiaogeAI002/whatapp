"""Narrow F10.01-B handoff for trusted contact-import files."""

from sqlalchemy import select

from app import db
from app.core.errors import RESOURCE_NOT_FOUND
from app.modules.files.models import FileRecord
from app.modules.files.schemas import ALLOWED_UPLOAD_MIMES
from app.modules.identity.services.common import ServiceError


def get_ready_contact_import_file(tenant_id: str, file_id: str) -> dict[str, str]:
    """Return only the identity, hash and ready status F10.01-B needs."""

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
        # 下载密钥、租户和存储键留在 files 域；消费方只拿通过真实扫描的可信引用。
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
        return {
            "file_id": row.id,
            "sha256": row.sha256,
            "status": "ready",
        }
