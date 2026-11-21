"""Private File byte cleanup for a Contact privacy erase receipt."""

from sqlalchemy import func, select

from app import db
from app.core.config import Settings
from app.modules.exports.models import DownloadTicket
from app.modules.files.models import FileRecord
from app.modules.files.storage import LocalPrivateStorage, StorageSecurityError
from app.modules.identity.models import JobRun, Membership, Tenant
from app.modules.identity.repository import permissions
from app.modules.identity.services.common import ServiceError, now
from app.modules.privacy.erase_data import ErasePlan
from app.modules.privacy.models import PrivacyEraseFile, PrivacyEraseReceipt, PrivacyRequest

_DELETEABLE_FILE_STATUSES = {"ready", "rejected", "failed"}
_ACTIVE_MEDIA_FILE_STATUSES = {"quarantined", "scanning", "retrying"}


def ensure_erase_file_tasks(
    session,
    receipt: PrivacyEraseReceipt,
    plan: ErasePlan,
) -> int:
    """Create one idempotent File task for each preflighted candidate."""

    existing = {
        row.file_id
        for row in session.new
        if isinstance(row, PrivacyEraseFile)
        and row.tenant_id == receipt.tenant_id
        and row.receipt_id == receipt.id
    }
    existing.update(
        session.scalars(
            select(PrivacyEraseFile.file_id).where(
                PrivacyEraseFile.tenant_id == receipt.tenant_id,
                PrivacyEraseFile.receipt_id == receipt.id,
            )
        )
    )
    created = 0
    for candidate in plan.files:
        if candidate.file_id in existing:
            continue
        file_row = session.get(FileRecord, (receipt.tenant_id, candidate.file_id))
        if file_row is None:
            raise ServiceError(
                "PRIVACY_ERASE_FILE_MISSING",
                "隐私擦除 File 元数据不存在",
                status_code=409,
            )
        session.add(
            PrivacyEraseFile(
                tenant_id=receipt.tenant_id,
                receipt_id=receipt.id,
                file_id=candidate.file_id,
                reason=candidate.reason,
                status="pending",
                attempt=0,
                error_code=None,
            )
        )
        existing.add(candidate.file_id)
        created += 1
    receipt.counts = plan.counts
    receipt.files_total = len(plan.files)
    if receipt.phase == "preflight":
        receipt.phase = "files"
    return created


def _revoke_file_tickets(session, tenant_id: str, file_id: str) -> None:
    current = now()
    for ticket in session.scalars(
        select(DownloadTicket).where(
            DownloadTicket.tenant_id == tenant_id,
            DownloadTicket.file_id == file_id,
            DownloadTicket.revoked_at.is_(None),
        )
    ):
        ticket.revoked_at = current
        ticket.updated_at = current
        ticket.version += 1


def process_pending_erase_files(
    *,
    tenant_id: str,
    receipt_id: str,
    generation: int,
    settings: Settings,
) -> int:
    """Delete pending private File bytes for one tenant-bound erase receipt."""

    processed = 0
    with db.session() as session:
        receipt = session.get(PrivacyEraseReceipt, (tenant_id, receipt_id))
        if receipt is None:
            return 0
        # 文件不可逆删除与 Job 领取使用同一行锁，旧 worker 不能越过新的 generation。
        job = session.get(JobRun, (tenant_id, receipt.job_id), with_for_update=True)
        request = session.get(PrivacyRequest, (tenant_id, receipt.request_id), with_for_update=True)
        tenant = session.get(Tenant, tenant_id, with_for_update=True)
        if (
            job is None
            or request is None
            or tenant is None
            or job.kind != "privacy_erase"
            or job.status != "running"
            or job.lease_generation != generation
            or job.lease_until is None
            or job.lease_until <= now()
            or request.decision != "approved"
            or request.action != "erase"
            or request.job_id != job.id
            or request.subject_id != receipt.contact_id
            or tenant.status != "active"
            or (tenant.expires_at is not None and tenant.expires_at <= now())
        ):
            raise ServiceError(
                "PRIVACY_ERASE_CLAIM_INVALID", "隐私擦除执行资格已失效", status_code=409
            )
        member = session.get(Membership, (tenant_id, job.initiator_id), with_for_update=True)
        if (
            member is None
            or member.status != "active"
            or "privacy.approve" not in permissions(session, tenant_id, job.initiator_id)
        ):
            raise ServiceError(
                "PRIVACY_ERASE_PERMISSION_REVOKED", "隐私擦除审批人权限已失效", status_code=403
            )
        tasks = list(
            session.scalars(
                select(PrivacyEraseFile)
                .where(
                    PrivacyEraseFile.tenant_id == tenant_id,
                    PrivacyEraseFile.receipt_id == receipt_id,
                    PrivacyEraseFile.status == "pending",
                )
                .order_by(PrivacyEraseFile.created_at, PrivacyEraseFile.id)
                .with_for_update(skip_locked=True)
                .limit(200)
            )
        )
        storage = LocalPrivateStorage(settings.files_private_dir)
        for task in tasks:
            if job.lease_until <= now():
                break
            file_row = session.get(
                FileRecord,
                (tenant_id, task.file_id),
                with_for_update=True,
            )
            if file_row is None:
                task.status = "deleted"
                task.error_code = None
                processed += 1
                continue
            if file_row.status == "deleted":
                task.status = "deleted"
                task.error_code = None
                processed += 1
                continue
            # 媒体扫描仍在持有租约时，擦除任务保持 pending 等待终态；否则
            # 3 次短重试会早于 60 秒扫描租约失败，形成无法重试的合规阻断。
            if (
                file_row.purpose == "message_attachment"
                and file_row.status in _ACTIVE_MEDIA_FILE_STATUSES
            ):
                task.updated_at = now()
                task.version += 1
                continue
            task.attempt += 1
            task.updated_at = now()
            task.version += 1
            if file_row.status not in _DELETEABLE_FILE_STATUSES:
                task.status = "failed"
                task.error_code = "PRIVACY_ERASE_FILE_STATE_CONFLICT"
                continue
            try:
                storage.delete(file_row.storage_key)
            except FileNotFoundError:
                pass
            except (OSError, StorageSecurityError):
                task.status = "failed"
                task.error_code = "PRIVACY_ERASE_FILE_DELETE_FAILED"
                continue

            current = now()
            file_row.status = "deleted"
            file_row.updated_at = current
            file_row.version += 1
            _revoke_file_tickets(session, tenant_id, file_row.id)
            task.status = "deleted"
            task.error_code = None
            processed += 1

        receipt.files_deleted = int(
            session.execute(
                select(func.count(PrivacyEraseFile.id)).where(
                    PrivacyEraseFile.tenant_id == tenant_id,
                    PrivacyEraseFile.receipt_id == receipt_id,
                    PrivacyEraseFile.status == "deleted",
                )
            ).scalar_one()
        )
        receipt.updated_at = now()
        receipt.version += 1
        session.commit()
    return processed
