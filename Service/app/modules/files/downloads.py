"""DEC16 session-bound authorization for tenant-private File downloads."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.core.errors import RESOURCE_NOT_FOUND
from app.modules.conversations.models import Message, MessageAttachment
from app.modules.exports.models import DownloadTicket, ExportJob
from app.modules.exports.policy import required_export_permissions
from app.modules.files.models import FileRecord
from app.modules.files.storage import LocalPrivateStorage
from app.modules.identity import security as sec
from app.modules.identity.models import JobRun, Membership
from app.modules.identity.repository import permissions
from app.modules.identity.services.common import ServiceError, iso, now
from app.modules.privacy.models import PrivacyRequest

_DOWNLOAD_TICKET_TTL = timedelta(seconds=60)
_ACTIVE_DELETE_STATUSES = ("pending", "running", "retrying")


@dataclass(frozen=True)
class DownloadPolicy:
    file_row: FileRecord
    export_row: ExportJob | None
    permissions: frozenset[str]
    allowed_member_ids: frozenset[str] | None = None


@dataclass(frozen=True)
class AuthorizedDownload:
    path: Path
    filename: str
    size_bytes: int
    media_type: str
    disposition: str


def resolve_private_file_download_policy(
    session: Session,
    tenant_id: str,
    file_id: str,
    *,
    current_timestamp: datetime | None = None,
    allow_message_attachment: bool = False,
) -> DownloadPolicy:
    file_row = session.execute(
        select(FileRecord)
        .where(
            FileRecord.tenant_id == tenant_id,
            FileRecord.id == file_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if file_row is None:
        raise ServiceError(
            RESOURCE_NOT_FOUND,
            "文件不存在",
            status_code=404,
        )
    # Message attachments are only reachable through the message-ticket
    # gateway. Reject them before checking File status so the generic endpoint
    # cannot be used as a status/existence oracle for non-ready attachments.
    if file_row.purpose == "message_attachment" and not allow_message_attachment:
        raise ServiceError(
            RESOURCE_NOT_FOUND,
            "文件不存在",
            status_code=404,
        )
    if file_row.status != "ready":
        raise ServiceError(
            "DOWNLOAD_FILE_NOT_READY",
            "文件尚未就绪",
            status_code=409,
        )
    active_delete = session.execute(
        select(JobRun.id)
        .where(
            JobRun.tenant_id == tenant_id,
            JobRun.kind == "file_delete",
            JobRun.resource_type == "file",
            JobRun.resource_id == file_id,
            JobRun.status.in_(_ACTIVE_DELETE_STATUSES),
        )
        .limit(1)
    ).first()
    if active_delete is not None:
        raise ServiceError(
            "FILE_DELETE_IN_PROGRESS",
            "文件正在删除",
            status_code=409,
        )

    current = current_timestamp or now()
    if file_row.purpose == "message_attachment":
        attachment = session.execute(
            select(MessageAttachment).where(
                MessageAttachment.tenant_id == tenant_id,
                MessageAttachment.file_id == file_id,
            )
        ).scalar_one_or_none()
        message = (
            session.get(Message, (tenant_id, attachment.message_id))
            if attachment is not None
            else None
        )
        if (
            attachment is None
            or message is None
            or message.kind != "media"
            or attachment.status != "ready"
        ):
            raise ServiceError(
                "DOWNLOAD_FILE_NOT_READY",
                "消息附件尚未就绪",
                status_code=409,
            )
        return DownloadPolicy(
            file_row=file_row,
            export_row=None,
            permissions=frozenset({"messages.read"}),
        )
    if file_row.purpose == "contact_import":
        return DownloadPolicy(
            file_row=file_row,
            export_row=None,
            permissions=frozenset(
                (
                    "files.read",
                    "contacts.import",
                    "contacts.pii.read",
                )
            ),
        )
    if file_row.purpose != "export":
        raise ServiceError(
            RESOURCE_NOT_FOUND,
            "文件不存在",
            status_code=404,
        )

    owners = session.execute(
        select(ExportJob).where(
            ExportJob.tenant_id == tenant_id,
            ExportJob.file_id == file_id,
        )
    ).scalars().all()
    if len(owners) != 1:
        raise ServiceError(
            "DOWNLOAD_FILE_NOT_READY",
            "导出文件归属无效",
            status_code=409,
        )
    export_row = owners[0]
    job = session.get(JobRun, (tenant_id, export_row.job_id))
    if job is None or job.status != "succeeded":
        raise ServiceError(
            "DOWNLOAD_FILE_NOT_READY",
            "导出文件尚未完成",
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
    if export_row.dataset == "privacy_contact":
        privacy_request = session.execute(
            select(PrivacyRequest).where(
                PrivacyRequest.tenant_id == tenant_id,
                PrivacyRequest.job_id == job.id,
                PrivacyRequest.decision == "approved",
                PrivacyRequest.action == "export",
            )
        ).scalar_one_or_none()
        if (
            job.kind != "privacy_export"
            or privacy_request is None
            or privacy_request.decided_by is None
        ):
            raise ServiceError(
                "DOWNLOAD_FILE_NOT_READY",
                "隐私导出文件归属无效",
                status_code=409,
            )
        return DownloadPolicy(
            file_row=file_row,
            export_row=export_row,
            permissions=frozenset({"privacy.review"}),
            allowed_member_ids=frozenset(
                {
                    privacy_request.requested_by,
                    privacy_request.decided_by,
                }
            ),
        )
    include_full_phone = bool(
        export_row.filters.get("include_full_phone", False)
    )
    return DownloadPolicy(
        file_row=file_row,
        export_row=export_row,
        permissions=frozenset(
            required_export_permissions(
                export_row.dataset,
                include_full_phone,
            )
        ),
    )


def _new_ticket(
    tenant_id: str,
    member_id: str,
    auth_session_id: str,
    file_id: str,
    current: datetime,
) -> tuple[str, DownloadTicket]:
    token = sec.new_session_token()
    row = DownloadTicket(
        tenant_id=tenant_id,
        file_id=file_id,
        ticket_hash=sec.token_hash(token),
        subject_type="member",
        subject_id=member_id,
        auth_session_id=auth_session_id,
        expires_at=current + _DOWNLOAD_TICKET_TTL,
        revoked_at=None,
        created_at=current,
        updated_at=current,
        version=1,
    )
    return token, row


def issue_private_file_download_ticket(
    tenant_id: str,
    member_id: str,
    auth_session_id: str,
    file_id: str,
) -> dict[str, str]:
    current = now()
    with db.session() as session:
        policy = resolve_private_file_download_policy(
            session,
            tenant_id,
            file_id,
            current_timestamp=current,
        )
        member = session.get(Membership, (tenant_id, member_id))
        current_permissions = permissions(session, tenant_id, member_id)
        if (
            member is None
            or member.status != "active"
            or not policy.permissions.issubset(current_permissions)
            or (
                policy.allowed_member_ids is not None
                and member_id not in policy.allowed_member_ids
            )
        ):
            raise ServiceError(
                "DOWNLOAD_SUBJECT_MISMATCH",
                "下载权限已失效",
                status_code=403,
            )
        token, ticket = _new_ticket(
            tenant_id,
            member_id,
            auth_session_id,
            file_id,
            current,
        )
        session.add(ticket)
        session.commit()
        return {
            "ticket_url": f"/api/v1/file-downloads/{token}",
            "expires_at": iso(ticket.expires_at),
        }


def issue_message_attachment_download_ticket(
    tenant_id: str,
    member_id: str,
    auth_session_id: str,
    message_id: str,
) -> dict[str, str]:
    current = now()
    with db.session() as session:
        message = session.get(Message, (tenant_id, message_id))
        attachment = session.execute(
            select(MessageAttachment).where(
                MessageAttachment.tenant_id == tenant_id,
                MessageAttachment.message_id == message_id,
            )
        ).scalar_one_or_none()
        if message is None or attachment is None:
            raise ServiceError(
                RESOURCE_NOT_FOUND,
                "消息不存在",
                status_code=404,
            )
        if (
            message.kind != "media"
            or attachment.status != "ready"
            or attachment.file_id is None
        ):
            raise ServiceError(
                "DOWNLOAD_FILE_NOT_READY",
                "消息附件尚未就绪",
                status_code=409,
            )
        policy = resolve_private_file_download_policy(
            session,
            tenant_id,
            attachment.file_id,
            current_timestamp=current,
            allow_message_attachment=True,
        )
        member = session.get(Membership, (tenant_id, member_id))
        current_permissions = permissions(session, tenant_id, member_id)
        if (
            member is None
            or member.status != "active"
            or not policy.permissions.issubset(current_permissions)
        ):
            raise ServiceError(
                "DOWNLOAD_SUBJECT_MISMATCH",
                "下载权限已失效",
                status_code=403,
            )
        token, ticket = _new_ticket(
            tenant_id,
            member_id,
            auth_session_id,
            attachment.file_id,
            current,
        )
        session.add(ticket)
        session.commit()
        return {
            "ticket_url": f"/api/v1/file-downloads/{token}",
            "expires_at": iso(ticket.expires_at),
        }


def authorize_private_file_download(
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
        policy = resolve_private_file_download_policy(
            session,
            tenant_id,
            ticket_row.file_id,
            current_timestamp=current,
            allow_message_attachment=True,
        )
        member = session.get(Membership, (tenant_id, member_id))
        current_permissions = permissions(session, tenant_id, member_id)
        if (
            member is None
            or member.status != "active"
            or not policy.permissions.issubset(current_permissions)
            or (
                policy.allowed_member_ids is not None
                and member_id not in policy.allowed_member_ids
            )
        ):
            raise ServiceError(
                "DOWNLOAD_SUBJECT_MISMATCH",
                "下载权限已失效",
                status_code=403,
            )
        try:
            path = LocalPrivateStorage(
                settings.files_private_dir
            ).resolve_quarantine_path(policy.file_row.storage_key)
        except (FileNotFoundError, OSError):
            raise ServiceError(
                "FILE_STORAGE_UNAVAILABLE",
                "下载文件暂不可用",
                status_code=409,
            ) from None
        media_type = (
            policy.file_row.detected_mime
            or policy.file_row.declared_mime
        )
        disposition = (
            "inline"
            if policy.file_row.purpose == "message_attachment"
            and media_type in {"image/jpeg", "image/png", "image/webp"}
            else "attachment"
        )
        return AuthorizedDownload(
            path=path,
            filename=policy.file_row.filename,
            size_bytes=policy.file_row.size_bytes,
            media_type=media_type,
            disposition=disposition,
        )


def authorize_export_download(
    tenant_id: str,
    member_id: str,
    auth_session_id: str,
    ticket: str,
    *,
    settings: Settings,
) -> AuthorizedDownload:
    """Backward-compatible wrapper for the generalized ticket gateway."""

    return authorize_private_file_download(
        tenant_id,
        member_id,
        auth_session_id,
        ticket,
        settings=settings,
    )
