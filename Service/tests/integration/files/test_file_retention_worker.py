"""F20.02-B1 system file delete jobs for expired Export Files."""

from datetime import timedelta

from app import db
from app.modules.files.models import FileRecord
from app.modules.files.retention import enqueue_expired_export_files
from app.modules.files.service import (
    _claim_next_file_delete_job,
    process_file_delete_job,
)
from app.modules.identity.models import JobRun
from app.modules.identity.services.common import now


def _file_row(file_setup, file_id: str) -> FileRecord:
    with db.session() as session:
        row = session.get(FileRecord, (file_setup["tenant"]["id"], file_id))
        assert row is not None
        session.expunge(row)
        return row


def _file_path(file_setup, file_id: str):
    return file_setup["root"] / _file_row(file_setup, file_id).storage_key


def _system_job(file_setup, file_id: str) -> JobRun:
    with db.session() as session:
        row = session.get(FileRecord, (file_setup["tenant"]["id"], file_id))
        assert row is not None
        job = JobRun(
            tenant_id=file_setup["tenant"]["id"],
            kind="file_delete",
            resource_type="file",
            resource_id=file_id,
            initiator_type="system",
            initiator_id=file_setup["actors"]["admin"]["member_id"],
            expected_resource_version=row.version,
            status="pending",
            processed=0,
            succeeded=0,
            failed=0,
            attempt=0,
            created_at=now(),
            updated_at=now(),
            version=1,
        )
        session.add(job)
        session.commit()
        session.refresh(job)
        session.expunge(job)
        return job


def _job_row(file_setup, job_id: str) -> JobRun:
    with db.session() as session:
        row = session.get(JobRun, (file_setup["tenant"]["id"], job_id))
        assert row is not None
        session.expunge(row)
        return row


def test_system_retention_deletes_expired_export_bytes(
    client,
    file_setup,
    expired_export_factory,
):
    export = expired_export_factory()
    result = enqueue_expired_export_files(batch_size=10, now=now())
    assert result["enqueued"] == 1
    claim = _claim_next_file_delete_job()
    assert claim is not None
    path = _file_path(file_setup, export["file_id"])
    assert path.is_file()

    assert process_file_delete_job(
        *claim,
        settings=client.app.state.settings,
    )

    assert not path.exists()
    assert _file_row(file_setup, export["file_id"]).status == "deleted"
    job = _job_row(file_setup, claim[2])
    assert job.initiator_type == "system"
    assert job.status == "succeeded"


def test_system_retention_rejects_unexpired_file(
    client,
    file_setup,
    expired_export_factory,
):
    current = now()
    export = expired_export_factory(
        file_expires_at=current + timedelta(hours=1),
        export_expires_at=current + timedelta(hours=1),
    )
    job = _system_job(file_setup, export["file_id"])
    claim = _claim_next_file_delete_job()
    assert claim is not None

    assert process_file_delete_job(
        *claim,
        settings=client.app.state.settings,
    )

    assert _file_row(file_setup, export["file_id"]).status == "ready"
    assert _file_path(file_setup, export["file_id"]).is_file()
    failed = _job_row(file_setup, job.id)
    assert failed.status == "failed"
    assert failed.error_code == "FILE_STATE_CONFLICT"


def test_system_retention_rejects_contact_import_or_unfinished_owner(
    client,
    file_setup,
    expired_export_factory,
):
    contact_import = expired_export_factory(purpose="contact_import")
    contact_job = _system_job(file_setup, contact_import["file_id"])
    contact_claim = _claim_next_file_delete_job()
    assert contact_claim is not None
    assert process_file_delete_job(
        *contact_claim,
        settings=client.app.state.settings,
    )
    assert _job_row(file_setup, contact_job.id).error_code == "RESOURCE_IN_USE"
    assert _file_path(file_setup, contact_import["file_id"]).is_file()

    unfinished = expired_export_factory(owner_status="pending")
    unfinished_job = _system_job(file_setup, unfinished["file_id"])
    unfinished_claim = _claim_next_file_delete_job()
    assert unfinished_claim is not None
    assert process_file_delete_job(
        *unfinished_claim,
        settings=client.app.state.settings,
    )
    assert (
        _job_row(file_setup, unfinished_job.id).error_code
        == "RESOURCE_IN_USE"
    )
    assert _file_path(file_setup, unfinished["file_id"]).is_file()
