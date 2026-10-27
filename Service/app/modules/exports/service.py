"""F10.01-C export creation, bounded CSV generation and claim handling."""

import csv
import hashlib
import io
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.core.errors import RESOURCE_NOT_FOUND, STATE_CONFLICT
from app.modules.contact_imports.models import ContactImport, ContactImportRow
from app.modules.contact_imports.service import list_import_error_export_rows
from app.modules.developer.models import IdempotencyRecord
from app.modules.exports import schemas as sch
from app.modules.exports.models import DownloadTicket, ExportJob
from app.modules.files.models import FileRecord
from app.modules.files.service import (
    delete_generated_export_file,
    stage_generated_export_file,
)
from app.modules.identity import security as sec
from app.modules.identity.models import JobRun, Membership
from app.modules.identity.repository import permissions
from app.modules.identity.services import jobs as job_svc
from app.modules.identity.services.common import ServiceError, iso, now

_EXPORT_NOT_FOUND = "导出任务不存在"
_EXPORT_OPERATION = "export.create.import_errors"
_EXPORT_LIFETIME = timedelta(hours=24)
_MAX_EXPORT_BYTES = 10 * 1024 * 1024
_MAX_EXPORT_ROWS = 1_000
_DOWNLOAD_TICKET_TTL = timedelta(seconds=60)


@dataclass(frozen=True)
class ExportImportErrorRow:
    row_number: int
    disposition: str
    error_codes: list[str]
    phone_masked: str | None
    display_name: str | None
    variables: dict[str, str]


def _canonical_fields(fields: Sequence[str]) -> list[str]:
    selected = set(fields)
    return [
        field
        for field in sch.IMPORT_ERROR_FIELDS
        if field in selected
    ]


def _request_hash(body: sch.CreateExportRequest) -> str:
    payload = body.model_dump(mode="json")
    payload["fields"] = _canonical_fields(body.fields)
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


def _idempotency_record(
    session: Session,
    tenant_id: str,
    member_id: str,
    key: str,
    *,
    request_hash: str,
    current: bool = False,
) -> IdempotencyRecord | None:
    lookup = select(IdempotencyRecord).where(
        IdempotencyRecord.tenant_id == tenant_id,
        IdempotencyRecord.actor_type == "member",
        IdempotencyRecord.actor_id == member_id,
        IdempotencyRecord.operation == _EXPORT_OPERATION,
        IdempotencyRecord.key == key,
    )
    row = (
        session.execute(lookup.with_for_update()).scalar_one_or_none()
        if current
        else session.execute(lookup).scalar_one_or_none()
    )
    if row is not None and not current:
        row = session.execute(lookup.with_for_update()).scalar_one_or_none()
    if row is None:
        return None
    if row.expires_at <= now():
        session.delete(row)
        session.flush()
        return None
    if row.request_hash != request_hash:
        raise ServiceError(
            STATE_CONFLICT,
            "Idempotency-Key 已用于不同导出请求",
            status_code=409,
        )
    return row


def _existing_result(
    session: Session,
    tenant_id: str,
    record: IdempotencyRecord,
) -> dict[str, Any]:
    row = session.get(ExportJob, (tenant_id, record.resource_id))
    if row is None:
        raise ServiceError(STATE_CONFLICT, "导出幂等结果已失效", status_code=409)
    return job_svc.get_job(tenant_id, row.job_id)


def _error_row_count(session: Session, tenant_id: str, import_id: str) -> int:
    return int(
        session.execute(
            select(func.count(ContactImportRow.id)).where(
                ContactImportRow.tenant_id == tenant_id,
                ContactImportRow.import_id == import_id,
                ContactImportRow.disposition.in_(
                    ("error", "duplicate", "conflict")
                ),
            )
        ).scalar_one()
    )


