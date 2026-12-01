"""F10.01-C export creation, bounded CSV generation and claim handling."""

import hashlib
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
from app.modules.campaigns.models import Campaign
from app.modules.contact_imports.models import ContactImport, ContactImportRow
from app.modules.contact_imports.service import list_import_error_export_rows
from app.modules.developer.idempotency import find_idempotency_record
from app.modules.developer.models import IdempotencyRecord
from app.modules.exports import schemas as sch
from app.modules.exports.campaign_report_export import (
    MAX_CAMPAIGN_REPORT_ROWS,
    count_campaign_report_rows,
    export_campaign_report_csv,
    list_campaign_report_rows,
)
from app.modules.exports.contact_export import (
    export_contact_csv,
    list_contact_export_rows,
)
from app.modules.exports.csv_export import encode_csv
from app.modules.exports.models import ExportJob
from app.modules.exports.policy import (
    export_operation,
    required_export_permissions,
)
from app.modules.files.downloads import issue_private_file_download_ticket
from app.modules.files.models import FileRecord
from app.modules.files.service import (
    delete_generated_export_file,
    stage_generated_export_file,
)
from app.modules.identity.models import JobRun, Membership, Tenant
from app.modules.identity.repository import permissions
from app.modules.identity.services import job_cancel as job_cancel_svc
from app.modules.identity.services import jobs as job_svc
from app.modules.identity.services.common import ServiceError, iso, now

_EXPORT_NOT_FOUND = "导出任务不存在"
_EXPORT_LIFETIME = timedelta(hours=24)
_MAX_EXPORT_BYTES = 10 * 1024 * 1024
_MAX_EXPORT_ROWS = 1_000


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


def _canonical_contact_fields(fields: Sequence[str]) -> list[str]:
    selected = set(fields)
    return [
        field
        for field in sch.CONTACT_EXPORT_FIELDS
        if field in selected
    ]


def _canonical_campaign_fields(fields: Sequence[str]) -> list[str]:
    selected = set(fields)
    return [
        field
        for field in sch.CAMPAIGN_REPORT_FIELDS
        if field in selected
    ]


def _request_hash(body: sch.CreateExportRequest) -> str:
    payload = body.model_dump(mode="json")
    if isinstance(body, sch.ImportErrorsExportRequest):
        payload["fields"] = _canonical_fields(body.fields)
    elif isinstance(body, sch.ContactsExportRequest):
        payload["fields"] = _canonical_contact_fields(body.fields)
    else:
        payload["fields"] = _canonical_campaign_fields(body.fields)
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


