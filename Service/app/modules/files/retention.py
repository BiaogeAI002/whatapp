"""F20.02-B1 bounded retention for expired tenant-private Export Files."""

from datetime import datetime

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app import db
from app.modules.contact_imports.models import ContactImport
from app.modules.exports.models import ExportJob
from app.modules.files.models import FileRecord
from app.modules.identity.models import JobRun
from app.modules.retention.core import utc_naive, utc_now_naive

_ACTIVE_DELETE_STATUSES = ("pending", "running", "retrying")


def retention_delete_error(
    session: Session,
    *,
    tenant_id: str,
    file_row: FileRecord,
    expected_version: int,
    current: datetime,
) -> str | None:
    if file_row.version != expected_version:
        return "VERSION_CONFLICT"
    if file_row.purpose != "export":
        return "RESOURCE_IN_USE"
    if file_row.status != "ready":
        return "FILE_STATE_CONFLICT"
    if file_row.expires_at is None or file_row.expires_at > current:
        return "FILE_STATE_CONFLICT"

    owners = session.execute(
        select(ExportJob)
        .join(
            JobRun,
            and_(
                JobRun.tenant_id == ExportJob.tenant_id,
                JobRun.id == ExportJob.job_id,
            ),
        )
        .where(
            ExportJob.tenant_id == tenant_id,
            ExportJob.file_id == file_row.id,
            JobRun.kind.in_(("export_generate", "privacy_export")),
            JobRun.status == "succeeded",
        )
    ).scalars().all()
    if len(owners) != 1 or owners[0].expires_at > current:
        return "RESOURCE_IN_USE"
    contact_reference = session.execute(
        select(ContactImport.id)
        .where(
            ContactImport.tenant_id == tenant_id,
            ContactImport.file_id == file_row.id,
        )
        .limit(1)
    ).first()
    if contact_reference is not None:
        return "RESOURCE_IN_USE"
    return None


def enqueue_expired_export_files(
    *,
    batch_size: int = 200,
    now: datetime | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    if not 1 <= batch_size <= 10_000:
        raise ValueError("batch_size must be 1..10000")
    current = utc_naive(now) if now is not None else utc_now_naive()
    result = {
        "candidates": 0,
        "enqueued": 0,
        "reused": 0,
        "skipped": 0,
    }

    with db.session() as session:
        owner_job = (
            select(1)
            .select_from(ExportJob)
            .join(
                JobRun,
                and_(
                    JobRun.tenant_id == ExportJob.tenant_id,
                    JobRun.id == ExportJob.job_id,
                ),
            )
            .where(
                ExportJob.tenant_id == FileRecord.tenant_id,
                ExportJob.file_id == FileRecord.id,
                ExportJob.expires_at <= current,
                JobRun.kind.in_(("export_generate", "privacy_export")),
                JobRun.status == "succeeded",
            )
            .exists()
        )
        active_delete = (
            select(1)
            .select_from(JobRun)
            .where(
                JobRun.tenant_id == FileRecord.tenant_id,
                JobRun.kind == "file_delete",
                JobRun.resource_type == "file",
                JobRun.resource_id == FileRecord.id,
                JobRun.status.in_(_ACTIVE_DELETE_STATUSES),
            )
            .exists()
        )
        candidates = session.execute(
            select(FileRecord.tenant_id, FileRecord.id)
            .where(
                FileRecord.purpose == "export",
                FileRecord.status == "ready",
                FileRecord.expires_at.is_not(None),
                FileRecord.expires_at <= current,
                owner_job,
                ~active_delete,
            )
            .order_by(FileRecord.expires_at, FileRecord.id)
            .limit(batch_size)
        ).all()
        result["candidates"] = len(candidates)

        for candidate in candidates:
            file_row = session.execute(
                select(FileRecord)
                .where(
                    FileRecord.tenant_id == candidate.tenant_id,
                    FileRecord.id == candidate.id,
                )
                .with_for_update()
            ).scalar_one_or_none()
            owners = session.execute(
                select(ExportJob)
                .join(
                    JobRun,
                    and_(
                        JobRun.tenant_id == ExportJob.tenant_id,
                        JobRun.id == ExportJob.job_id,
                    ),
                )
                .where(
                    ExportJob.tenant_id == candidate.tenant_id,
                    ExportJob.file_id == candidate.id,
                    ExportJob.expires_at <= current,
                    JobRun.kind.in_(("export_generate", "privacy_export")),
                    JobRun.status == "succeeded",
                )
                .with_for_update()
            ).scalars().all()
            contact_reference = session.execute(
                select(ContactImport.id)
                .where(
                    ContactImport.tenant_id == candidate.tenant_id,
                    ContactImport.file_id == candidate.id,
                )
                .limit(1)
            ).first()
            if (
                file_row is None
                or file_row.purpose != "export"
                or file_row.status != "ready"
                or file_row.expires_at is None
                or file_row.expires_at > current
                or len(owners) != 1
                or contact_reference is not None
            ):
                result["skipped"] += 1
                continue

            active_job = session.execute(
                select(JobRun)
                .where(
                    JobRun.tenant_id == candidate.tenant_id,
                    JobRun.kind == "file_delete",
                    JobRun.resource_type == "file",
                    JobRun.resource_id == candidate.id,
                    JobRun.status.in_(_ACTIVE_DELETE_STATUSES),
                )
                .order_by(JobRun.created_at.desc(), JobRun.id.desc())
                .with_for_update()
                .limit(1)
            ).scalar_one_or_none()
            if active_job is not None:
                result["reused"] += 1
                continue
            if dry_run:
                continue

            session.add(
                JobRun(
                    tenant_id=candidate.tenant_id,
                    kind="file_delete",
                    resource_type="file",
                    resource_id=candidate.id,
                    initiator_type="system",
                    initiator_id=owners[0].requested_by,
                    expected_resource_version=file_row.version,
                    status="pending",
                    processed=0,
                    succeeded=0,
                    failed=0,
                    attempt=0,
                    created_at=current,
                    updated_at=current,
                    version=1,
                )
            )
            result["enqueued"] += 1

        if not dry_run and result["enqueued"]:
            session.commit()
        return result
