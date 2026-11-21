"""F21.03-B2 private File lifecycle for Contact privacy erase."""

import uuid
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app import db
from app.core.config import Settings
from app.core.request_id import request_id_var, set_request_id
from app.modules.conversations.models import Message, MessageAttachment
from app.modules.exports.models import DownloadTicket
from app.modules.files.models import FileRecord
from app.modules.files.storage import LocalPrivateStorage
from app.modules.identity.models import AuthSession, JobRun, Membership, Tenant
from app.modules.identity.services.common import ServiceError, now
from app.modules.privacy import service as privacy_service
from app.modules.privacy.erase_data import (
    EraseFileCandidate,
    ErasePlan,
    _collect_erase_files,
)
from app.modules.privacy.erase_files import (
    ensure_erase_file_tasks,
    process_pending_erase_files,
)
from app.modules.privacy.erase_worker_service import (
    _claim_next_privacy_erase_job,
    process_privacy_erase_job,
)
from app.modules.privacy.models import PrivacyEraseFile, PrivacyEraseReceipt
from app.modules.privacy.schemas import CreatePrivacyRequest
from tests.integration.privacy.test_privacy_erase_database import (
    _seed_database_erase,
)


def _approved_erase(privacy_setup) -> dict:
    token = set_request_id(str(uuid.uuid4()))
    try:
        request, _ = privacy_service.create_request(
            privacy_setup["tenant"]["id"],
            privacy_setup["requester"]["member_id"],
            CreatePrivacyRequest(
                subject_type="contact",
                subject_id=privacy_setup["contact_id"],
                action="erase",
                reason="synthetic privacy erase",
            ),
            idempotency_key=f"erase-file-{uuid.uuid4()}",
        )
        approved, job = privacy_service.approve_request(
            privacy_setup["tenant"]["id"],
            privacy_setup["approver"]["member_id"],
            request["id"],
            expected_version=request["version"],
        )
    finally:
        request_id_var.reset(token)
    return {**privacy_setup, "request": approved, "job": job}


def _receipt(
    approved: dict,
    *,
    receipt_id: str | None = None,
) -> PrivacyEraseReceipt:
    with db.session() as session:
        row = PrivacyEraseReceipt(
            tenant_id=approved["tenant"]["id"],
            id=receipt_id or str(uuid.uuid4()),
            request_id=approved["request"]["id"],
            job_id=approved["job"]["id"],
            contact_id=approved["contact_id"],
            phase="preflight",
            counts={},
            files_total=0,
            files_deleted=0,
            evidence_sha256=None,
            completed_at=None,
            error_code=None,
        )
        session.add(row)
        job = session.get(JobRun, (approved["tenant"]["id"], approved["job"]["id"]))
        job.status = "running"
        job.lease_generation = 1
        job.lease_until = now() + timedelta(seconds=60)
        session.commit()
        session.expunge(row)
        return row


def _file_and_ticket(
    privacy_setup,
    root: Path,
    *,
    storage_key_suffix: str | None = None,
    purpose: str = "export",
) -> tuple[FileRecord, str, DownloadTicket]:
    tenant_id = privacy_setup["tenant"]["id"]
    member_id = privacy_setup["requester"]["member_id"]
    file_id = str(uuid.uuid4())
    storage_key = (
        f"tenants/{tenant_id}/exports/{file_id}-{storage_key_suffix}.json"
        if storage_key_suffix
        else f"tenants/{tenant_id}/exports/{file_id}.json"
    )
    path = root / storage_key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'{"subject":"synthetic"}')
    timestamp = now()
    with db.session() as session:
        membership = session.get(Membership, (tenant_id, member_id))
        assert membership is not None
        file_row = FileRecord(
            tenant_id=tenant_id,
            id=file_id,
            purpose=purpose,
            storage_key=storage_key,
            filename="privacy.json",
            declared_mime="application/json",
            detected_mime="application/json",
            size_bytes=path.stat().st_size,
            sha256="a" * 64,
            status="ready",
            upload_token_hash=None,
            upload_expires_at=None,
            uploaded_at=timestamp,
            expires_at=(
                None
                if purpose == "message_attachment"
                else timestamp + timedelta(hours=24)
            ),
            scan_engine="test",
            scan_checked_at=timestamp,
            error_code=None,
            created_by=None if purpose == "message_attachment" else member_id,
        )
        auth_session = AuthSession(
            tenant_id=tenant_id,
            user_id=membership.user_id,
            membership_id=member_id,
            token_hash=f"{uuid.uuid4().hex}{uuid.uuid4().hex}",
            status="active",
            expires_at=timestamp + timedelta(hours=1),
            last_seen_at=timestamp,
            authz_version=membership.authz_version,
            access_mode="normal",
            mfa_verified=True,
        )
        session.add_all((file_row, auth_session))
        session.flush()
        ticket = DownloadTicket(
            tenant_id=tenant_id,
            file_id=file_id,
            ticket_hash=f"{uuid.uuid4().hex}{uuid.uuid4().hex}",
            subject_type="member",
            subject_id=member_id,
            auth_session_id=auth_session.id,
            expires_at=timestamp + timedelta(minutes=1),
            revoked_at=None,
        )
        session.add(ticket)
        session.commit()
        session.expunge(file_row)
        session.expunge(ticket)
        return file_row, str(path), ticket


