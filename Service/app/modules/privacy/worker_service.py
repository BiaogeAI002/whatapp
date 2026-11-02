"""Claim and execute approved Contact privacy export Jobs."""

import uuid
from datetime import timedelta
from typing import Literal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.modules.exports.models import ExportJob
from app.modules.files.service import (
    delete_generated_export_file,
    stage_generated_file,
)
from app.modules.identity import audit
from app.modules.identity.models import JobRun, Membership, Tenant
from app.modules.identity.repository import permissions
from app.modules.identity.services.common import ServiceError, now
from app.modules.privacy.export_data import build_contact_privacy_export
from app.modules.privacy.models import PrivacyRequest

_LEASE = timedelta(seconds=60)


def _claimable(current):
    return or_(
        JobRun.status == "pending",
        and_(
            JobRun.status == "retrying",
            or_(
                JobRun.next_retry_at.is_(None),
                JobRun.next_retry_at <= current,
            ),
        ),
        and_(
            JobRun.status == "running",
            JobRun.lease_until.is_not(None),
            JobRun.lease_until <= current,
        ),
    )


def _claim_next_privacy_export_job() -> tuple[str, str, str, int] | None:
    current = now()
    with db.session() as session:
        job = session.execute(
            select(JobRun)
            .where(
                JobRun.kind == "privacy_export",
                _claimable(current),
            )
            .order_by(JobRun.created_at, JobRun.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        ).scalar_one_or_none()
        if job is None:
            return None
        if job.cancel_requested_at is not None:
            job.status = "cancelled"
            job.error_code = "JOB_CANCELLED"
            job.lease_until = None
            job.updated_at = current
            job.version += 1
            session.commit()
            return None
        job.status = "running"
        job.attempt += 1
        job.lease_generation += 1
        job.lease_until = current + _LEASE
        job.next_retry_at = None
        job.updated_at = current
        job.version += 1
        session.commit()
        return (
            str(job.tenant_id),
            str(job.resource_id),
            str(job.id),
            job.lease_generation,
        )


def _audit(
    session: Session,
    *,
    tenant_id: str,
    actor_id: str,
    request_id: str,
    action: str,
    result: Literal["success", "failure"],
    diff: dict[str, object],
) -> None:
    audit.record_tenant_audit(
        session,
        tenant_id=tenant_id,
        actor_id=actor_id,
        action=action,
        resource_type="privacy_request",
        resource_id=request_id,
        result=result,
        redacted_diff=diff,
        trace_id=str(uuid.uuid4()),
    )


def _fail_privacy_export_job(
    tenant_id: str,
    request_id: str,
    job_id: str,
    generation: int,
    code: str,
) -> bool:
    with db.session() as session:
        job = session.execute(
            select(JobRun)
            .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            .with_for_update()
        ).scalar_one_or_none()
        export = session.execute(
            select(ExportJob)
            .where(
                ExportJob.tenant_id == tenant_id,
                ExportJob.job_id == job_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        request = session.get(PrivacyRequest, (tenant_id, request_id))
        if (
            job is None
            or export is None
            or request is None
            or job.status != "running"
            or job.lease_generation != generation
        ):
            return False
        current = now()
        job.status = "failed"
        job.error_code = code
        job.failed = 1
        job.lease_until = None
        job.next_retry_at = None
        job.updated_at = current
        job.version += 1
        _audit(
            session,
            tenant_id=tenant_id,
            actor_id=job.initiator_id,
            request_id=request_id,
            action="privacy_export.fail",
            result="failure",
            diff={"error_code": code},
        )
        session.commit()
        return True


def process_privacy_export_job(
    tenant_id: str,
    request_id: str,
    job_id: str,
    generation: int,
    *,
    settings: Settings,
) -> bool:
    current = now()
    permission_revoked = False
    with db.session() as session:
        job = session.execute(
            select(JobRun)
            .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            .with_for_update()
        ).scalar_one_or_none()
        request = session.execute(
            select(PrivacyRequest)
            .where(
                PrivacyRequest.tenant_id == tenant_id,
                PrivacyRequest.id == request_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        export = session.execute(
            select(ExportJob)
            .where(
                ExportJob.tenant_id == tenant_id,
                ExportJob.job_id == job_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if (
            job is None
            or request is None
            or export is None
            or job.status != "running"
            or job.kind != "privacy_export"
            or job.lease_generation != generation
            or job.lease_until is None
            or job.lease_until <= current
            or request.decision != "approved"
            or request.action != "export"
            or request.job_id != job.id
            or export.dataset != "privacy_contact"
            or export.requested_by != request.requested_by
        ):
            return False
        tenant = session.get(Tenant, tenant_id)
        member = session.get(Membership, (tenant_id, job.initiator_id))
        current_permissions = permissions(session, tenant_id, job.initiator_id)
        if (
            tenant is None
            or tenant.status != "active"
            or (tenant.expires_at is not None and tenant.expires_at <= now())
            or member is None
            or member.status != "active"
            or "privacy.approve" not in current_permissions
        ):
            permission_revoked = True
        subject_id = request.subject_id
        requester_id = request.requested_by
        expires_at = export.expires_at
    if permission_revoked:
        return _fail_privacy_export_job(
            tenant_id,
            request_id,
            job_id,
            generation,
            "PRIVACY_EXPORT_PERMISSION_REVOKED",
        )

    generated_storage_key: str | None = None
    try:
        with db.session() as session:
            content, counts = build_contact_privacy_export(
                session,
                tenant_id,
                subject_id,
            )
        with db.session() as session:
            job = session.execute(
                select(JobRun)
                .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
                .with_for_update()
            ).scalar_one()
            request = session.get(PrivacyRequest, (tenant_id, request_id))
            export = session.execute(
                select(ExportJob)
                .where(
                    ExportJob.tenant_id == tenant_id,
                    ExportJob.job_id == job_id,
                )
                .with_for_update()
            ).scalar_one()
            if (
                request is None
                or request.decision != "approved"
                or request.action != "export"
                or request.job_id != job.id
                or job.status != "running"
                or job.lease_generation != generation
                or job.lease_until is None
                or job.lease_until <= now()
            ):
                return False
            # 报告生成可能耗时；发布私有文件前重新验证租户与审批人，避免撤权后产出 PII。
            tenant = session.get(Tenant, tenant_id, with_for_update=True)
            member = session.get(Membership, (tenant_id, job.initiator_id), with_for_update=True)
            if (
                tenant is None
                or tenant.status != "active"
                or (tenant.expires_at is not None and tenant.expires_at <= now())
                or member is None
                or member.status != "active"
                or "privacy.approve" not in permissions(session, tenant_id, job.initiator_id)
            ):
                raise ServiceError(
                    "PRIVACY_EXPORT_PERMISSION_REVOKED", "隐私导出审批权限已失效", status_code=403
                )
            file_row = stage_generated_file(
                session,
                tenant_id,
                requester_id,
                purpose="export",
                filename=f"contact-privacy-{request_id[:8]}.json",
                content=content,
                expires_at=expires_at,
                suffix=".json",
                declared_mime="application/json; charset=utf-8",
                detected_mime="application/json",
                scan_engine="internal_privacy_export",
                settings=settings,
            )
            generated_storage_key = file_row.storage_key
            export.file_id = file_row.id
            export.version += 1
            export.updated_at = now()
            processed = sum(counts.values())
            job.status = "succeeded"
            job.processed = processed
            job.succeeded = processed
            job.failed = 0
            job.result_resource_type = "file"
            job.result_resource_id = file_row.id
            job.lease_until = None
            job.updated_at = now()
            job.version += 1
            _audit(
                session,
                tenant_id=tenant_id,
                actor_id=job.initiator_id,
                request_id=request_id,
                action="privacy_export.complete",
                result="success",
                diff={
                    "file_id": file_row.id,
                    "counts": counts,
                },
            )
            session.commit()
        return True
    except ServiceError as exc:
        if generated_storage_key is not None:
            delete_generated_export_file(generated_storage_key, settings)
        return _fail_privacy_export_job(
            tenant_id,
            request_id,
            job_id,
            generation,
            exc.code,
        )
    except Exception:
        if generated_storage_key is not None:
            delete_generated_export_file(generated_storage_key, settings)
        return _fail_privacy_export_job(
            tenant_id,
            request_id,
            job_id,
            generation,
            "PRIVACY_EXPORT_GENERATION_FAILED",
        )
