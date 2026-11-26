"""Tenant privacy request lifecycle and approval Job transaction."""

import base64
import binascii
import hashlib
import json
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import (
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VERSION_CONFLICT,
)
from app.modules.conversations.models import Contact
from app.modules.developer.idempotency import find_idempotency_record
from app.modules.developer.models import IdempotencyRecord
from app.modules.exports.models import ExportJob
from app.modules.files.downloads import issue_private_file_download_ticket
from app.modules.files.models import FileRecord
from app.modules.identity import audit
from app.modules.identity.models import JobRun
from app.modules.identity.services.common import ServiceError, now
from app.modules.identity.services.jobs import _view as job_view
from app.modules.privacy.models import PrivacyEraseReceipt, PrivacyRequest
from app.modules.privacy.schemas import CreatePrivacyRequest

_NOT_FOUND = "隐私请求不存在"
_CURSOR_ERROR = "cursor 无效或已失效"
_EXPORT_LIFETIME = timedelta(hours=24)
_REMOTE_COPY_NOTICE = (
    "本地业务记录及派生文件已清除；WhatsApp/Evolution 远端副本和既有备份"
    "不由此操作撤回，备份按保留期淘汰。"
)


def _conflict(message: str) -> ServiceError:
    return ServiceError(STATE_CONFLICT, message, status_code=409)


def _view(row: PrivacyRequest) -> dict[str, Any]:
    return {
        "id": row.id,
        "subject_type": row.subject_type,
        "subject_id": row.subject_id,
        "action": row.action,
        "reason": row.reason,
        "decision": row.decision,
        "requested_by": row.requested_by,
        "job_id": row.job_id,
        "decided_by": row.decided_by,
        "decided_at": row.decided_at,
        "decision_reason": row.decision_reason,
        "created_at": row.created_at,
        "version": row.version,
    }


def _request_hash(body: CreatePrivacyRequest) -> str:
    payload = {
        "subject_type": body.subject_type,
        "subject_id": str(body.subject_id),
        "action": body.action,
        "reason": body.reason,
    }
    return hashlib.sha256(
        json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def _fingerprint(tenant_id: str, decision: str | None) -> str:
    return hashlib.sha256(
        f"{tenant_id}:{decision or ''}".encode()
    ).hexdigest()


def _encode_cursor(row: PrivacyRequest, fingerprint: str) -> str:
    payload = {
        "v": 1,
        "created_at": row.created_at.isoformat(),
        "id": row.id,
        "filters": fingerprint,
    }
    return base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode()
    ).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[str, str, str]:
    try:
        payload = json.loads(
            base64.b64decode(
                cursor + "=" * (-len(cursor) % 4),
                altchars=b"-_",
                validate=True,
            )
        )
        if (
            not isinstance(payload, dict)
            or payload.get("v") != 1
            or not isinstance(payload.get("created_at"), str)
            or not isinstance(payload.get("id"), str)
            or not isinstance(payload.get("filters"), str)
        ):
            raise ValueError
        created_at = str(payload["created_at"])
        anchor = str(uuid.UUID(payload["id"]))
        fingerprint = str(payload["filters"])
        if len(fingerprint) != 64:
            raise ValueError
        return created_at, anchor, fingerprint
    except (
        binascii.Error,
        UnicodeDecodeError,
        ValueError,
        KeyError,
        TypeError,
        json.JSONDecodeError,
    ) as exc:
        raise ServiceError(
            INVALID_REQUEST,
            _CURSOR_ERROR,
            status_code=400,
        ) from exc


def _replayed_request(
    session: Session,
    *,
    tenant_id: str,
    record: IdempotencyRecord,
) -> PrivacyRequest:
    """幂等记录 → 原请求；记录已过期由共享 helper 处理，这里只处理结果失效。"""

    if record.resource_id is None:
        raise _conflict("Idempotency-Key 已用于不同的隐私请求")
    row = session.get(PrivacyRequest, (tenant_id, record.resource_id))
    if row is None:
        raise _conflict("隐私请求幂等结果已失效")
    return row