def _plan(tenant_id: str, contact_id: str, file_id: str) -> ErasePlan:
    return ErasePlan(
        tenant_id=tenant_id,
        contact_id=contact_id,
        conversation_ids=(),
        message_ids=(),
        external_message_ids=(),
        import_ids=(),
        files=(EraseFileCandidate(file_id, "privacy_export"),),
        inbox_event_ids=(),
        counts={"files": 1},
    )


def _media_erase_rows(privacy_setup, tmp_path):
    seeded = _seed_database_erase(privacy_setup)
    root = tmp_path / "private-files"
    file_row, path_text, ticket = _file_and_ticket(
        privacy_setup,
        root,
        purpose="message_attachment",
    )
    with db.session() as session:
        message = session.get(
            Message,
            (privacy_setup["tenant"]["id"], seeded["message_id"]),
        )
        assert message is not None
        message.kind = "media"
        message.body = None
        message.caption = "private media"
        message.file_id = file_row.id
        session.add(
            MessageAttachment(
                tenant_id=privacy_setup["tenant"]["id"],
                message_id=message.id,
                media_type="image",
                status="ready",
                file_id=file_row.id,
                fetch_attempt=1,
                scan_attempt=1,
                next_retry_at=None,
                lease_until=None,
                lease_generation=2,
                error_code=None,
            )
        )
        session.commit()
    return seeded, root, file_row, path_text, ticket


def test_file_stage_deletes_bytes_marks_file_and_revokes_ticket(
    privacy_setup,
    tmp_path,
):
    approved = _approved_erase(privacy_setup)
    receipt = _receipt(approved)
    root = tmp_path / "private"
    file_row, path_text, ticket = _file_and_ticket(privacy_setup, root)
    path = Path(path_text)
    with db.session() as session:
        stored_receipt = session.get(
            PrivacyEraseReceipt,
            (receipt.tenant_id, receipt.id),
        )
        assert stored_receipt is not None
        ensure_erase_file_tasks(
            session,
            stored_receipt,
            _plan(
                privacy_setup["tenant"]["id"],
                privacy_setup["contact_id"],
                file_row.id,
            ),
        )
        session.commit()

    assert (
        process_pending_erase_files(
            tenant_id=privacy_setup["tenant"]["id"],
            receipt_id=receipt.id,
            generation=1,
            settings=Settings(app_env="test", files_private_dir=str(root)),
        )
        == 1
    )

    assert not path.exists()
    with db.session() as session:
        stored_file = session.get(FileRecord, (file_row.tenant_id, file_row.id))
        task = session.execute(
            select(PrivacyEraseFile).where(
                PrivacyEraseFile.tenant_id == file_row.tenant_id,
                PrivacyEraseFile.receipt_id == receipt.id,
                PrivacyEraseFile.file_id == file_row.id,
            )
        ).scalar_one()
        stored_ticket = session.get(
            DownloadTicket,
            (ticket.tenant_id, ticket.id),
        )
    assert stored_file is not None and stored_file.status == "deleted"
    assert task.status == "deleted"
    assert task.attempt == 1
    assert stored_ticket is not None and stored_ticket.revoked_at is not None


