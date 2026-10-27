"""F20.01-B session-bound export download authorization."""

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select

from app import db
from app.core.config import Settings
from app.core.errors import RESOURCE_NOT_FOUND
from app.modules.exports.models import DownloadTicket, ExportJob
from app.modules.exports.policy import required_export_permissions
from app.modules.files.models import FileRecord
from app.modules.files.storage import LocalPrivateStorage
from app.modules.identity import security as sec
from app.modules.identity.models import JobRun, Membership
from app.modules.identity.repository import permissions
from app.modules.identity.services.common import ServiceError, now


@dataclass(frozen=True)
class AuthorizedDownload:
    path: Path
    filename: str
    size_bytes: int


def authorize_export_download(
    tenant_id: str,
    member_id: str,
    auth_session_id: str,
    ticket: str,
    *,
    settings: Settings,
) -> AuthorizedDownload:
    with db.session() as session:
        ticket_row = session.execute(
            select(DownloadTicket).where(
                DownloadTicket.tenant_id == tenant_id,
                DownloadTicket.ticket_hash == sec.token_hash(ticket),
            )
        ).scalar_one_or_none()
        if ticket_row is None:
            raise ServiceError(
                RESOURCE_NOT_FOUND,
                "下载票据不存在",
                status_code=404,
            )
        if (
            ticket_row.subject_type != "member"
            or ticket_row.subject_id != member_id
            or ticket_row.auth_session_id != auth_session_id
        ):
            raise ServiceError(
                "DOWNLOAD_SUBJECT_MISMATCH",
                "下载身份与会话不匹配",
                status_code=403,
            )
        current = now()
        if ticket_row.revoked_at is not None or ticket_row.expires_at <= current:
            raise ServiceError(
                "DOWNLOAD_TICKET_EXPIRED",
                "下载票据已失效",
                status_code=410,
            )

        export_row = session.execute(
            select(ExportJob).where(
                ExportJob.tenant_id == tenant_id,
                ExportJob.file_id == ticket_row.file_id,
            )
        ).scalar_one_or_none()
        file_row = session.get(FileRecord, (tenant_id, ticket_row.file_id))
        member = session.get(Membership, (tenant_id, member_id))
        current_permissions = permissions(session, tenant_id, member_id)
        required_permissions = (
            set(
                required_export_permissions(
                    export_row.dataset,
                    bool(
                        export_row.filters.get(
                            "include_full_phone",
                            False,
                        )
                    ),
                )
            )
            if export_row is not None
            else set()
        )
        if (
            export_row is None
            or file_row is None
            or member is None
            or member.status != "active"
            or not required_permissions.issubset(current_permissions)
        ):
            raise ServiceError(
                "DOWNLOAD_SUBJECT_MISMATCH",
                "下载权限已失效",
                status_code=403,
            )
        job = session.get(JobRun, (tenant_id, export_row.job_id))
        if (
            job is None
            or job.status != "succeeded"
            or file_row.purpose != "export"
            or file_row.status != "ready"
        ):
            raise ServiceError(
                "DOWNLOAD_FILE_NOT_READY",
                "下载文件不可用",
                status_code=409,
            )
        if export_row.expires_at <= current or (
            file_row.expires_at is not None and file_row.expires_at <= current
        ):
            raise ServiceError(
                "DOWNLOAD_EXPORT_EXPIRED",
                "导出文件已过期",
                status_code=410,
            )
        try:
            path = LocalPrivateStorage(
                settings.files_private_dir
            ).resolve_quarantine_path(file_row.storage_key)
        except (FileNotFoundError, OSError):
            raise ServiceError(
                "FILE_STORAGE_UNAVAILABLE",
                "下载文件暂不可用",
                status_code=409,
            ) from None
        return AuthorizedDownload(
            path=path,
            filename=file_row.filename,
            size_bytes=file_row.size_bytes,
        )