def _require_permissions(
    current_permissions: set[str],
    *,
    dataset: str,
    include_full_phone: bool,
    code: str = "FORBIDDEN",
    status_code: int = 403,
) -> None:
    required = required_export_permissions(dataset, include_full_phone)
    if not set(required).issubset(current_permissions):
        raise ServiceError(
            code,
            "导出权限不足或已失效",
            status_code=status_code,
        )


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
    operation = export_operation(body.dataset)
    with db.session() as session:
        _require_permissions(
            permissions(session, tenant_id, member_id),
            dataset=body.dataset,
            include_full_phone=False,
        )
        existing = find_idempotency_record(
            session,
            tenant_id=tenant_id,
            member_id=member_id,
            operation=operation,
            key=idempotency_key,
            request_hash=request_hash,
            conflict_message="Idempotency-Key 已用于不同导出请求",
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
                operation=operation,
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
            existing = find_idempotency_record(
                session,
                tenant_id=tenant_id,
                member_id=member_id,
                operation=operation,
                key=idempotency_key,
                request_hash=request_hash,
                conflict_message="Idempotency-Key 已用于不同导出请求",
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


def create_contact_export(
    tenant_id: str,
    member_id: str,
    body: sch.ContactsExportRequest,
    *,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    request_hash = _request_hash(body)
    operation = export_operation(body.dataset)
    with db.session() as session:
        _require_permissions(
            permissions(session, tenant_id, member_id),
            dataset=body.dataset,
            include_full_phone=body.include_full_phone,
        )
        existing = find_idempotency_record(
            session,
            tenant_id=tenant_id,
            member_id=member_id,
            operation=operation,
            key=idempotency_key,
            request_hash=request_hash,
            conflict_message="Idempotency-Key 已用于不同导出请求",
        )
        if existing is not None:
            return _existing_result(session, tenant_id, existing), False

        timestamp = now()
        export_id = str(uuid.uuid4())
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
        session.add(
            ExportJob(
                tenant_id=tenant_id,
                id=export_id,
                job_id=job.id,
                dataset=body.dataset,
                requested_by=member_id,
                filters={
                    "tag": body.filters.tag,
                    "source": body.filters.source,
                    "suppressed": body.filters.suppressed,
                    "include_full_phone": body.include_full_phone,
                },
                fields=_canonical_contact_fields(body.fields),
                file_id=None,
                expires_at=timestamp + _EXPORT_LIFETIME,
                created_at=timestamp,
                updated_at=timestamp,
                version=1,
            )
        )
        session.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                actor_type="member",
                actor_id=member_id,
                operation=operation,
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
            existing = find_idempotency_record(
                session,
                tenant_id=tenant_id,
                member_id=member_id,
                operation=operation,
                key=idempotency_key,
                request_hash=request_hash,
                conflict_message="Idempotency-Key 已用于不同导出请求",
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


def create_export(
    tenant_id: str,
    member_id: str,
    body: sch.CreateExportRequest,
    *,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    if isinstance(body, sch.ImportErrorsExportRequest):
        return create_import_error_export(
            tenant_id,
            member_id,
            body,
            idempotency_key=idempotency_key,
        )
    if isinstance(body, sch.ContactsExportRequest):
        return create_contact_export(
            tenant_id,
            member_id,
            body,
            idempotency_key=idempotency_key,
        )
    return create_campaign_report_export(
        tenant_id,
        member_id,
        body,
        idempotency_key=idempotency_key,
    )


def create_campaign_report_export(
    tenant_id: str,
    member_id: str,
    body: sch.CampaignReportExportRequest,
    *,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    """活动报告导出：先按当前派生行数预检，超限不建 Job。"""

    request_hash = _request_hash(body)
    operation = export_operation(body.dataset)
    campaign_id = str(body.filters.campaign_id)
    with db.session() as session:
        _require_permissions(
            permissions(session, tenant_id, member_id),
            dataset=body.dataset,
            include_full_phone=False,
        )
        existing = find_idempotency_record(
            session,
            tenant_id=tenant_id,
            member_id=member_id,
            operation=operation,
            key=idempotency_key,
            request_hash=request_hash,
            conflict_message="Idempotency-Key 已用于不同导出请求",
        )
        if existing is not None:
            return _existing_result(session, tenant_id, existing), False
        if session.get(Campaign, (tenant_id, campaign_id)) is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "活动不存在", status_code=404)
        if (
            count_campaign_report_rows(
                tenant_id,
                body.filters,
                session=session,
            )
            > MAX_CAMPAIGN_REPORT_ROWS
        ):
            raise ServiceError(
                "EXPORT_ROW_LIMIT",
                "活动报告超过 10000 行，请缩窄状态或活动范围",
                status_code=422,
            )

        timestamp = now()
        export_id = str(uuid.uuid4())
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
        session.add(
            ExportJob(
                tenant_id=tenant_id,
                id=export_id,
                job_id=job.id,
                dataset=body.dataset,
                requested_by=member_id,
                filters={
                    "campaign_id": campaign_id,
                    "status": body.filters.status,
                },
                fields=_canonical_campaign_fields(body.fields),
                file_id=None,
                expires_at=timestamp + _EXPORT_LIFETIME,
                created_at=timestamp,
                updated_at=timestamp,
                version=1,
            )
        )
        session.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                actor_type="member",
                actor_id=member_id,
                operation=operation,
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
            existing = find_idempotency_record(
                session,
                tenant_id=tenant_id,
                member_id=member_id,
                operation=operation,
                key=idempotency_key,
                request_hash=request_hash,
                conflict_message="Idempotency-Key 已用于不同导出请求",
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


def get_export(
    tenant_id: str,
    member_id: str,
    export_id: str,
) -> dict[str, Any]:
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
        _require_permissions(
            permissions(session, tenant_id, member_id),
            dataset=row.dataset,
            include_full_phone=bool(row.filters.get("include_full_phone", False)),
        )
        return _export_view(row, job)


def issue_export_download_ticket(
    tenant_id: str,
    member_id: str,
    auth_session_id: str,
    export_id: str,
) -> dict[str, str]:
    with db.session() as session:
        row = session.execute(
            select(ExportJob).where(
                ExportJob.tenant_id == tenant_id,
                ExportJob.id == export_id,
            )
        ).scalar_one_or_none()
        if row is None or row.file_id is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _EXPORT_NOT_FOUND, status_code=404)
        file_id = row.file_id
    try:
        return issue_private_file_download_ticket(
            tenant_id,
            member_id,
            auth_session_id,
            file_id,
        )
    except ServiceError as exc:
        if exc.code == "DOWNLOAD_FILE_NOT_READY":
            raise ServiceError(
                STATE_CONFLICT,
                "导出文件尚未就绪",
                status_code=409,
            ) from exc
        raise


def _row_values(row: ExportImportErrorRow) -> dict[str, str | int | None]:
    return {
        "row_number": row.row_number,
        "disposition": row.disposition,
        "error_codes": "|".join(row.error_codes),
        "phone_masked": row.phone_masked,
        "display_name": row.display_name,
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
    canonical_fields = _canonical_fields(fields)
    return encode_csv(
        canonical_fields,
        (_row_values(row) for row in rows),
        max_rows=_MAX_EXPORT_ROWS,
        max_bytes=_MAX_EXPORT_BYTES,
        row_error="错误清单超过 1000 行",
        size_error="错误清单超过 10 MiB",
    )


def _claim_next_export_job() -> tuple[str, str, str, int] | None:
    while True:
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
            export_row = session.execute(
                select(ExportJob)
                .where(
                    ExportJob.tenant_id == job.tenant_id,
                    ExportJob.id == job.resource_id,
                )
                .with_for_update()
            ).scalar_one_or_none()
            if job.cancel_requested_at is not None:
                job_cancel_svc.finalize_cancelled_job(
                    session,
                    job,
                    export_row,
                    reason_code="EXPORT_CANCELLED",
                )
                session.commit()
                continue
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
    job.processed = 1
    job.succeeded = 0
    job.failed = 1
    job.error_code = code
    job.lease_until = None
    job.next_retry_at = None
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
        if job.cancel_requested_at is not None:
            job_cancel_svc.finalize_cancelled_job(
                session,
                job,
                row,
                reason_code="EXPORT_CANCELLED",
            )
            session.commit()
            return True

        tenant = session.get(Tenant, tenant_id)
        member = session.get(Membership, (tenant_id, row.requested_by))
        current_permissions = permissions(session, tenant_id, row.requested_by)
        dataset = row.dataset
        include_full_phone = bool(
            row.filters.get("include_full_phone", False)
        )
        # 排队后权限可能被撤回；worker 在读取业务数据前按 dataset 重新授权。
        required_permissions = set(
            required_export_permissions(dataset, include_full_phone)
        )
        if (
            tenant is None
            or tenant.status != "active"
            or member is None
            or member.status != "active"
            or not required_permissions.issubset(current_permissions)
        ):
            return _fail_export_job(
                session,
                tenant_id,
                export_id,
                job_id,
                generation,
                "EXPORT_PERMISSION_REVOKED",
            )

        if dataset == "import_errors":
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
        else:
            import_id = None
        filters = dict(row.filters)
        fields = list(row.fields)
        expires_at = row.expires_at
        requested_by = row.requested_by

    generated: FileRecord | None = None
    generated_storage_key: str | None = None
    try:
        if dataset == "import_errors":
            assert import_id is not None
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
            content = export_import_error_csv(export_rows, fields=fields)
            filename = f"contact-import-errors-{export_id[:8]}.csv"
            row_count = len(export_rows)
        elif dataset == "contacts":
            contact_filters = sch.ContactsExportFilters(
                tag=filters.get("tag"),
                source=filters.get("source"),
                suppressed=filters.get("suppressed"),
            )
            contact_rows = list_contact_export_rows(
                tenant_id,
                contact_filters,
                include_full_phone=include_full_phone,
            )
            content = export_contact_csv(contact_rows, fields)
            filename = f"contacts-{export_id[:8]}.csv"
            row_count = len(contact_rows)
        elif dataset == "campaign_report":
            campaign_filters = sch.CampaignReportFilters(
                campaign_id=filters["campaign_id"],
                status=filters.get("status"),
            )
            campaign_rows = list_campaign_report_rows(tenant_id, campaign_filters)
            content = export_campaign_report_csv(campaign_rows, fields)
            filename = f"campaign-report-{export_id[:8]}.csv"
            row_count = len(campaign_rows)
        else:
            raise ServiceError(
                "EXPORT_DATASET_UNSUPPORTED",
                "导出数据集不受支持",
                status_code=422,
            )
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
            if job.cancel_requested_at is not None:
                job_cancel_svc.finalize_cancelled_job(
                    session,
                    job,
                    row,
                    reason_code="EXPORT_CANCELLED",
                )
                session.commit()
                return True
            generated = stage_generated_export_file(
                session,
                tenant_id,
                requested_by,
                filename=filename,
                content=content,
                expires_at=expires_at,
                settings=settings,
            )
            generated_storage_key = generated.storage_key
            row.file_id = generated.id
            row.version += 1
            row.updated_at = now()
            job.status = "succeeded"
            job.processed = row_count
            job.succeeded = row_count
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