def create_import_error_export(
    tenant_id: str,
    member_id: str,
    body: sch.ImportErrorsExportRequest,
    *,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    request_hash = _request_hash(body)
    with db.session() as session:
        existing = _idempotency_record(
            session,
            tenant_id,
            member_id,
            idempotency_key,
            request_hash=request_hash,
        )
        if existing is not None:
            return _existing_result(session, tenant_id, existing), False

        import_row = session.execute(
            select(ContactImport).where(
                ContactImport.tenant_id == tenant_id,
                ContactImport.id == str(body.filters.import_id),
            )
        ).scalar_one_or_none()
        if import_row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "联系人导入不存在", status_code=404)
        if import_row.status not in {"ready", "processing", "completed"}:
            raise ServiceError(
                STATE_CONFLICT,
                "联系人导入尚未完成校验",
                status_code=409,
            )
        if _error_row_count(session, tenant_id, import_row.id) == 0:
            raise ServiceError(
                STATE_CONFLICT,
                "联系人导入没有可导出的错误行",
                status_code=409,
            )

        timestamp = now()
        export_id = str(uuid.uuid4())
        expires_at = timestamp + _EXPORT_LIFETIME
        job = JobRun(
            tenant_id=tenant_id,
            kind="export_generate",
            resource_type="export",
            resource_id=export_id,
            initiator_type="member",
            initiator_id=member_id,
            expected_resource_version=1,
            status="pending",
            processed=0,
            succeeded=0,
            failed=0,
            attempt=0,
            created_at=timestamp,
            updated_at=timestamp,
            version=1,
        )
        session.add(job)
        session.flush()
        export_row = ExportJob(
            tenant_id=tenant_id,
            id=export_id,
            job_id=job.id,
            dataset=body.dataset,
            requested_by=member_id,
            filters={"import_id": str(body.filters.import_id)},
            fields=_canonical_fields(body.fields),
            file_id=None,
            expires_at=expires_at,
            created_at=timestamp,
            updated_at=timestamp,
            version=1,
        )
        session.add(export_row)
        session.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                actor_type="member",
                actor_id=member_id,
                operation=_EXPORT_OPERATION,
                key=idempotency_key,
                request_hash=request_hash,
                resource_id=export_id,
                http_status=202,
                expires_at=timestamp + timedelta(hours=24),
                created_at=timestamp,
                updated_at=timestamp,
                version=1,
            )
        )
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            existing = _idempotency_record(
                session,
                tenant_id,
                member_id,
                idempotency_key,
                request_hash=request_hash,
                current=True,
            )
            if existing is not None:
                return _existing_result(session, tenant_id, existing), False
            raise ServiceError(
                STATE_CONFLICT,
                "导出创建冲突",
                status_code=409,
            ) from exc
        return job_svc.get_job(tenant_id, job.id), True


def _export_view(row: ExportJob, job: JobRun) -> dict[str, Any]:
    return {
        "id": row.id,
        "dataset": row.dataset,
        "status": job.status,
        "file_id": row.file_id,
        "expires_at": iso(row.expires_at),
        "created_at": iso(row.created_at),
        "version": row.version,
    }


def get_export(tenant_id: str, export_id: str) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(ExportJob).where(
                ExportJob.tenant_id == tenant_id,
                ExportJob.id == export_id,
            )
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _EXPORT_NOT_FOUND, status_code=404)
        job = session.get(JobRun, (tenant_id, row.job_id))
        if job is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _EXPORT_NOT_FOUND, status_code=404)
        return _export_view(row, job)