def test_message_attachment_file_is_deleted_by_privacy_erase(
    privacy_setup,
    tmp_path,
):
    root = tmp_path / "private-files"
    file_row, path_text, ticket = _file_and_ticket(
        privacy_setup,
        root,
        purpose="message_attachment",
    )
    with db.session() as session:
        candidates = _collect_erase_files(
            session,
            tenant_id=privacy_setup["tenant"]["id"],
            contact_id=privacy_setup["contact_id"],
            import_ids=(),
            messages=(SimpleNamespace(file_id=file_row.id),),
        )
    attachment_candidate = next(
        item for item in candidates if item.file_id == file_row.id
    )
    assert attachment_candidate.reason == "message_attachment"

    approved = _approved_erase(privacy_setup)
    receipt = _receipt(approved)
    plan = ErasePlan(
        tenant_id=privacy_setup["tenant"]["id"],
        contact_id=privacy_setup["contact_id"],
        conversation_ids=(),
        message_ids=(),
        external_message_ids=(),
        import_ids=(),
        files=(attachment_candidate,),
        inbox_event_ids=(),
        counts={"files": 1},
    )
    with db.session() as session:
        ensure_erase_file_tasks(session, receipt, plan)
        session.commit()
    process_pending_erase_files(
        tenant_id=privacy_setup["tenant"]["id"],
        receipt_id=receipt.id,
        generation=1,
        settings=Settings(
            app_env="test",
            files_private_dir=str(root),
        ),
    )
    assert not Path(path_text).exists()
    with db.session() as session:
        stored_file = session.get(
            FileRecord,
            (privacy_setup["tenant"]["id"], file_row.id),
        )
        stored_ticket = session.get(
            DownloadTicket,
            (privacy_setup["tenant"]["id"], ticket.id),
        )
        receipt_file = session.execute(
            select(PrivacyEraseFile).where(
                PrivacyEraseFile.tenant_id == privacy_setup["tenant"]["id"],
                PrivacyEraseFile.receipt_id == receipt.id,
                PrivacyEraseFile.file_id == file_row.id,
            )
        ).scalar_one()
    assert stored_file is not None and stored_file.status == "deleted"
    assert stored_ticket is not None and stored_ticket.revoked_at is not None
    assert receipt_file.status == "deleted"


def test_full_privacy_erase_removes_media_attachment_and_bytes(
    privacy_setup,
    tmp_path,
):
    seeded, root, file_row, path_text, ticket = _media_erase_rows(
        privacy_setup,
        tmp_path,
    )

    approved = _approved_erase(privacy_setup)
    claim = _claim_next_privacy_erase_job()
    assert claim is not None
    assert process_privacy_erase_job(
        *claim,
        settings=Settings(app_env="test", files_private_dir=str(root)),
    )

    assert not Path(path_text).exists()
    with db.session() as session:
        job = session.get(
            JobRun,
            (privacy_setup["tenant"]["id"], approved["job"]["id"]),
        )
        message = session.get(
            Message,
            (privacy_setup["tenant"]["id"], seeded["message_id"]),
        )
        attachment = session.execute(
            select(MessageAttachment).where(
                MessageAttachment.tenant_id == privacy_setup["tenant"]["id"],
                MessageAttachment.message_id == seeded["message_id"],
            )
        ).scalar_one_or_none()
        stored_file = session.get(
            FileRecord,
            (privacy_setup["tenant"]["id"], file_row.id),
        )
        stored_ticket = session.get(
            DownloadTicket,
            (privacy_setup["tenant"]["id"], ticket.id),
        )
    assert job is not None and job.status == "succeeded"
    assert message is None
    assert attachment is None
    assert stored_file is not None and stored_file.status == "deleted"
    assert stored_ticket is not None and stored_ticket.revoked_at is not None


