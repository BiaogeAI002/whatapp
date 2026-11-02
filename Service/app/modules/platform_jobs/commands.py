"""Transactional P-only command services for global Platform Jobs."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from app import db
from app.core.errors import RESOURCE_NOT_FOUND, STATE_CONFLICT, VERSION_CONFLICT
from app.core.request_id import get_request_id
from app.modules.identity import audit
from app.modules.identity.services.common import ServiceError
from app.modules.platform_jobs.models import PlatformJobRun
from app.modules.platform_jobs.service import job_view

DOMAIN_VERIFICATION_KIND = "domain_verification"
_JOB_NOT_FOUND = "平台作业不存在"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _trace_id() -> str:
    value = get_request_id()
    return value if value != "-" else "platform-job-command"


def _conflict(message: str) -> ServiceError:
    return ServiceError(STATE_CONFLICT, message, status_code=409)


def cancel_platform_job(
    job_id: str,
    *,
    actor_id: str,
    expected_version: int,
) -> tuple[dict[str, Any], bool]:
    """Cancel immediately, persist a running request, or replay its current result."""

    with db.session() as session:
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
            row.processed = 1
            row.succeeded = 0
            row.failed = 1
            row.lease_until = None
            row.next_retry_at = None
            row.error_code = None
            action = "platform.job.cancel"
            accepted = False
        elif row.status == "running":
            action = "platform.job.cancel_request"
            accepted = True
        else:
            raise _conflict("该平台作业当前不可取消")

        audit.record_platform_audit(
            session,
            actor_id=actor_id,
            actor_type="platform_member",
            action=action,
            target_tenant_id=None,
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
