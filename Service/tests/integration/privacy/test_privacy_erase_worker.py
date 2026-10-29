"""F21.03-B2 independent privacy erase worker."""

import uuid

from sqlalchemy import select

from app import db
from app.core.config import Settings
from app.core.request_id import request_id_var, set_request_id
from app.modules.conversations.models import Contact
from app.modules.identity.models import AuditLog, JobRun, Membership
from app.modules.identity.services.common import ServiceError, now
from app.modules.privacy import erase_worker_service
from app.modules.privacy import service as privacy_service
from app.modules.privacy.erase_worker_service import (
    _claim_next_privacy_erase_job,
    process_privacy_erase_job,
)
from app.modules.privacy.models import PrivacyEraseReceipt
from app.modules.privacy.schemas import CreatePrivacyRequest
from app.workers.privacy_erase_worker import run_once


def _approved_erase(privacy_setup) -> dict:
    setup = privacy_setup
    token = set_request_id(str(uuid.uuid4()))
    try:
        request, _ = privacy_service.create_request(
            setup["tenant"]["id"],
            setup["requester"]["member_id"],
            CreatePrivacyRequest(
                subject_type="contact",
                subject_id=setup["contact_id"],
                action="erase",
                reason="synthetic erase worker",
            ),
            idempotency_key=f"erase-worker-{uuid.uuid4()}",
        )
        approved, job = privacy_service.approve_request(
            setup["tenant"]["id"],
            setup["approver"]["member_id"],
            request["id"],
            expected_version=request["version"],
        )
    finally:
        request_id_var.reset(token)
    return {**setup, "request": approved, "job": job}


def _job_and_receipt(
    tenant_id: str,
    job_id: str,
    request_id: str,
) -> tuple[JobRun, PrivacyEraseReceipt | None]:
    with db.session() as session:
        job = session.get(JobRun, (tenant_id, job_id))
        assert job is not None
        receipt = session.execute(
            select(PrivacyEraseReceipt).where(
                PrivacyEraseReceipt.tenant_id == tenant_id,
                PrivacyEraseReceipt.request_id == request_id,
                PrivacyEraseReceipt.job_id == job_id,
            )
        ).scalar_one_or_none()
        return job, receipt


def test_worker_completes_erase_receipt_job_and_audit(
    privacy_setup,
    tmp_path,
):
    approved = _approved_erase(privacy_setup)
    settings = Settings(
        app_env="test",
        files_private_dir=str(tmp_path / "private"),
    )
    assert run_once(settings=settings) is True
    assert run_once(settings=settings) is False

    job, receipt = _job_and_receipt(
        approved["tenant"]["id"],
        approved["job"]["id"],
        approved["request"]["id"],
    )
    assert job.status == "succeeded"
    assert job.result_resource_type == "privacy_request"
    assert job.result_resource_id == approved["request"]["id"]
    assert receipt is not None
    assert receipt.phase == "succeeded"
    assert receipt.completed_at is not None
    assert receipt.evidence_sha256 is not None
    assert len(receipt.evidence_sha256) == 64
    assert receipt.counts["files"] == 0

    with db.session() as session:
        contact = session.get(
            Contact,
            (approved["tenant"]["id"], approved["contact_id"]),
        )
        assert contact is not None
        assert contact.erased_at is not None
        assert contact.phone_e164 is None
        audit_actions = set(
            session.scalars(
                select(AuditLog.action).where(
                    AuditLog.tenant_id == approved["tenant"]["id"],
                    AuditLog.resource_id == approved["request"]["id"],
                )
            )
        )
    assert "privacy_erase.complete" in audit_actions


def test_worker_fails_when_approver_permission_is_revoked(
    privacy_setup,
    tmp_path,
):
    approved = _approved_erase(privacy_setup)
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
    job, receipt = _job_and_receipt(
        approved["tenant"]["id"],
        approved["job"]["id"],
        approved["request"]["id"],
    )
    assert job.status == "failed"
    assert job.error_code == "PRIVACY_ERASE_PERMISSION_REVOKED"
    assert receipt is not None
    assert receipt.phase == "failed"
    assert receipt.error_code == "PRIVACY_ERASE_PERMISSION_REVOKED"


def test_worker_rejects_stale_generation(
    privacy_setup,
    tmp_path,
):
    approved = _approved_erase(privacy_setup)
    claim = _claim_next_privacy_erase_job()
    assert claim is not None
    tenant_id, request_id, job_id, generation = claim
    assert (
        tenant_id,
        request_id,
        job_id,
    ) == (
        approved["tenant"]["id"],
        approved["request"]["id"],
        approved["job"]["id"],
    )
    assert process_privacy_erase_job(
        tenant_id,
        request_id,
        job_id,
        generation + 1,
        settings=Settings(
            app_env="test",
            files_private_dir=str(tmp_path / "private"),
        ),
    ) is False
    job, receipt = _job_and_receipt(tenant_id, job_id, request_id)
    assert job.status == "running"
    assert receipt is None


def test_worker_claim_finalizes_pending_cancel_request(
    privacy_setup,
    tmp_path,
):
    approved = _approved_erase(privacy_setup)
    with db.session() as session:
        job = session.get(
            JobRun,
            (approved["tenant"]["id"], approved["job"]["id"]),
        )
        assert job is not None
        job.cancel_requested_at = now()
        job.cancel_requested_by = approved["approver"]["member_id"]
        job.version += 1
        session.commit()

    assert run_once(
        settings=Settings(
            app_env="test",
            files_private_dir=str(tmp_path / "private"),
        )
    ) is False
    job, receipt = _job_and_receipt(
        approved["tenant"]["id"],
        approved["job"]["id"],
        approved["request"]["id"],
    )
    assert job.status == "cancelled"
    assert job.error_code == "JOB_CANCELLED"
    assert receipt is None


def test_worker_rolls_back_database_erase_when_audit_fails(
    privacy_setup,
    tmp_path,
    monkeypatch,
):
    approved = _approved_erase(privacy_setup)
    original_audit = erase_worker_service._audit
    calls = 0

    def fail_first_audit(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ServiceError(
                "PRIVACY_ERASE_AUDIT_FAILED",
                "synthetic audit failure",
                status_code=500,
            )
        return original_audit(*args, **kwargs)

    monkeypatch.setattr(erase_worker_service, "_audit", fail_first_audit)
    assert run_once(
        settings=Settings(
            app_env="test",
            files_private_dir=str(tmp_path / "private"),
        )
    ) is True

    job, receipt = _job_and_receipt(
        approved["tenant"]["id"],
        approved["job"]["id"],
        approved["request"]["id"],
    )
    assert job.status == "failed"
    assert job.error_code == "PRIVACY_ERASE_AUDIT_FAILED"
    assert receipt is not None
    assert receipt.phase == "failed"
    with db.session() as session:
        contact = session.get(
            Contact,
            (approved["tenant"]["id"], approved["contact_id"]),
        )
        assert contact is not None
        assert contact.erased_at is None
        assert contact.phone_e164 == "+8613800138000"
