"""F20.02-B1 expired Export File retention candidate selection."""

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app import db
from app.modules.exports.models import ExportJob
from app.modules.files.models import FileRecord
from app.modules.files.retention import (
    enqueue_expired_export_files,
    retention_delete_error,
)
from app.modules.identity.models import JobRun

NOW = datetime(2026, 10, 26, 12, 0, 0)


def _seed_export(
    file_setup,
    ready_file_factory,
    *,
    label: str,
    file_expires_at: datetime,
    export_expires_at: datetime | None = None,
    owner_status: str = "succeeded",
    owner_kind: str = "export_generate",
    dataset: str = "contacts",
) -> dict[str, str]:
    file_id = ready_file_factory(
        purpose="export",
        filename=f"{label}.csv",
    )
    tenant_id = file_setup["tenant"]["id"]
    export_id = str(uuid.uuid4())
    with db.session() as session:
        file_row = session.get(FileRecord, (tenant_id, file_id))
        assert file_row is not None
        file_row.expires_at = file_expires_at

        owner_job = JobRun(
            tenant_id=tenant_id,
            kind=owner_kind,
            resource_type="export",
            resource_id=export_id,
            initiator_type="member",
            initiator_id=file_setup["actors"]["admin"]["member_id"],
            expected_resource_version=1,
            status=owner_status,
            processed=1 if owner_status == "succeeded" else 0,
            succeeded=1 if owner_status == "succeeded" else 0,
            failed=0,
            attempt=1,
            created_at=NOW - timedelta(hours=2),
            updated_at=NOW - timedelta(hours=2),
            version=2,
        )
        session.add(owner_job)
        session.flush()
        session.add(
            ExportJob(
                tenant_id=tenant_id,
                id=export_id,
                job_id=owner_job.id,
                dataset=dataset,
                requested_by=file_setup["actors"]["admin"]["member_id"],
                filters={},
                fields=["contact_id"],
                file_id=file_id,
                expires_at=export_expires_at or file_expires_at,
                created_at=NOW - timedelta(hours=2),
                updated_at=NOW - timedelta(hours=2),
                version=2,
            )
        )
        session.commit()
        return {
            "file_id": file_id,
            "export_id": export_id,
            "owner_job_id": owner_job.id,
        }


def _delete_jobs(file_setup) -> list[JobRun]:
    with db.session() as session:
        rows = session.execute(
            select(JobRun)
            .where(
                JobRun.tenant_id == file_setup["tenant"]["id"],
                JobRun.kind == "file_delete",
            )
            .order_by(JobRun.created_at, JobRun.id)
        ).scalars().all()
        for row in rows:
            session.expunge(row)
        return rows


@pytest.mark.parametrize("owner_status", ["pending", "succeeded"])
def test_retention_preserves_file_with_another_unexpired_owner(
    file_setup, ready_file_factory, owner_status,
):
    expired = _seed_export(
        file_setup, ready_file_factory, label="expired-owner",
        file_expires_at=NOW - timedelta(hours=1),
    )
    other = _seed_export(
        file_setup, ready_file_factory, label="live-owner",
        file_expires_at=NOW + timedelta(hours=1), owner_status=owner_status,
    )
    tenant_id = file_setup["tenant"]["id"]
    with db.session() as session:
        owner = session.get(ExportJob, (tenant_id, other["export_id"]))
        assert owner is not None
        owner.file_id = expired["file_id"]
        session.commit()
    result = enqueue_expired_export_files(batch_size=10, now=NOW)
    assert result["enqueued"] == 0
    assert _delete_jobs(file_setup) == []
    with db.session() as session:
        file_row = session.get(FileRecord, (tenant_id, expired["file_id"]))
        assert file_row is not None
        assert retention_delete_error(
            session, tenant_id=tenant_id, file_row=file_row,
            expected_version=file_row.version, current=NOW,
        ) == "RESOURCE_IN_USE"