def test_privacy_erase_waits_for_active_media_scan_then_succeeds(
    privacy_setup,
    tmp_path,
):
    seeded, root, file_row, path_text, _ = _media_erase_rows(
        privacy_setup,
        tmp_path,
    )
    with db.session() as session:
        stored_file = session.get(
            FileRecord,
            (privacy_setup["tenant"]["id"], file_row.id),
        )
        attachment = session.execute(
            select(MessageAttachment).where(
                MessageAttachment.tenant_id == privacy_setup["tenant"]["id"],
                MessageAttachment.file_id == file_row.id,
            )
        ).scalar_one()
        stored_file.status = "scanning"
        attachment.status = "scanning"
        attachment.lease_until = now() + timedelta(seconds=60)
        session.commit()

    approved = _approved_erase(privacy_setup)
    settings = Settings(app_env="test", files_private_dir=str(root))
    for _ in range(4):
        claim = _claim_next_privacy_erase_job()
        assert claim is not None
        assert process_privacy_erase_job(*claim, settings=settings)
        with db.session() as session:
            job = session.get(
                JobRun,
                (privacy_setup["tenant"]["id"], approved["job"]["id"]),
            )
            assert job is not None and job.status == "retrying"
            job.next_retry_at = None
            session.commit()
    assert Path(path_text).exists()

    with db.session() as session:
        stored_file = session.get(
            FileRecord,
            (privacy_setup["tenant"]["id"], file_row.id),
        )
        attachment = session.execute(
            select(MessageAttachment).where(
                MessageAttachment.tenant_id == privacy_setup["tenant"]["id"],
                MessageAttachment.file_id == file_row.id,
            )
        ).scalar_one()
        stored_file.status = "ready"
        attachment.status = "ready"
        attachment.lease_until = None
        session.commit()

    claim = _claim_next_privacy_erase_job()
    assert claim is not None
    assert process_privacy_erase_job(*claim, settings=settings)
    assert not Path(path_text).exists()
    with db.session() as session:
        job = session.get(
            JobRun,
            (privacy_setup["tenant"]["id"], approved["job"]["id"]),
        )
        message = session.get(
            Message,
            (privacy_setup["tenant"]["id"], seeded["message_id"]),
        )
        attachment = session.execute(
            select(MessageAttachment).where(
                MessageAttachment.tenant_id == privacy_setup["tenant"]["id"],
                MessageAttachment.message_id == seeded["message_id"],
            )
        ).scalar_one_or_none()
    assert job is not None and job.status == "succeeded"
    assert message is None
    assert attachment is None


def test_missing_file_bytes_is_idempotent(privacy_setup, tmp_path):
    approved = _approved_erase(privacy_setup)
    receipt = _receipt(approved)
    root = tmp_path / "private"
    file_row, path_text, _ = _file_and_ticket(privacy_setup, root)
    Path(path_text).unlink()
    with db.session() as session:
        stored_receipt = session.get(
            PrivacyEraseReceipt,
            (receipt.tenant_id, receipt.id),
        )
        assert stored_receipt is not None
        ensure_erase_file_tasks(
            session,
            stored_receipt,
            _plan(
                privacy_setup["tenant"]["id"],
                privacy_setup["contact_id"],
                file_row.id,
            ),
        )
        session.commit()

    assert (
        process_pending_erase_files(
            tenant_id=privacy_setup["tenant"]["id"],
            receipt_id=receipt.id,
            generation=1,
            settings=Settings(app_env="test", files_private_dir=str(root)),
        )
        == 1
    )
    assert (
        process_pending_erase_files(
            tenant_id=privacy_setup["tenant"]["id"],
            receipt_id=receipt.id,
            generation=1,
            settings=Settings(app_env="test", files_private_dir=str(root)),
        )
        == 0
    )


