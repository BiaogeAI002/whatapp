"""Cancellation policy for pending, retrying and running local Jobs."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import db
from app.core.errors import RESOURCE_NOT_FOUND, STATE_CONFLICT, VERSION_CONFLICT
from app.core.request_id import get_request_id
from app.modules.contact_imports.models import ContactImport
from app.modules.exports.models import ExportJob
from app.modules.files.models import FileRecord
from app.modules.identity import audit
from app.modules.identity.models import JobRun
from app.modules.identity.services.common import ServiceError, now
from app.modules.identity.services.job_retry import RETRYABLE_INTERNAL_JOB_KINDS
from app.modules.identity.services.jobs import _view
from app.modules.keywords.models import KeywordScanRun

_JOB_NOT_FOUND_MSG = "作业不存在"


def _conflict(message: str) -> ServiceError:
    return ServiceError(STATE_CONFLICT, message, status_code=409)


def _trace_id() -> str:
    trace_id = get_request_id()
    return trace_id if trace_id != "-" else str(uuid.uuid4())


def is_cancel_requested(session: Session, tenant_id: str, job_id: str) -> bool:
    """Read the durable stop flag without changing lock or lease state."""

    return (
        session.execute(
            select(JobRun.cancel_requested_at).where(
                JobRun.tenant_id == tenant_id,
                JobRun.id == job_id,
            )
        ).scalar_one_or_none()
        is not None
    )


def finalize_cancelled_job(
    session: Session,
    job: JobRun,
    resource: object | None,
    *,
    reason_code: str,
) -> None:
    """Apply the terminal cancellation state and kind-specific safe cleanup."""

    current = now()
    if isinstance(resource, FileRecord):
        resource.status = "failed"
        resource.error_code = reason_code
        resource.updated_at = current
        resource.version += 1
    elif isinstance(resource, ContactImport):
        resource.status = "cancelled"
        resource.updated_at = current
        resource.version += 1
    elif isinstance(resource, ExportJob):
        # 未提交结果 File 的导出无需生成替代资源；推进版本使旧请求立即失效。
        resource.updated_at = current
        resource.version += 1
    elif isinstance(resource, KeywordScanRun):
        # 已提交的命中保留；取消不推进成功水位，也不把本次范围标为扫描成功。
        resource.finished_at = current
        resource.updated_at = current
        resource.version += 1
    job.status = "cancelled"
    job.error_code = "JOB_CANCELLED"
    job.lease_until = None
    job.next_retry_at = None
    job.updated_at = current
    job.version += 1


def _lock_file_resource(
    session: Session,
    run: JobRun,
    current: datetime,
) -> None:
    file_row = session.execute(
        select(FileRecord)
        .where(
            FileRecord.tenant_id == run.tenant_id,
            FileRecord.id == run.resource_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if (
        file_row is None
        or file_row.status != "retrying"
        or file_row.created_by != run.initiator_id
    ):
        raise _conflict("文件扫描资源当前不可取消")
    # 重试尚未重新领取时取消不会触碰私有字节，只把资源明确落为可重试的失败终态。
    finalize_cancelled_job(
        session,
        run,
        file_row,
        reason_code="FILE_SCAN_CANCELLED",
    )


def _lock_contact_import_resource(
    session: Session,
    run: JobRun,
    current: datetime,
) -> None:
    import_row = session.execute(
        select(ContactImport)
        .where(
            ContactImport.tenant_id == run.tenant_id,
            ContactImport.id == run.resource_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if import_row is None:
        raise _conflict("联系人导入资源当前不可取消")
    pointer_matches = (
        (
            run.kind == "contact_import_validate"
            and import_row.validation_job_id == run.id
            and import_row.status == "validating"
        )
        or (
            run.kind == "contact_import_apply"
            and import_row.processing_job_id == run.id
            and import_row.status == "processing"
        )
    )
    if not pointer_matches or import_row.initiator_member_id != run.initiator_id:
        raise _conflict("联系人导入资源当前不可取消")
    # 尚未重新领取的导入没有在途事务可回滚；只停止后续批次并保留已生成的行快照。
    finalize_cancelled_job(
        session,
        run,
        import_row,
        reason_code="CONTACT_IMPORT_CANCELLED",
    )


def _lock_export_resource(
    session: Session,
    run: JobRun,
    current: datetime,
) -> None:
    export_row = session.execute(
        select(ExportJob)
        .where(
            ExportJob.tenant_id == run.tenant_id,
            ExportJob.id == run.resource_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if (
        export_row is None
        or export_row.job_id != run.id
        or export_row.requested_by != run.initiator_id
        or export_row.file_id is not None
        or export_row.expires_at <= current
    ):
        raise _conflict("导出资源当前不可取消")
    # Export 没有独立状态列；推进资源版本使持有旧版本的后续命令失效，且不产生结果 File。
    finalize_cancelled_job(
        session,
        run,
        export_row,
        reason_code="EXPORT_CANCELLED",
    )


def _lock_keyword_resource(
    session: Session,
    run: JobRun,
    current: datetime,
) -> None:
    scan = session.execute(
        select(KeywordScanRun)
        .where(
            KeywordScanRun.tenant_id == run.tenant_id,
            KeywordScanRun.id == run.resource_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if (
        scan is None
        or scan.job_id != run.id
        or scan.requested_by != run.initiator_id
    ):
        raise _conflict("关键词扫描资源当前不可取消")
    # 已提交的命中与成功水位保留；取消只结束本次扫描，不伪造扫描成功。
    finalize_cancelled_job(
        session,
        run,
        scan,
        reason_code="KEYWORD_SCAN_CANCELLED",
    )


def _cancel_retrying_resource(
    session: Session,
    run: JobRun,
    current: datetime,
) -> None:
    if run.kind == "file_scan":
        _lock_file_resource(session, run, current)
        return
    if run.kind in {"contact_import_validate", "contact_import_apply"}:
        _lock_contact_import_resource(session, run, current)
        return
    if run.kind == "export_generate":
        _lock_export_resource(session, run, current)
        return
    if run.kind == "keyword_scan":
        _lock_keyword_resource(session, run, current)
        return
    raise _conflict("该作业类型不支持取消")


def cancel_job(
    tenant_id: str,
    job_id: str,
    *,
    actor_id: str,
    expected_version: int,
) -> tuple[dict[str, Any], bool]:
    """Return a terminal Job immediately or persist a running cancellation request."""

    with db.session() as session:
        run = session.execute(
            select(JobRun)
            .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            .with_for_update()
        ).scalar_one_or_none()
        if run is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _JOB_NOT_FOUND_MSG, status_code=404)
        if run.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "作业版本已变化", status_code=409)

        if run.kind == "connection_remote_delete":
            raise _conflict("该作业类型不支持取消")

        current = now()
        if run.status == "pending" and run.lease_until is None:
            run.status = "cancelled"
            run.version += 1
            run.updated_at = current
            audit.record_tenant_audit(
                session,
                tenant_id=tenant_id,
                actor_id=actor_id,
                action="job.cancel",
                resource_type="job",
                resource_id=run.id,
                redacted_diff={"kind": run.kind, "previous_status": "pending"},
                trace_id=_trace_id(),
            )
            session.commit()
            return _view(run), False

        if (
            run.status == "retrying"
            and run.kind in RETRYABLE_INTERNAL_JOB_KINDS
        ):
            _cancel_retrying_resource(session, run, current)
            audit.record_tenant_audit(
                session,
                tenant_id=tenant_id,
                actor_id=actor_id,
                action="job.cancel",
                resource_type="job",
                resource_id=run.id,
                redacted_diff={"kind": run.kind, "previous_status": "retrying"},
                trace_id=_trace_id(),
            )
            session.commit()
            return _view(run), False

        if run.status == "running" and run.kind in RETRYABLE_INTERNAL_JOB_KINDS:
            if run.cancel_requested_at is not None:
                return _view(run), True
            run.cancel_requested_at = current
            run.cancel_requested_by = actor_id
            run.updated_at = current
            run.version += 1
            audit.record_tenant_audit(
                session,
                tenant_id=tenant_id,
                actor_id=actor_id,
                action="job.cancel_request",
                resource_type="job",
                resource_id=run.id,
                redacted_diff={"kind": run.kind},
                trace_id=_trace_id(),
            )
            session.commit()
            return _view(run), True

        raise _conflict("该作业当前不可取消")
