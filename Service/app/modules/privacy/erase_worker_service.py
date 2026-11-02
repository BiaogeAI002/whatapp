"""Claim and execute approved Contact privacy erase Jobs."""

import hashlib
import json
import uuid
from datetime import timedelta
from typing import Literal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.modules.conversations.models import Contact
from app.modules.identity import audit
from app.modules.identity.models import JobRun, Membership, Tenant
from app.modules.identity.repository import permissions
from app.modules.identity.services.common import ServiceError, now
from app.modules.privacy.erase_data import preflight_contact_erase
from app.modules.privacy.erase_database import erase_contact_database
from app.modules.privacy.erase_files import (
    ensure_erase_file_tasks,
    process_pending_erase_files,
)
from app.modules.privacy.models import (
    PrivacyEraseFile,
    PrivacyEraseReceipt,
    PrivacyRequest,
)

_LEASE = timedelta(seconds=60)
_RETRY_DELAY = timedelta(seconds=5)
_MAX_FILE_ATTEMPTS = 3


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


def _claim_next_privacy_erase_job() -> tuple[str, str, str, int] | None:
    current = now()
    with db.session() as session:
        job = session.execute(
            select(JobRun)
            .where(
                JobRun.kind == "privacy_erase",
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
            job.next_retry_at = None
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


def _claim_is_current(
    job: JobRun,
    *,
    generation: int,
    current,
) -> bool:
    return (
        job.status == "running"
        and job.lease_generation == generation
        and job.lease_until is not None
        and job.lease_until > current
    )


def _approver_has_permission(
    session: Session,
    tenant_id: str,
    member_id: str,
) -> bool:
    tenant = session.get(Tenant, tenant_id, with_for_update=True)
    member = session.get(Membership, (tenant_id, member_id), with_for_update=True)
    return bool(
        tenant is not None
        and tenant.status == "active"
        and (tenant.expires_at is None or tenant.expires_at > now())
        and member is not None
        and member.status == "active"
        and "privacy.approve" in permissions(session, tenant_id, member_id)
    )


def _validate_live_claim(
    tenant_id: str,
    request_id: str,
    job_id: str,
    generation: int,
) -> bool:
    current = now()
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
        contact = (
            session.get(Contact, (tenant_id, request.subject_id)) if request is not None else None
        )
        if (
            job is None
            or request is None
            or contact is None
            or not _claim_is_current(job, generation=generation, current=current)
            or job.kind != "privacy_erase"
            or request.decision != "approved"
            or request.action != "erase"
            or request.job_id != job.id
            or request.subject_type != "contact"
            or contact.erased_at is not None
        ):
            return False
        if not _approver_has_permission(session, tenant_id, job.initiator_id):
            raise ServiceError(
                "PRIVACY_ERASE_PERMISSION_REVOKED",
                "隐私擦除审批人权限已失效",
                status_code=403,
            )
    return True


def _ensure_receipt_exists(
    tenant_id: str,
    request_id: str,
    job_id: str,
) -> str:
    with db.session() as session:
        job = session.get(JobRun, (tenant_id, job_id))
        request = session.get(PrivacyRequest, (tenant_id, request_id))
        if job is None or request is None:
            raise ServiceError(
                "PRIVACY_ERASE_JOB_INVALID",
                "隐私擦除 Job 或请求不存在",
                status_code=409,
            )
        receipt = session.execute(
            select(PrivacyEraseReceipt).where(
                PrivacyEraseReceipt.tenant_id == tenant_id,
                PrivacyEraseReceipt.request_id == request_id,
            )
        ).scalar_one_or_none()
        if receipt is None:
            receipt = PrivacyEraseReceipt(
                tenant_id=tenant_id,
                request_id=request_id,
                job_id=job_id,
                contact_id=request.subject_id,
                phase="preflight",
                counts={},
                files_total=0,
                files_deleted=0,
                evidence_sha256=None,
                completed_at=None,
                error_code=None,
            )
            session.add(receipt)
            session.flush()
        receipt_id = receipt.id
        session.commit()
    return receipt_id


def _prepare_receipt(
    tenant_id: str,
    request_id: str,
    job_id: str,
) -> str:
    receipt_id = _ensure_receipt_exists(tenant_id, request_id, job_id)
    with db.session() as session:
        receipt = session.execute(
            select(PrivacyEraseReceipt)
            .where(
                PrivacyEraseReceipt.tenant_id == tenant_id,
                PrivacyEraseReceipt.id == receipt_id,
            )
            .with_for_update()
        ).scalar_one()
        plan = preflight_contact_erase(
            session,
            tenant_id,
            receipt.contact_id,
        )
        ensure_erase_file_tasks(session, receipt, plan)
        session.commit()
    return receipt_id


def _file_state(
    tenant_id: str,
    receipt_id: str,
) -> dict[str, int]:
    with db.session() as session:
        rows = session.execute(
            select(PrivacyEraseFile.status, func.count(PrivacyEraseFile.id))
            .where(
                PrivacyEraseFile.tenant_id == tenant_id,
                PrivacyEraseFile.receipt_id == receipt_id,
            )
            .group_by(PrivacyEraseFile.status)
        ).all()
    return {str(status): int(count) for status, count in rows}


def _set_retrying(
    tenant_id: str,
    job_id: str,
    generation: int,
    *,
    error_code: str | None = None,
) -> bool:
    current = now()
    with db.session() as session:
        job = session.execute(
            select(JobRun)
            .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            .with_for_update()
        ).scalar_one_or_none()
        if job is None or not _claim_is_current(job, generation=generation, current=current):
            return False
        job.status = "retrying"
        job.error_code = error_code
        job.lease_until = None
        job.next_retry_at = current + _RETRY_DELAY
        job.updated_at = current
        job.version += 1
        session.commit()
    return True


def _fail_privacy_erase_job(
    tenant_id: str,
    request_id: str,
    job_id: str,
    generation: int,
    code: str,
) -> bool:
    current = now()
    with db.session() as session:
        job = session.execute(
            select(JobRun)
            .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            .with_for_update()
        ).scalar_one_or_none()
        request = session.get(PrivacyRequest, (tenant_id, request_id))
        if (
            job is None
            or request is None
            or not _claim_is_current(job, generation=generation, current=current)
        ):
            return False
        receipt = session.execute(
            select(PrivacyEraseReceipt).where(
                PrivacyEraseReceipt.tenant_id == tenant_id,
                PrivacyEraseReceipt.request_id == request_id,
            )
        ).scalar_one_or_none()
        if receipt is None:
            receipt = PrivacyEraseReceipt(
                tenant_id=tenant_id,
                request_id=request_id,
                job_id=job_id,
                contact_id=request.subject_id,
                phase="failed",
                counts={},
                files_total=0,
                files_deleted=0,
                evidence_sha256=None,
                completed_at=current,
                error_code=code,
            )
            session.add(receipt)
        else:
            receipt.phase = "failed"
            receipt.completed_at = current
            receipt.error_code = code
            receipt.updated_at = current
            receipt.version += 1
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
            action="privacy_erase.fail",
            result="failure",
            diff={"error_code": code},
        )
        session.commit()
    return True


def _reset_retryable_file_failures(
    tenant_id: str,
    receipt_id: str,
) -> None:
    current = now()
    with db.session() as session:
        tasks = list(
            session.scalars(
                select(PrivacyEraseFile)
                .where(
                    PrivacyEraseFile.tenant_id == tenant_id,
                    PrivacyEraseFile.receipt_id == receipt_id,
                    PrivacyEraseFile.status == "failed",
                    PrivacyEraseFile.attempt < _MAX_FILE_ATTEMPTS,
                )
                .with_for_update()
            )
        )
        for task in tasks:
            task.status = "pending"
            task.error_code = None
            task.updated_at = current
            task.version += 1
        session.commit()


def _evidence_hash(counts: dict[str, int], file_ids: list[str]) -> str:
    payload = json.dumps(
        {
            "counts": counts,
            "file_ids": sorted(file_ids),
            "schema_version": "contact-privacy-erase-v1",
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return hashlib.sha256(payload).hexdigest()


def _finalize_database_erase(
    tenant_id: str,
    request_id: str,
    job_id: str,
    generation: int,
    receipt_id: str,
) -> bool:
    current = now()
    try:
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
            receipt = session.execute(
                select(PrivacyEraseReceipt)
                .where(
                    PrivacyEraseReceipt.tenant_id == tenant_id,
                    PrivacyEraseReceipt.id == receipt_id,
                )
                .with_for_update()
            ).scalar_one_or_none()
            if (
                job is None
                or request is None
                or receipt is None
                or not _claim_is_current(job, generation=generation, current=current)
                or not _approver_has_permission(session, tenant_id, job.initiator_id)
            ):
                return False
            plan = preflight_contact_erase(
                session,
                tenant_id,
                request.subject_id,
            )
            if plan.counts != receipt.counts:
                raise ServiceError(
                    "PRIVACY_ERASE_SCOPE_CHANGED",
                    "隐私擦除范围在文件阶段后发生变化",
                    status_code=409,
                )
            counts = erase_contact_database(session, plan)
            file_ids = list(
                session.scalars(
                    select(PrivacyEraseFile.file_id).where(
                        PrivacyEraseFile.tenant_id == tenant_id,
                        PrivacyEraseFile.receipt_id == receipt_id,
                        PrivacyEraseFile.status == "deleted",
                    )
                )
            )
            receipt.phase = "succeeded"
            receipt.counts = plan.counts
            receipt.files_deleted = len(file_ids)
            receipt.evidence_sha256 = _evidence_hash(counts, file_ids)
            receipt.completed_at = current
            receipt.error_code = None
            receipt.updated_at = current
            receipt.version += 1
            job.status = "succeeded"
            job.processed = sum(counts.values()) + len(file_ids)
            job.succeeded = job.processed
            job.failed = 0
            job.result_resource_type = "privacy_request"
            job.result_resource_id = request_id
            job.lease_until = None
            job.next_retry_at = None
            job.error_code = None
            job.updated_at = current
            job.version += 1
            _audit(
                session,
                tenant_id=tenant_id,
                actor_id=job.initiator_id,
                request_id=request_id,
                action="privacy_erase.complete",
                result="success",
                diff={
                    "counts": counts,
                    "files_deleted": len(file_ids),
                },
            )
            session.commit()
        return True
    except ServiceError as exc:
        return _fail_privacy_erase_job(
            tenant_id,
            request_id,
            job_id,
            generation,
            exc.code,
        )
    except Exception:
        return _fail_privacy_erase_job(
            tenant_id,
            request_id,
            job_id,
            generation,
            "PRIVACY_ERASE_DATABASE_FAILED",
        )


def process_privacy_erase_job(
    tenant_id: str,
    request_id: str,
    job_id: str,
    generation: int,
    *,
    settings: Settings,
) -> bool:
    try:
        if not _validate_live_claim(
            tenant_id,
            request_id,
            job_id,
            generation,
        ):
            return False
        receipt_id = _prepare_receipt(tenant_id, request_id, job_id)
        process_pending_erase_files(
            tenant_id=tenant_id,
            receipt_id=receipt_id,
            generation=generation,
            settings=settings,
        )
        states = _file_state(tenant_id, receipt_id)
        failed = states.get("failed", 0)
        if failed:
            _reset_retryable_file_failures(tenant_id, receipt_id)
            after_reset = _file_state(tenant_id, receipt_id)
            if after_reset.get("failed", 0):
                return _fail_privacy_erase_job(
                    tenant_id,
                    request_id,
                    job_id,
                    generation,
                    "PRIVACY_ERASE_FILE_DELETE_FAILED",
                )
            return _set_retrying(
                tenant_id,
                job_id,
                generation,
                error_code="PRIVACY_ERASE_FILE_RETRYING",
            )
        if states.get("pending", 0):
            return _set_retrying(
                tenant_id,
                job_id,
                generation,
                error_code="PRIVACY_ERASE_FILE_RETRYING",
            )
        return _finalize_database_erase(
            tenant_id,
            request_id,
            job_id,
            generation,
            receipt_id,
        )
    except ServiceError as exc:
        return _fail_privacy_erase_job(
            tenant_id,
            request_id,
            job_id,
            generation,
            exc.code,
        )
    except Exception:
        return _fail_privacy_erase_job(
            tenant_id,
            request_id,
            job_id,
            generation,
            "PRIVACY_ERASE_GENERATION_FAILED",
        )
