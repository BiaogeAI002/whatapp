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
    file_row.status = "failed"
    file_row.error_code = "FILE_SCAN_CANCELLED"
    file_row.updated_at = current
    file_row.version += 1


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
    import_row.status = "cancelled"
    import_row.updated_at = current
    import_row.version += 1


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
    export_row.updated_at = current
    export_row.version += 1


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
    scan.finished_at = current
    scan.updated_at = current
    scan.version += 1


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
            run.status = "cancelled"
            run.error_code = "JOB_CANCELLED"
            run.lease_until = None
            run.next_retry_at = None
            run.updated_at = current
            run.version += 1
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