def test_storage_failure_marks_task_failed_and_keeps_file_ready(
    privacy_setup,
    tmp_path,
    monkeypatch,
):
    approved = _approved_erase(privacy_setup)
    receipt = _receipt(approved)
    root = tmp_path / "private"
    file_row, _, _ = _file_and_ticket(privacy_setup, root)
    with db.session() as session:
        stored_receipt = session.get(
            PrivacyEraseReceipt,
            (receipt.tenant_id, receipt.id),
        )
        assert stored_receipt is not None
        ensure_erase_file_tasks(
            session,
            stored_receipt,
            _plan(
                privacy_setup["tenant"]["id"],
                privacy_setup["contact_id"],
                file_row.id,
            ),
        )
        session.commit()

    def fail_delete(self, storage_key: str) -> None:
        raise OSError("synthetic storage failure")

    monkeypatch.setattr(LocalPrivateStorage, "delete", fail_delete)
    assert (
        process_pending_erase_files(
            tenant_id=privacy_setup["tenant"]["id"],
            receipt_id=receipt.id,
            generation=1,
            settings=Settings(app_env="test", files_private_dir=str(root)),
        )
        == 0
    )
    with db.session() as session:
        stored_file = session.get(FileRecord, (file_row.tenant_id, file_row.id))
        task = session.execute(
            select(PrivacyEraseFile).where(
                PrivacyEraseFile.tenant_id == file_row.tenant_id,
                PrivacyEraseFile.receipt_id == receipt.id,
                PrivacyEraseFile.file_id == file_row.id,
            )
        ).scalar_one()
    assert stored_file is not None and stored_file.status == "ready"
    assert task.status == "failed"
    assert task.error_code == "PRIVACY_ERASE_FILE_DELETE_FAILED"


def test_erase_file_tasks_are_scoped_by_tenant_and_receipt(
    privacy_setup,
    tmp_path,
):
    approved = _approved_erase(privacy_setup)
    first = _receipt(approved)
    root = tmp_path / "private"
    file_row, _, _ = _file_and_ticket(privacy_setup, root)
    with db.session() as session:
        first_row = session.get(PrivacyEraseReceipt, (first.tenant_id, first.id))
        assert first_row is not None
        ensure_erase_file_tasks(
            session,
            first_row,
            _plan(
                privacy_setup["tenant"]["id"],
                privacy_setup["contact_id"],
                file_row.id,
            ),
        )
        session.commit()

    assert (
        process_pending_erase_files(
            tenant_id=privacy_setup["other_tenant"]["id"],
            receipt_id=first.id,
            generation=1,
            settings=Settings(app_env="test", files_private_dir=str(root)),
        )
        == 0
    )


def test_erase_file_tasks_are_idempotent_and_missing_file_fails(
    privacy_setup,
    tmp_path,
):
    approved = _approved_erase(privacy_setup)
    receipt = _receipt(approved)
    root = tmp_path / "private"
    file_row, _, _ = _file_and_ticket(privacy_setup, root)
    plan = _plan(
        privacy_setup["tenant"]["id"],
        privacy_setup["contact_id"],
        file_row.id,
    )
    with db.session() as session:
        stored_receipt = session.get(
            PrivacyEraseReceipt,
            (receipt.tenant_id, receipt.id),
        )
        assert stored_receipt is not None
        assert ensure_erase_file_tasks(session, stored_receipt, plan) == 1
        assert ensure_erase_file_tasks(session, stored_receipt, plan) == 0
        assert stored_receipt.phase == "files"
        session.commit()

    missing = ErasePlan(
        tenant_id=privacy_setup["tenant"]["id"],
        contact_id=privacy_setup["contact_id"],
        conversation_ids=(),
        message_ids=(),
        external_message_ids=(),
        import_ids=(),
        files=(EraseFileCandidate(str(uuid.uuid4()), "privacy_export"),),
        inbox_event_ids=(),
        counts={"files": 1},
    )
    with db.session() as session:
        stored_receipt = session.get(
            PrivacyEraseReceipt,
            (receipt.tenant_id, receipt.id),
        )
        assert stored_receipt is not None
        with pytest.raises(ServiceError) as error:
            ensure_erase_file_tasks(session, stored_receipt, missing)
    assert error.value.code == "PRIVACY_ERASE_FILE_MISSING"