def _require_contact(session: Session, tenant_id: str, subject_id: str) -> None:
    row = session.execute(
        select(Contact.id).where(
            Contact.tenant_id == tenant_id,
            Contact.id == subject_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise _conflict("隐私请求主体不存在或当前不支持")


def create_request(
    tenant_id: str,
    member_id: str,
    body: CreatePrivacyRequest,
    *,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    request_hash = _request_hash(body)
    with db.session() as session:
        existing = find_idempotency_record(
            session,
            tenant_id=tenant_id,
            member_id=member_id,
            operation="privacy.create",
            key=idempotency_key,
            request_hash=request_hash,
            conflict_message="Idempotency-Key 已用于不同的隐私请求",
        )
        if existing is not None:
            return _view(
                _replayed_request(session, tenant_id=tenant_id, record=existing)
            ), False
        if body.subject_type != "contact":
            raise _conflict("该隐私主体类型尚未接入")
        _require_contact(session, tenant_id, str(body.subject_id))
        row = PrivacyRequest(
            tenant_id=tenant_id,
            subject_type=body.subject_type,
            subject_id=str(body.subject_id),
            action=body.action,
            reason=body.reason,
            decision="pending",
            requested_by=member_id,
        )
        session.add(row)
        session.flush()
        current = now()
        session.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                actor_type="member",
                actor_id=member_id,
                operation="privacy.create",
                key=idempotency_key,
                request_hash=request_hash,
                resource_id=row.id,
                http_status=201,
                expires_at=current + timedelta(hours=24),
            )
        )
        try:
            # 审计 helper 自带 flush；必须和 commit 共用异常边界，否则并发重复键
            # 会在审计处抛出并绕过下面的回读恢复。
            audit.record_tenant_audit(
                session,
                tenant_id=tenant_id,
                actor_id=member_id,
                action="privacy_request.create",
                resource_type="privacy_request",
                resource_id=row.id,
                redacted_diff={
                    "subject_type": row.subject_type,
                    "action": row.action,
                },
            )
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            existing = find_idempotency_record(
                session,
                tenant_id=tenant_id,
                member_id=member_id,
                operation="privacy.create",
                key=idempotency_key,
                request_hash=request_hash,
                conflict_message="Idempotency-Key 已用于不同的隐私请求",
                current=True,
            )
            if existing is not None:
                return _view(
                    _replayed_request(
                        session, tenant_id=tenant_id, record=existing
                    )
                ), False
            raise _conflict("隐私请求创建冲突") from exc
        return _view(row), True


def list_requests(
    tenant_id: str,
    *,
    decision: str | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    fingerprint = _fingerprint(tenant_id, decision)
    with db.session() as session:
        statement = select(PrivacyRequest).where(
            PrivacyRequest.tenant_id == tenant_id
        )
        if decision is not None:
            statement = statement.where(PrivacyRequest.decision == decision)
        if cursor is not None:
            created_at, anchor_id, cursor_filters = _decode_cursor(cursor)
            if cursor_filters != fingerprint:
                raise ServiceError(INVALID_REQUEST, _CURSOR_ERROR, status_code=400)
            anchor_time = session.execute(
                select(PrivacyRequest.created_at).where(
                    PrivacyRequest.tenant_id == tenant_id,
                    PrivacyRequest.id == anchor_id,
                )
            ).scalar_one_or_none()
            if anchor_time is None or anchor_time.isoformat() != created_at:
                raise ServiceError(INVALID_REQUEST, _CURSOR_ERROR, status_code=400)
            statement = statement.where(
                or_(
                    PrivacyRequest.created_at < anchor_time,
                    and_(
                        PrivacyRequest.created_at == anchor_time,
                        PrivacyRequest.id < anchor_id,
                    ),
                )
            )
        rows = list(
            session.execute(
                statement.order_by(
                    PrivacyRequest.created_at.desc(),
                    PrivacyRequest.id.desc(),
                ).limit(limit + 1)
            ).scalars()
        )
        page = rows[:limit]
        next_cursor = (
            _encode_cursor(page[-1], fingerprint)
            if len(rows) > limit and page
            else None
        )
        return [_view(row) for row in page], next_cursor


def get_request(
    tenant_id: str,
    member_id: str,
    request_id: str,
    *,
    can_review: bool,
) -> dict[str, Any]:
    with db.session() as session:
        row = session.get(PrivacyRequest, (tenant_id, request_id))
        if row is None or (not can_review and row.requested_by != member_id):
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        return _view(row)


def reject_request(
    tenant_id: str,
    member_id: str,
    request_id: str,
    *,
    reason: str,
    expected_version: int,
) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(PrivacyRequest)
            .where(
                PrivacyRequest.tenant_id == tenant_id,
                PrivacyRequest.id == request_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        if row.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "隐私请求版本已变化", status_code=409)
        if row.decision != "pending":
            raise _conflict("该隐私请求已经完成审批")
        row.decision = "rejected"
        row.decided_by = member_id
        row.decided_at = now()
        row.decision_reason = reason
        row.version += 1
        audit.record_tenant_audit(
            session,
            tenant_id=tenant_id,
            actor_id=member_id,
            action="privacy_request.reject",
            resource_type="privacy_request",
            resource_id=row.id,
            redacted_diff={"decision": "rejected"},
        )
        session.commit()
        return _view(row)


def approve_request(
    tenant_id: str,
    member_id: str,
    request_id: str,
    *,
    expected_version: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    with db.session() as session:
        row = session.execute(
            select(PrivacyRequest)
            .where(
                PrivacyRequest.tenant_id == tenant_id,
                PrivacyRequest.id == request_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        if row.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "隐私请求版本已变化", status_code=409)
        if row.decision != "pending":
            raise _conflict("该隐私请求已经完成审批")
        if row.requested_by == member_id:
            raise ServiceError(
                "FORBIDDEN",
                "申请人不能审批自己的隐私请求",
                status_code=403,
            )
        _require_contact(session, tenant_id, row.subject_id)
        job = JobRun(
            tenant_id=tenant_id,
            kind=f"privacy_{row.action}",
            resource_type="privacy_request",
            resource_id=row.id,
            initiator_type="member",
            initiator_id=member_id,
            expected_resource_version=row.version,
            status="pending",
            processed=0,
            succeeded=0,
            failed=0,
            attempt=0,
        )
        session.add(job)
        session.flush()
        if row.action == "export":
            session.add(
                ExportJob(
                    tenant_id=tenant_id,
                    id=str(uuid.uuid4()),
                    job_id=job.id,
                    dataset="privacy_contact",
                    requested_by=row.requested_by,
                    filters={
                        "subject_type": row.subject_type,
                        "subject_id": row.subject_id,
                    },
                    fields=["report"],
                    file_id=None,
                    expires_at=now() + _EXPORT_LIFETIME,
                )
            )
        row.decision = "approved"
        row.decided_by = member_id
        row.decided_at = now()
        row.job_id = job.id
        row.version += 1
        audit.record_tenant_audit(
            session,
            tenant_id=tenant_id,
            actor_id=member_id,
            action="privacy_request.approve",
            resource_type="privacy_request",
            resource_id=row.id,
            redacted_diff={
                "decision": "approved",
                "action": row.action,
                "job_id": job.id,
            },
        )
        session.commit()
        return _view(row), job_view(job)


def _export_artifact(
    session: Session,
    tenant_id: str,
    request_id: str,
    *,
    member_id: str,
    can_review: bool,
) -> tuple[PrivacyRequest, JobRun, ExportJob, FileRecord | None]:
    request = session.get(PrivacyRequest, (tenant_id, request_id))
    if request is None or (not can_review and request.requested_by != member_id):
        raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
    if request.action != "export":
        raise _conflict("该隐私请求不是导出请求")
    if request.job_id is None:
        raise _conflict("隐私导出尚未进入执行队列")
    job = session.get(JobRun, (tenant_id, request.job_id))
    export = session.execute(
        select(ExportJob).where(
            ExportJob.tenant_id == tenant_id,
            ExportJob.job_id == request.job_id,
            ExportJob.dataset == "privacy_contact",
        )
    ).scalar_one_or_none()
    if job is None or export is None:
        raise _conflict("隐私导出工件不可用")
    file_row = (
        session.get(FileRecord, (tenant_id, export.file_id))
        if export.file_id is not None
        else None
    )
    return request, job, export, file_row


def get_export_request(
    tenant_id: str,
    request_id: str,
    *,
    member_id: str,
    can_review: bool,
) -> dict[str, Any]:
    with db.session() as session:
        request, job, export, file_row = _export_artifact(
            session,
            tenant_id,
            request_id,
            member_id=member_id,
            can_review=can_review,
        )
        available = bool(
            job.status == "succeeded"
            and file_row is not None
            and file_row.status == "ready"
            and export.expires_at > now()
        )
        return {
            "request_id": request.id,
            "status": job.status,
            "file_id": export.file_id,
            "filename": file_row.filename if file_row is not None else None,
            "size_bytes": file_row.size_bytes if file_row is not None else None,
            "sha256": file_row.sha256 if file_row is not None else None,
            "expires_at": export.expires_at,
            "error_code": job.error_code,
            "download_available": available,
        }


def issue_export_request_download_ticket(
    tenant_id: str,
    request_id: str,
    *,
    member_id: str,
    auth_session_id: str,
) -> dict[str, str]:
    with db.session() as session:
        request, job, export, file_row = _export_artifact(
            session,
            tenant_id,
            request_id,
            member_id=member_id,
            can_review=True,
        )
        if member_id not in {request.requested_by, request.decided_by}:
            raise ServiceError(
                "FORBIDDEN",
                "只有原申请人与审批人可以下载隐私导出",
                status_code=403,
            )
        if (
            job.status != "succeeded"
            or export.file_id is None
            or file_row is None
            or file_row.status != "ready"
            or export.expires_at <= now()
        ):
            raise _conflict("隐私导出文件尚未就绪或已经过期")
        file_id = export.file_id
    return issue_private_file_download_ticket(
        tenant_id,
        member_id,
        auth_session_id,
        file_id,
    )


def get_erase_request(
    tenant_id: str,
    request_id: str,
) -> dict[str, Any]:
    with db.session() as session:
        request = session.get(PrivacyRequest, (tenant_id, request_id))
        if request is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        if request.action != "erase":
            raise _conflict("该隐私请求不是擦除请求")
        if request.job_id is None:
            raise _conflict("隐私擦除尚未进入执行队列")
        job = session.get(JobRun, (tenant_id, request.job_id))
        if job is None:
            raise _conflict("隐私擦除 Job 不可用")
        receipt = session.execute(
            select(PrivacyEraseReceipt).where(
                PrivacyEraseReceipt.tenant_id == tenant_id,
                PrivacyEraseReceipt.request_id == request.id,
                PrivacyEraseReceipt.job_id == job.id,
            )
        ).scalar_one_or_none()
        return {
            "request_id": request.id,
            "status": job.status,
            "counts": receipt.counts if receipt is not None else {},
            "files_deleted": (
                receipt.files_deleted if receipt is not None else 0
            ),
            "completed_at": (
                receipt.completed_at if receipt is not None else None
            ),
            "error_code": (
                receipt.error_code
                if receipt is not None and receipt.error_code is not None
                else job.error_code
            ),
            "remote_copy_notice": _REMOTE_COPY_NOTICE,
        }
