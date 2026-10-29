"""Safe manual retry policy for terminal local Jobs."""

import hashlib
import json
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import (
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VERSION_CONFLICT,
)
from app.core.request_id import get_request_id
from app.modules.contact_imports.models import ContactImport
from app.modules.developer.models import IdempotencyRecord
from app.modules.exports.models import ExportJob
from app.modules.exports.policy import required_export_permissions
from app.modules.files.models import FileRecord
from app.modules.identity import audit
from app.modules.identity.models import JobRun, Membership
from app.modules.identity.repository import permissions
from app.modules.identity.services.common import ServiceError, now
from app.modules.identity.services.jobs import _view
from app.modules.keywords.models import KeywordScanRun

RETRYABLE_INTERNAL_JOB_KINDS = frozenset(
    {
        "file_scan",
        "contact_import_validate",
        "contact_import_apply",
        "export_generate",
        "keyword_scan",
    }
)
_OPERATION = "job.retry"
_IDEMPOTENCY_TTL = timedelta(hours=24)


def _conflict(message: str) -> ServiceError:
    return ServiceError(STATE_CONFLICT, message, status_code=409)


def _request_hash(source_job_id: str, expected_version: int) -> str:
    payload = json.dumps(
        {
            "source_job_id": source_job_id,
            "source_version": expected_version,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def _existing_retry(
    session: Session,
    *,
    tenant_id: str,
    caller_member_id: str,
    idempotency_key: str,
    request_hash: str,
    current: bool = False,
) -> JobRun | None:
    lookup = select(IdempotencyRecord).where(
        IdempotencyRecord.tenant_id == tenant_id,
        IdempotencyRecord.actor_type == "member",
        IdempotencyRecord.actor_id == caller_member_id,
        IdempotencyRecord.operation == _OPERATION,
        IdempotencyRecord.key == idempotency_key,
    )
    record = session.execute(
        lookup.with_for_update() if current else lookup
    ).scalar_one_or_none()
    if record is None:
        return None
    if record.expires_at <= now():
        session.delete(record)
        session.flush()
        return None
    if record.request_hash != request_hash:
        raise _conflict("Idempotency-Key 已用于不同的重试请求")
    child = session.get(JobRun, (tenant_id, record.resource_id))
    if child is None:
        raise _conflict("重试幂等结果已失效")
    return child


def _require_active_permission(
    session: Session,
    tenant_id: str,
    member_id: str,
    codes: set[str],
    message: str,
) -> None:
    member = session.get(Membership, (tenant_id, member_id))
    current = permissions(session, tenant_id, member_id)
    if member is None or member.status != "active" or not codes.issubset(current):
        raise _conflict(message)


def _require_retry_source(source: JobRun) -> None:
    if (
        source.status != "failed"
        or source.lease_until is not None
        or source.next_retry_at is not None
    ):
        raise _conflict("只有已终止的失败作业可以重试")
    if source.kind not in RETRYABLE_INTERNAL_JOB_KINDS:
        raise _conflict("该作业类型不支持人工重试")
    if source.initiator_type != "member":
        raise _conflict("只有成员发起的内部作业可以重试")


def _new_retry_job(source: JobRun) -> JobRun:
    return JobRun(
        tenant_id=source.tenant_id,
        kind=source.kind,
        resource_type=source.resource_type,
        resource_id=source.resource_id,
        initiator_type=source.initiator_type,
        initiator_id=source.initiator_id,
        expected_resource_version=source.expected_resource_version,
        result_resource_type=None,
        result_resource_id=None,
        processed=0,
        succeeded=0,
        failed=0,
        status="pending",
        attempt=0,
        lease_until=None,
        lease_generation=0,
        next_retry_at=None,
        error_code=None,
        retry_of_job_id=source.id,
    )


def _prepare_file_scan_retry(
    session: Session,
    source: JobRun,
    child: JobRun,
) -> None:
    file_row = session.execute(
        select(FileRecord)
        .where(
            FileRecord.tenant_id == source.tenant_id,
            FileRecord.id == source.resource_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if (
        file_row is None
        or file_row.status != "failed"
        or file_row.created_by != source.initiator_id
        or file_row.purpose != "contact_import"
    ):
        raise _conflict("文件扫描资源当前不可重试")
    _require_active_permission(
        session,
        source.tenant_id,
        source.initiator_id,
        {"files.write"},
        "文件扫描发起人权限已失效",
    )
    current = now()
    file_row.status = "retrying"
    file_row.error_code = None
    file_row.updated_at = current
    file_row.version += 1
    child.expected_resource_version = file_row.version


def _prepare_contact_import_retry(
    session: Session,
    source: JobRun,
    child: JobRun,
) -> None:
    import_row = session.execute(
        select(ContactImport)
        .where(
            ContactImport.tenant_id == source.tenant_id,
            ContactImport.id == source.resource_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if import_row is None:
        raise _conflict("联系人导入资源或 Job 指针当前不可重试")
    pointer_matches = (
        import_row.initiator_member_id == source.initiator_id
        and import_row.status == "failed"
        and (
            (
                source.kind == "contact_import_validate"
                and import_row.validation_job_id == source.id
            )
            or (
                source.kind == "contact_import_apply"
                and import_row.processing_job_id == source.id
            )
        )
    )
    if not pointer_matches:
        raise _conflict("联系人导入资源或 Job 指针当前不可重试")
    required = {"contacts.import"}
    if import_row.source_kind != "manual":
        required.add("files.read")
    _require_active_permission(
        session,
        source.tenant_id,
        source.initiator_id,
        required,
        "联系人导入发起人权限已失效",
    )
    current = now()
    if source.kind == "contact_import_validate":
        import_row.status = "validating"
        import_row.validation_job_id = child.id
    else:
        import_row.status = "processing"
        import_row.processing_job_id = child.id
    import_row.updated_at = current
    import_row.version += 1
    child.expected_resource_version = import_row.version


def _prepare_export_retry(
    session: Session,
    source: JobRun,
    child: JobRun,
) -> None:
    export_row = session.execute(
        select(ExportJob)
        .where(
            ExportJob.tenant_id == source.tenant_id,
            ExportJob.id == source.resource_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    current = now()
    if (
        export_row is None
        or export_row.job_id != source.id
        or export_row.requested_by != source.initiator_id
        or export_row.file_id is not None
        or export_row.expires_at <= current
    ):
        raise _conflict("导出资源、结果或到期时间当前不可重试")
    include_full_phone = bool(export_row.filters.get("include_full_phone", False))
    _require_active_permission(
        session,
        source.tenant_id,
        source.initiator_id,
        set(
            required_export_permissions(
                export_row.dataset,
                include_full_phone,
            )
        ),
        "导出发起人权限已失效",
    )
    export_row.job_id = child.id
    export_row.updated_at = current
    export_row.version += 1
    child.expected_resource_version = export_row.version


def _prepare_keyword_scan_retry(
    session: Session,
    source: JobRun,
    child: JobRun,
) -> None:
    scan = session.execute(
        select(KeywordScanRun)
        .where(
            KeywordScanRun.tenant_id == source.tenant_id,
            KeywordScanRun.id == source.resource_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if (
        scan is None
        or scan.job_id != source.id
        or scan.requested_by != source.initiator_id
    ):
        raise _conflict("关键词扫描资源或 Job 指针当前不可重试")
    _require_active_permission(
        session,
        source.tenant_id,
        source.initiator_id,
        {"keyword_scan.run"},
        "关键词扫描发起人权限已失效",
    )
    current = now()
    scan.job_id = child.id
    scan.started_at = None
    scan.finished_at = None
    scan.updated_at = current
    scan.version += 1
    child.expected_resource_version = scan.version


def _prepare_retry_resource(
    session: Session,
    source: JobRun,
    child: JobRun,
) -> None:
    if source.kind == "file_scan":
        _prepare_file_scan_retry(session, source, child)
        return
    if source.kind in {"contact_import_validate", "contact_import_apply"}:
        _prepare_contact_import_retry(session, source, child)
        return
    if source.kind == "export_generate":
        _prepare_export_retry(session, source, child)
        return
    if source.kind == "keyword_scan":
        _prepare_keyword_scan_retry(session, source, child)
        return
    raise _conflict("该作业类型不支持人工重试")


def create_retry_job(
    tenant_id: str,
    source_job_id: str,
    caller_member_id: str,
    *,
    expected_version: int,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    """Create one immutable retry child or return its idempotent replay."""

    request_hash = _request_hash(source_job_id, expected_version)
    with db.session() as session:
        _require_active_permission(
            session,
            tenant_id,
            caller_member_id,
            {"jobs.retry"},
            "缺少 jobs.retry 权限",
        )
        existing = _existing_retry(
            session,
            tenant_id=tenant_id,
            caller_member_id=caller_member_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
        if existing is not None:
            return _view(existing), False

        source = session.execute(
            select(JobRun)
            .where(
                JobRun.tenant_id == tenant_id,
                JobRun.id == source_job_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if source is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "作业不存在", status_code=404)
        if source.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "作业版本已变化", status_code=409)
        _require_retry_source(source)

        try:
            child = _new_retry_job(source)
            session.add(child)
            session.flush()
            _prepare_retry_resource(session, source, child)

            current = now()
            trace_id = get_request_id()
            if trace_id == "-":
                trace_id = str(uuid.uuid4())
            audit.record_tenant_audit(
                session,
                tenant_id=tenant_id,
                actor_id=caller_member_id,
                action="job.retry",
                resource_type="job",
                resource_id=child.id,
                redacted_diff={
                    "source_job_id": source.id,
                    "retried_job_id": child.id,
                    "kind": source.kind,
                },
                trace_id=trace_id,
            )
            session.add(
                IdempotencyRecord(
                    tenant_id=tenant_id,
                    actor_type="member",
                    actor_id=caller_member_id,
                    operation=_OPERATION,
                    key=idempotency_key,
                    request_hash=request_hash,
                    resource_id=child.id,
                    http_status=202,
                    expires_at=current + _IDEMPOTENCY_TTL,
                )
            )
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            existing = _existing_retry(
                session,
                tenant_id=tenant_id,
                caller_member_id=caller_member_id,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                current=True,
            )
            if existing is not None:
                return _view(existing), False
            # 过期记录在唯一约束回滚后重新可见；提交恢复查询中的删除，
            # 避免每次重放都保留一条永远无法命中的幂等记录。
            session.commit()
            raise _conflict("该失败作业已创建过重试任务") from exc
        return _view(child), True
