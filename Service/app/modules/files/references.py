"""Whitelisted reverse references that protect tenant-private Files."""

from collections.abc import Sequence

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.modules.contact_imports.models import ContactImport
from app.modules.exports.models import ExportJob
from app.modules.identity.models import JobRun


def list_file_references(
    session: Session,
    tenant_id: str,
    file_id: str,
) -> list[dict[str, str]]:
    return file_reference_map(
        session,
        tenant_id,
        [file_id],
    ).get(file_id, [])


def file_reference_map(
    session: Session,
    tenant_id: str,
    file_ids: Sequence[str],
) -> dict[str, list[dict[str, str]]]:
    if not file_ids:
        return {}
    result: dict[str, list[dict[str, str]]] = {
        file_id: [] for file_id in file_ids
    }
    imports = session.execute(
        select(ContactImport.id, ContactImport.file_id, ContactImport.status)
        .where(
            ContactImport.tenant_id == tenant_id,
            ContactImport.file_id.in_(file_ids),
        )
        .order_by(ContactImport.id)
    ).all()
    for reference_id, file_id, status in imports:
        result.setdefault(file_id, []).append(
            {
                "type": "contact_import",
                "id": reference_id,
                "status": status,
            }
        )

    exports = session.execute(
        select(ExportJob.id, ExportJob.file_id, JobRun.status)
        .join(
            JobRun,
            and_(
                JobRun.tenant_id == ExportJob.tenant_id,
                JobRun.id == ExportJob.job_id,
            ),
        )
        .where(
            ExportJob.tenant_id == tenant_id,
            ExportJob.file_id.in_(file_ids),
        )
        .order_by(ExportJob.id)
    ).all()
    for reference_id, file_id, status in exports:
        result.setdefault(file_id, []).append(
            {
                "type": "export",
                "id": reference_id,
                "status": status,
            }
        )
    for references in result.values():
        references.sort(key=lambda item: (item["type"], item["id"]))
    return result
