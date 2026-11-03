"""Transactional P-only command services for global Platform Jobs."""

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import db
from app.core.errors import (
    FORBIDDEN,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VERSION_CONFLICT,
)
from app.core.request_id import get_request_id
from app.modules.identity import audit
from app.modules.identity.models import (
    Tenant,
    TenantDomain,
)
from app.modules.identity.services.common import ServiceError
from app.modules.platform_jobs.authorization import platform_member_has_permission
from app.modules.platform_jobs.models import PlatformIdempotencyRecord, PlatformJobRun
from app.modules.platform_jobs.service import find_active_domain_job, job_view

DOMAIN_VERIFICATION_KIND = "domain_verification"
RETRYABLE_ERROR_CODE = "DNS_RETRY_EXHAUSTED"
_RETRY_OPERATION = "platform_job.retry"
_IDEMPOTENCY_TTL = timedelta(hours=24)
_JOB_NOT_FOUND = "平台作业不存在"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _trace_id() -> str:
    value = get_request_id()
    return value if value != "-" else "platform-job-command"


def _conflict(message: str) -> ServiceError:
    return ServiceError(STATE_CONFLICT, message, status_code=409)


def _require_permission(
    session: Any,
    membership_id: str,
    permission: str,
    message: str,
) -> None:
    if not platform_member_has_permission(session, membership_id, permission):
        raise ServiceError(FORBIDDEN, message, status_code=403)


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
    session: Any,
    *,
    actor_id: str,
    idempotency_key: str,
    request_hash: str,
    current: bool = False,
) -> PlatformJobRun | None:
    lookup = select(PlatformIdempotencyRecord).where(
        PlatformIdempotencyRecord.platform_membership_id == actor_id,
        PlatformIdempotencyRecord.operation == _RETRY_OPERATION,
        PlatformIdempotencyRecord.key == idempotency_key,
    )
    record = session.execute(
        lookup.with_for_update() if current else lookup
    ).scalar_one_or_none()
    if record is None:
        return None
    if record.expires_at <= _now():
        session.delete(record)
        session.flush()
        return None
    if record.request_hash != request_hash:
        raise _conflict("Idempotency-Key 已用于不同的平台重试请求")
    if record.resource_id is None:
        raise _conflict("平台重试幂等结果已失效")
    child_query = select(PlatformJobRun).where(
        PlatformJobRun.id == record.resource_id
    )
    child = session.execute(child_query).scalar_one_or_none()
    if child is None:
        raise _conflict("平台重试幂等结果已失效")
    return child


def cancel_platform_job(
    job_id: str,
    *,
    actor_id: str,
    expected_version: int,
) -> tuple[dict[str, Any], bool]:
    """Cancel immediately, persist a running request, or replay its current result."""

    with db.session() as session:
        _require_permission(
            session,
            actor_id,
            "platform.jobs.cancel",
            "缺少 platform.jobs.cancel 权限",
        )
        row = session.execute(
            select(PlatformJobRun)
            .where(PlatformJobRun.id == job_id)
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _JOB_NOT_FOUND, status_code=404)
        if row.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "作业版本已变化", status_code=409)
        if row.kind != DOMAIN_VERIFICATION_KIND:
            raise _conflict("该平台作业类型不支持取消")

        if row.status == "cancelled" and row.cancel_requested_at is not None:
            return job_view(row), False
        if row.status == "running" and row.cancel_requested_at is not None:
            return job_view(row), True
        if row.status in {"succeeded", "failed", "cancelled"}:
            raise _conflict("该平台作业当前不可取消")

        current = _now()
        previous_status = row.status
        row.cancel_requested_at = current
        row.cancel_requested_by = actor_id
        row.updated_at = current
        row.version += 1
        if row.status in {"pending", "retrying"}:
            row.status = "cancelled"
            row.lease_until = None
            row.next_retry_at = None
            row.error_code = "JOB_CANCELLED"
            action = "platform.job.cancel"
            accepted = False
        elif row.status == "running":
            action = "platform.job.cancel_request"
            accepted = True
        else:
            raise _conflict("该平台作业当前不可取消")

        target_tenant_id = (
            session.execute(
                select(TenantDomain.tenant_id).where(
                    TenantDomain.id == row.resource_id
                )
            ).scalar_one_or_none()
            if row.resource_type == "domain"
            else None
        )
        audit.record_platform_audit(
            session,
            actor_id=actor_id,
            actor_type="platform_member",
            action=action,
            target_tenant_id=target_tenant_id,
            resource_type="platform_job",
            resource_id=row.id,
            redacted_metadata={
                "kind": row.kind,
                "previous_status": previous_status,
            },
            trace_id=_trace_id(),
        )
        session.commit()
        return job_view(row), accepted


def _require_retry_source(source: PlatformJobRun) -> None:
    if source.kind != DOMAIN_VERIFICATION_KIND:
        raise _conflict("该平台作业类型不支持重试")
    if (
        source.status != "failed"
        or source.lease_until is not None
        or source.next_retry_at is not None
    ):
        raise _conflict("只有已终止的失败平台作业可以重试")
    if source.error_code != RETRYABLE_ERROR_CODE:
        raise _conflict("该平台作业错误码不允许重试")


