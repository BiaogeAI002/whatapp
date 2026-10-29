"""F21.03-B1 independent privacy export worker."""

import json
import uuid
from pathlib import Path

from sqlalchemy import select

from app import db
from app.core.config import Settings
from app.core.request_id import request_id_var, set_request_id
from app.modules.conversations.models import Contact
from app.modules.exports.models import ExportJob
from app.modules.files.models import FileRecord
from app.modules.identity.models import AuditLog, JobRun, Membership
from app.modules.privacy import service as privacy_service
from app.modules.privacy.schemas import CreatePrivacyRequest
from app.modules.privacy.worker_service import (
    _claim_next_privacy_export_job,
    process_privacy_export_job,
)
from app.workers.privacy_worker import run_once


def _approved_export(privacy_setup, *, key: str | None = None) -> dict:
    setup = privacy_setup
    token = set_request_id(str(uuid.uuid4()))
    try:
        request, _ = privacy_service.create_request(
            setup["tenant"]["id"],
            setup["requester"]["member_id"],
            CreatePrivacyRequest(
                subject_type="contact",
                subject_id=setup["contact_id"],
                action="export",
                reason="synthetic privacy export worker",
            ),
            idempotency_key=key or f"privacy-worker-{uuid.uuid4()}",
        )
        approved, job = privacy_service.approve_request(
            setup["tenant"]["id"],
            setup["approver"]["member_id"],
            request["id"],
            expected_version=request["version"],
        )
    finally:
        request_id_var.reset(token)
    with db.session() as session:
        export = session.execute(
            select(ExportJob).where(
                ExportJob.tenant_id == setup["tenant"]["id"],
                ExportJob.job_id == job["id"],
            )
        ).scalar_one()
    return {
        **setup,
        "request": approved,
        "job_id": job["id"],
        "export_id": export.id,
    }


def _state(tenant_id: str, job_id: str) -> tuple[JobRun, ExportJob, list[FileRecord]]:
    with db.session() as session:
        job = session.get(JobRun, (tenant_id, job_id))
        assert job is not None
        export = session.execute(
            select(ExportJob).where(
                ExportJob.tenant_id == tenant_id,
                ExportJob.job_id == job_id,
            )
        ).scalar_one()
        files = list(
            session.scalars(
                select(FileRecord).where(
                    FileRecord.tenant_id == tenant_id,
                    FileRecord.id == export.file_id,
                )
            )
        )
        return job, export, files


def test_worker_generates_one_private_json_file_and_audit(
    privacy_setup,
    tmp_path,
):
    approved = _approved_export(privacy_setup)
    settings = Settings(app_env="test", files_private_dir=str(tmp_path / "private"))

    assert run_once(settings=settings) is True
    assert run_once(settings=settings) is False

    job, export, files = _state(approved["tenant"]["id"], approved["job_id"])
    assert job.status == "succeeded"
    assert job.processed == job.succeeded
    assert job.failed == 0
    assert job.result_resource_type == "file"
    assert job.result_resource_id is not None
    assert export.file_id == job.result_resource_id
    assert len(files) == 1
    file_row = files[0]
    assert file_row.purpose == "export"
    assert file_row.status == "ready"
    assert file_row.declared_mime == "application/json; charset=utf-8"
    assert file_row.detected_mime == "application/json"
    path = Path(settings.files_private_dir) / file_row.storage_key
    report = json.loads(path.read_bytes())
    assert report["schema_version"] == "contact-privacy-export-v1"
    assert report["subject"]["id"] == approved["contact_id"]

    with db.session() as session:
        audit_actions = set(
            session.scalars(
                select(AuditLog.action).where(
                    AuditLog.tenant_id == approved["tenant"]["id"],
                    AuditLog.resource_id == approved["request"]["id"],
                )
            )
        )
    assert "privacy_export.complete" in audit_actions


def test_worker_fails_when_subject_is_erased(privacy_setup, tmp_path):
    approved = _approved_export(privacy_setup)
    with db.session() as session:
        contact = session.get(Contact, (approved["tenant"]["id"], approved["contact_id"]))
        assert contact is not None
        contact.erased_at = contact.updated_at
        session.commit()

    assert run_once(
        settings=Settings(
            app_env="test",
            files_private_dir=str(tmp_path / "private"),
        )
    ) is True
    job, export, files = _state(approved["tenant"]["id"], approved["job_id"])
    assert job.status == "failed"
    assert job.error_code == "PRIVACY_EXPORT_SUBJECT_UNAVAILABLE"
    assert export.file_id is None
    assert files == []


def test_worker_fails_when_approver_permission_is_revoked(
    privacy_setup,
    tmp_path,
):
    approved = _approved_export(privacy_setup)
    with db.session() as session:
        member = session.get(
            Membership,
            (approved["tenant"]["id"], approved["approver"]["member_id"]),
        )
        assert member is not None
        member.status = "disabled"
        session.commit()

    assert run_once(
        settings=Settings(
            app_env="test",
            files_private_dir=str(tmp_path / "private"),
        )
    ) is True
    job, export, files = _state(approved["tenant"]["id"], approved["job_id"])
    assert job.status == "failed"
    assert job.error_code == "PRIVACY_EXPORT_PERMISSION_REVOKED"
    assert export.file_id is None
    assert files == []


def test_worker_rejects_stale_generation(privacy_setup, tmp_path):
    approved = _approved_export(privacy_setup)
    claim = _claim_next_privacy_export_job()
    assert claim is not None
    tenant_id, request_id, job_id, generation = claim
    assert (
        tenant_id,
        request_id,
        job_id,
    ) == (
        approved["tenant"]["id"],
        approved["request"]["id"],
        approved["job_id"],
    )
    assert process_privacy_export_job(
        tenant_id,
        request_id,
        job_id,
        generation + 1,
        settings=Settings(
            app_env="test",
            files_private_dir=str(tmp_path / "private"),
        ),
    ) is False
    job, export, _ = _state(tenant_id, job_id)
    assert job.status == "running"
    assert export.file_id is None


def test_worker_records_storage_failure(privacy_setup, tmp_path):
    approved = _approved_export(privacy_setup)
    broken_root = tmp_path / "not-a-directory"
    broken_root.write_text("occupied", encoding="utf-8")

    assert run_once(
        settings=Settings(
            app_env="test",
            files_private_dir=str(broken_root),
        )
    ) is True
    job, export, files = _state(approved["tenant"]["id"], approved["job_id"])
    assert job.status == "failed"
    assert job.error_code == "PRIVACY_EXPORT_GENERATION_FAILED"
    assert export.file_id is None
    assert files == []