def test_deleted_file_is_idempotent_and_unscannable_state_fails(
    privacy_setup,
    tmp_path,
):
    approved = _approved_erase(privacy_setup)
    receipt = _receipt(approved)
    root = tmp_path / "private"
    deleted_file, _, _ = _file_and_ticket(
        privacy_setup,
        root,
        storage_key_suffix="deleted",
    )
    blocked_file, _, _ = _file_and_ticket(
        privacy_setup,
        root,
        storage_key_suffix="blocked",
    )
    with db.session() as session:
        first = session.get(FileRecord, (deleted_file.tenant_id, deleted_file.id))
        second = session.get(FileRecord, (blocked_file.tenant_id, blocked_file.id))
        assert first is not None and second is not None
        first.status = "deleted"
        second.status = "scanning"
        session.commit()

    plan = ErasePlan(
        tenant_id=privacy_setup["tenant"]["id"],
        contact_id=privacy_setup["contact_id"],
        conversation_ids=(),
        message_ids=(),
        external_message_ids=(),
        import_ids=(),
        files=(
            EraseFileCandidate(deleted_file.id, "privacy_export"),
            EraseFileCandidate(blocked_file.id, "privacy_export"),
        ),
        inbox_event_ids=(),
        counts={"files": 2},
    )
    with db.session() as session:
        stored_receipt = session.get(
            PrivacyEraseReceipt,
            (receipt.tenant_id, receipt.id),
        )
        assert stored_receipt is not None
        ensure_erase_file_tasks(session, stored_receipt, plan)
        session.commit()

    assert (
        process_pending_erase_files(
            tenant_id=privacy_setup["tenant"]["id"],
            receipt_id=receipt.id,
            generation=1,
            settings=Settings(app_env="test", files_private_dir=str(root)),
        )
        == 1
    )
    with db.session() as session:
        tasks = {
            row.file_id: row
            for row in session.scalars(
                select(PrivacyEraseFile).where(
                    PrivacyEraseFile.tenant_id == privacy_setup["tenant"]["id"],
                    PrivacyEraseFile.receipt_id == receipt.id,
                )
            )
        }
    assert tasks[deleted_file.id].status == "deleted"
    assert tasks[blocked_file.id].status == "failed"
    assert tasks[blocked_file.id].error_code == "PRIVACY_ERASE_FILE_STATE_CONFLICT"
    assert (
        process_pending_erase_files(
            tenant_id=privacy_setup["tenant"]["id"],
            receipt_id=str(uuid.uuid4()),
            generation=1,
            settings=Settings(app_env="test", files_private_dir=str(root)),
        )
        == 0
    )


@pytest.mark.parametrize("invalidation", ["lease", "generation", "tenant", "approver"])
def test_file_stage_rechecks_live_claim_before_deleting_bytes(
    privacy_setup,
    tmp_path,
    invalidation,
):
    approved = _approved_erase(privacy_setup)
    receipt = _receipt(approved)
    root = tmp_path / "private"
    file_row, path_text, _ = _file_and_ticket(privacy_setup, root)
    with db.session() as session:
        stored = session.get(PrivacyEraseReceipt, (receipt.tenant_id, receipt.id))
        ensure_erase_file_tasks(
            session, stored, _plan(receipt.tenant_id, approved["contact_id"], file_row.id)
        )
        job = session.get(JobRun, (receipt.tenant_id, approved["job"]["id"]))
        job.status = "running"
        job.lease_generation = 1
        job.lease_until = now() + timedelta(seconds=60)
        if invalidation == "lease":
            job.lease_until = now() - timedelta(seconds=1)
        elif invalidation == "generation":
            job.lease_generation = 2
        elif invalidation == "tenant":
            session.get(Tenant, receipt.tenant_id).status = "suspended"
        else:
            session.get(
                Membership, (receipt.tenant_id, approved["approver"]["member_id"])
            ).status = "disabled"
        session.commit()
    try:
        process_pending_erase_files(
            tenant_id=receipt.tenant_id,
            receipt_id=receipt.id,
            generation=1,
            settings=Settings(app_env="test", files_private_dir=str(root)),
        )
    except ServiceError:
        pass
    assert Path(path_text).exists()
    with db.session() as session:
        assert session.get(FileRecord, (receipt.tenant_id, file_row.id)).status == "ready"