def _require_initiator(session: Any, source: PlatformJobRun) -> None:
    if source.initiator_type != "platform_member":
        raise _conflict("原发起人不是平台成员")
    if not platform_member_has_permission(
        session,
        source.initiator_id,
        "platform.tenant.update",
    ):
        raise _conflict("原发起人权限已失效")


def _validate_retry_domain(
    session: Any,
    source: PlatformJobRun,
    domain: TenantDomain,
) -> None:
    if (
        source.resource_type != "domain"
        or source.resource_id != domain.id
        or domain.version != source.expected_resource_version
        or domain.verified_at is not None
    ):
        raise _conflict("域名已变化，不能重试")
    tenant = session.execute(
        select(Tenant)
        .where(Tenant.id == domain.tenant_id, Tenant.status == "active")
        .with_for_update()
    ).scalar_one_or_none()
    if tenant is None:
        raise _conflict("租户当前不可重试")


def _new_retry_child(source: PlatformJobRun, *, now: datetime) -> PlatformJobRun:
    return PlatformJobRun(
        id=str(uuid.uuid4()),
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
        retry_of_job_id=source.id,
        cancel_requested_at=None,
        cancel_requested_by=None,
        lease_generation=0,
        next_retry_at=None,
        error_code=None,
        created_at=now,
        updated_at=now,
        version=1,
    )


def create_retry_job(
    source_job_id: str,
    *,
    actor_id: str,
    expected_version: int,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    """Create one immutable child or return an identical idempotent replay."""

    request_hash = _request_hash(source_job_id, expected_version)
    current = _now()
    with db.session() as preflight:
        _require_permission(
            preflight,
            actor_id,
            "platform.jobs.retry",
            "缺少 platform.jobs.retry 权限",
        )
        source_reference = preflight.execute(
            select(PlatformJobRun).where(PlatformJobRun.id == source_job_id)
        ).scalar_one_or_none()
        if source_reference is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _JOB_NOT_FOUND, status_code=404)
        reference = (
            source_reference.kind,
            source_reference.resource_type,
            source_reference.resource_id,
        )

    kind, resource_type, resource_id = reference
    if kind != DOMAIN_VERIFICATION_KIND or resource_type != "domain":
        raise _conflict("该平台作业类型不支持重试")

    with db.session() as session:
        # Domain 行锁先于 Job 行锁，和普通 verify 共用串行化点。
        domain = session.execute(
            select(TenantDomain)
            .where(TenantDomain.id == resource_id)
            .with_for_update()
        ).scalar_one_or_none()
        if domain is None:
            raise _conflict("域名已变化，不能重试")
        _require_permission(
            session,
            actor_id,
            "platform.jobs.retry",
            "缺少 platform.jobs.retry 权限",
        )
        source = session.execute(
            select(PlatformJobRun)
            .where(PlatformJobRun.id == source_job_id)
            .with_for_update()
        ).scalar_one_or_none()
        if source is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _JOB_NOT_FOUND, status_code=404)
        if source.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "作业版本已变化", status_code=409)

        # 重放也必须经过原发起人和资源现状复验，避免撤权后继续返回旧 child。
        _require_retry_source(source)
        _require_initiator(session, source)
        _validate_retry_domain(session, source, domain)

        existing = _existing_retry(
            session,
            actor_id=actor_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            current=True,
        )
        if existing is not None:
            return job_view(existing), False

        existing_child = session.execute(
            select(PlatformJobRun)
            .where(PlatformJobRun.retry_of_job_id == source.id)
            .with_for_update()
        ).scalar_one_or_none()
        if existing_child is not None:
            raise _conflict("该平台作业已创建重试任务")
        active_job = find_active_domain_job(
            session,
            domain_id=source.resource_id,
            expected_version=source.expected_resource_version,
        )
        if active_job is not None:
            raise _conflict("该域名版本已有活动验证作业")

        child = _new_retry_child(source, now=current)
        session.add(child)
        session.flush()
        session.add(
            PlatformIdempotencyRecord(
                platform_membership_id=actor_id,
                operation=_RETRY_OPERATION,
                key=idempotency_key,
                request_hash=request_hash,
                resource_id=child.id,
                http_status=202,
                expires_at=current + _IDEMPOTENCY_TTL,
                created_at=current,
                updated_at=current,
                version=1,
            )
        )
        audit.record_platform_audit(
            session,
            actor_id=actor_id,
            actor_type="platform_member",
            action="platform.job.retry",
            target_tenant_id=domain.tenant_id,
            resource_type="platform_job",
            resource_id=child.id,
            redacted_metadata={
                "kind": source.kind,
                "source_job_id": source.id,
                "retried_job_id": child.id,
                "source_version": source.version,
            },
            trace_id=_trace_id(),
        )
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            existing = _existing_retry(
                session,
                actor_id=actor_id,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                current=True,
            )
            if existing is not None:
                return job_view(existing), False
            raise _conflict("该平台作业已创建重试任务") from exc
        return job_view(child), True