def test_enqueue_expired_export_files_selects_only_eligible_rows(
    file_setup,
    ready_file_factory,
):
    eligible = _seed_export(
        file_setup,
        ready_file_factory,
        label="eligible",
        file_expires_at=NOW - timedelta(minutes=5),
    )
    _seed_export(
        file_setup,
        ready_file_factory,
        label="unexpired",
        file_expires_at=NOW + timedelta(minutes=5),
    )
    _seed_export(
        file_setup,
        ready_file_factory,
        label="unfinished-owner",
        file_expires_at=NOW - timedelta(minutes=5),
        owner_status="pending",
    )
    import_file_id = ready_file_factory(
        purpose="contact_import",
        filename="contact-import.csv",
    )
    with db.session() as session:
        import_file = session.get(
            FileRecord,
            (file_setup["tenant"]["id"], import_file_id),
        )
        assert import_file is not None
        import_file.expires_at = NOW - timedelta(days=1)
        session.commit()

    result = enqueue_expired_export_files(batch_size=10, now=NOW)

    jobs = _delete_jobs(file_setup)
    assert result == {
        "candidates": 1,
        "enqueued": 1,
        "reused": 0,
        "skipped": 0,
    }
    assert len(jobs) == 1
    assert jobs[0].resource_id == eligible["file_id"]
    assert jobs[0].initiator_type == "system"
    assert jobs[0].initiator_id == file_setup["actors"]["admin"]["member_id"]
    assert jobs[0].status == "pending"


def test_dry_run_returns_candidates_without_creating_jobs(
    file_setup,
    ready_file_factory,
):
    _seed_export(
        file_setup,
        ready_file_factory,
        label="dry-run",
        file_expires_at=NOW - timedelta(minutes=1),
    )

    result = enqueue_expired_export_files(
        batch_size=10,
        now=NOW,
        dry_run=True,
    )

    assert result["candidates"] == 1
    assert result["enqueued"] == 0
    assert _delete_jobs(file_setup) == []


def test_active_delete_job_is_reused_and_batch_is_stable(
    file_setup,
    ready_file_factory,
):
    older = _seed_export(
        file_setup,
        ready_file_factory,
        label="older",
        file_expires_at=NOW - timedelta(hours=2),
    )
    newer = _seed_export(
        file_setup,
        ready_file_factory,
        label="newer",
        file_expires_at=NOW - timedelta(hours=1),
    )
    with db.session() as session:
        session.add(
            JobRun(
                tenant_id=file_setup["tenant"]["id"],
                kind="file_delete",
                resource_type="file",
                resource_id=older["file_id"],
                initiator_type="system",
                initiator_id=file_setup["actors"]["admin"]["member_id"],
                expected_resource_version=1,
                status="running",
                processed=0,
                succeeded=0,
                failed=0,
                attempt=1,
                lease_generation=1,
                lease_until=NOW + timedelta(minutes=1),
                created_at=NOW - timedelta(minutes=30),
                updated_at=NOW - timedelta(minutes=30),
                version=2,
            )
        )
        session.commit()

    first = enqueue_expired_export_files(batch_size=1, now=NOW)
    assert first == {
        "candidates": 1,
        "enqueued": 1,
        "reused": 0,
        "skipped": 0,
    }

    second = enqueue_expired_export_files(batch_size=1, now=NOW)
    jobs = _delete_jobs(file_setup)
    assert second == {
        "candidates": 0,
        "enqueued": 0,
        "reused": 0,
        "skipped": 0,
    }
    assert [job.resource_id for job in jobs] == [
        older["file_id"],
        newer["file_id"],
    ]


def test_missing_export_ownership_is_skipped(
    file_setup,
    ready_file_factory,
):
    file_id = ready_file_factory(
        purpose="export",
        filename="orphan.csv",
    )
    with db.session() as session:
        file_row = session.get(FileRecord, (file_setup["tenant"]["id"], file_id))
        assert file_row is not None
        file_row.expires_at = NOW - timedelta(hours=1)
        session.commit()

    result = enqueue_expired_export_files(batch_size=10, now=NOW)
    assert result["candidates"] == 0
    assert _delete_jobs(file_setup) == []


def test_expired_privacy_export_file_is_eligible(
    file_setup,
    ready_file_factory,
):
    privacy_export = _seed_export(
        file_setup,
        ready_file_factory,
        label="privacy",
        file_expires_at=NOW - timedelta(minutes=1),
        owner_kind="privacy_export",
        dataset="privacy_contact",
    )

    result = enqueue_expired_export_files(batch_size=10, now=NOW)

    jobs = _delete_jobs(file_setup)
    assert result == {
        "candidates": 1,
        "enqueued": 1,
        "reused": 0,
        "skipped": 0,
    }
    assert [job.resource_id for job in jobs] == [privacy_export["file_id"]]