def issue_export_download_ticket(
    tenant_id: str,
    member_id: str,
    auth_session_id: str,
    export_id: str,
) -> dict[str, str]:
    current = now()
    with db.session() as session:
        row = session.execute(
            select(ExportJob).where(
                ExportJob.tenant_id == tenant_id,
                ExportJob.id == export_id,
            )
        ).scalar_one_or_none()
        if row is None or row.file_id is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _EXPORT_NOT_FOUND, status_code=404)
        job = session.get(JobRun, (tenant_id, row.job_id))
        file_row = session.get(FileRecord, (tenant_id, row.file_id))
        member = session.get(Membership, (tenant_id, member_id))
        current_permissions = permissions(session, tenant_id, member_id)
        if (
            job is None
            or job.status != "succeeded"
            or file_row is None
            or file_row.purpose != "export"
            or file_row.status != "ready"
        ):
            raise ServiceError(
                STATE_CONFLICT,
                "导出文件尚未就绪",
                status_code=409,
            )
        if (
            member is None
            or member.status != "active"
            or "contacts.import" not in current_permissions
        ):
            raise ServiceError(
                "DOWNLOAD_SUBJECT_MISMATCH",
                "下载权限已失效",
                status_code=403,
            )
        if row.expires_at <= current or (
            file_row.expires_at is not None and file_row.expires_at <= current
        ):
            raise ServiceError(
                "DOWNLOAD_EXPORT_EXPIRED",
                "导出文件已过期",
                status_code=410,
            )
        token = sec.new_session_token()
        expires_at = current + _DOWNLOAD_TICKET_TTL
        session.add(
            DownloadTicket(
                tenant_id=tenant_id,
                file_id=file_row.id,
                ticket_hash=sec.token_hash(token),
                subject_type="member",
                subject_id=member_id,
                auth_session_id=auth_session_id,
                expires_at=expires_at,
                revoked_at=None,
                created_at=current,
                updated_at=current,
                version=1,
            )
        )
        session.commit()
        return {
            "ticket_url": f"/api/v1/file-downloads/{token}",
            "expires_at": iso(expires_at),
        }


def _sanitize_csv_value(value: object | None) -> str:
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{text}"
    return text


def _row_values(row: ExportImportErrorRow) -> dict[str, str | int]:
    return {
        "row_number": row.row_number,
        "disposition": _sanitize_csv_value(row.disposition),
        "error_codes": _sanitize_csv_value("|".join(row.error_codes)),
        "phone_masked": _sanitize_csv_value(row.phone_masked),
        "display_name": _sanitize_csv_value(row.display_name),
        "variables": json.dumps(
            row.variables,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ),
    }


def export_import_error_csv(
    rows: Sequence[ExportImportErrorRow],
    *,
    fields: Sequence[str],
) -> bytes:
    if len(rows) > _MAX_EXPORT_ROWS:
        raise ServiceError(
            "EXPORT_ROW_LIMIT",
            "错误清单超过 1000 行",
            status_code=422,
        )
    canonical_fields = _canonical_fields(fields)
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(canonical_fields)
    for row in rows:
        values = _row_values(row)
        writer.writerow([values[field] for field in canonical_fields])
    content = ("\ufeff" + output.getvalue()).encode("utf-8")
    if len(content) > _MAX_EXPORT_BYTES:
        raise ServiceError(
            "EXPORT_FILE_TOO_LARGE",
            "错误清单超过 10 MiB",
            status_code=422,
        )
    return content


def _claim_next_export_job() -> tuple[str, str, str, int] | None:
    current = now()
    with db.session() as session:
        job = session.execute(
            select(JobRun)
            .where(
                JobRun.kind == "export_generate",
                or_(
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
                ),
            )
            .order_by(JobRun.created_at, JobRun.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        ).scalar_one_or_none()
        if job is None:
            return None
        job.status = "running"
        job.attempt += 1
        job.lease_generation += 1
        job.lease_until = current + timedelta(seconds=60)
        job.updated_at = current
        job.version += 1
        session.commit()
        return (
            str(job.tenant_id),
            str(job.resource_id),
            str(job.id),
            job.lease_generation,
        )


def _fail_export_job(
    session: Session,
    tenant_id: str,
    export_id: str,
    job_id: str,
    generation: int,
    code: str,
) -> bool:
    job = session.execute(
        select(JobRun)
        .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
        .with_for_update()
    ).scalar_one_or_none()
    row = session.execute(
        select(ExportJob)
        .where(ExportJob.tenant_id == tenant_id, ExportJob.id == export_id)
        .with_for_update()
    ).scalar_one_or_none()
    if (
        job is None
        or row is None
        or job.status != "running"
        or job.lease_generation != generation
    ):
        return False
    job.status = "failed"
    job.error_code = code
    job.lease_until = None
    job.updated_at = now()
    job.version += 1
    session.commit()
    return True


def process_export_job(
    tenant_id: str,
    export_id: str,
    job_id: str,
    generation: int,
    *,
    settings: Settings,
) -> bool:
    current = now()
    with db.session() as session:
        job = session.execute(
            select(JobRun)
            .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            .with_for_update()
        ).scalar_one_or_none()
        row = session.execute(
            select(ExportJob)
            .where(ExportJob.tenant_id == tenant_id, ExportJob.id == export_id)
            .with_for_update()
        ).scalar_one_or_none()
        if (
            job is None
            or row is None
            or job.status != "running"
            or job.lease_generation != generation
            or job.lease_until is None
            or job.lease_until <= current
        ):
            return False

        member = session.get(Membership, (tenant_id, row.requested_by))
        current_permissions = permissions(session, tenant_id, row.requested_by)
        if (
            member is None
            or member.status != "active"
            or "contacts.import" not in current_permissions
        ):
            return _fail_export_job(
                session,
                tenant_id,
                export_id,
                job_id,
                generation,
                "EXPORT_PERMISSION_REVOKED",
            )

        import_id = str(row.filters["import_id"])
        import_row = session.get(ContactImport, (tenant_id, import_id))
        if import_row is None or import_row.status not in {
            "ready",
            "processing",
            "completed",
        }:
            return _fail_export_job(
                session,
                tenant_id,
                export_id,
                job_id,
                generation,
                "EXPORT_IMPORT_UNAVAILABLE",
            )
        fields = list(row.fields)
        expires_at = row.expires_at

    raw_rows = list_import_error_export_rows(
        tenant_id,
        import_id,
        settings=settings,
    )
    export_rows = [
        ExportImportErrorRow(
            row_number=item["row_number"],
            disposition=item["disposition"],
            error_codes=item["error_codes"],
            phone_masked=item["phone_masked"],
            display_name=item["display_name"],
            variables=item["variables"],
        )
        for item in raw_rows
    ]

    generated: FileRecord | None = None
    generated_storage_key: str | None = None
    try:
        content = export_import_error_csv(export_rows, fields=fields)
        with db.session() as session:
            job = session.execute(
                select(JobRun)
                .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
                .with_for_update()
            ).scalar_one()
            row = session.execute(
                select(ExportJob)
                .where(ExportJob.tenant_id == tenant_id, ExportJob.id == export_id)
                .with_for_update()
            ).scalar_one()
            if (
                job.status != "running"
                or job.lease_generation != generation
                or job.lease_until is None
                or job.lease_until <= now()
            ):
                return False
            generated = stage_generated_export_file(
                session,
                tenant_id,
                row.requested_by,
                filename=f"contact-import-errors-{export_id[:8]}.csv",
                content=content,
                expires_at=expires_at,
                settings=settings,
            )
            generated_storage_key = generated.storage_key
            row.file_id = generated.id
            row.version += 1
            row.updated_at = now()
            job.status = "succeeded"
            job.processed = len(export_rows)
            job.succeeded = len(export_rows)
            job.failed = 0
            job.result_resource_type = "export"
            job.result_resource_id = export_id
            job.lease_until = None
            job.updated_at = now()
            job.version += 1
            session.commit()
        return True
    except Exception:
        if generated_storage_key is not None:
            delete_generated_export_file(generated_storage_key, settings)
        with db.session() as session:
            return _fail_export_job(
                session,
                tenant_id,
                export_id,
                job_id,
                generation,
                "EXPORT_GENERATION_FAILED",
            )
