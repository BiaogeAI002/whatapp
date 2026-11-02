"""F20.02-A asynchronous private File deletion worker."""

import hashlib
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text

from app import db
from app.modules.contact_imports.models import ContactImport
from app.modules.files.models import FileRecord
from app.modules.files.service import (
    _claim_next_file_delete_job,
    process_file_delete_job,
)
from app.modules.files.storage import LocalPrivateStorage
from app.modules.identity.models import JobRun, Tenant
from app.modules.identity.services.common import now
from app.workers.file_delete_worker import run_once
from tests.integration.files.conftest import ORIGIN


@pytest.mark.parametrize("status", ["suspended", "expired", "archived"])
def test_member_delete_stops_when_tenant_is_no_longer_active(
    client, file_setup, ready_file_factory, status,
):
    actor = file_setup["switch"]("admin")
    file_id = ready_file_factory()
    job_id = _delete_request(client, actor, file_id, key="delete-inactive-tenant-001")
    with db.session() as session:
        tenant = session.get(Tenant, file_setup["tenant"]["id"])
        assert tenant is not None
        tenant.status = status
        session.commit()
    assert run_once(settings=client.app.state.settings) is True
    assert _file_path(file_setup, file_id).is_file()
    assert _file_row(file_setup, file_id).status == "ready"
    assert _job_row(file_setup, job_id).status == "failed"


def _delete_request(
    client,
    actor: dict,
    file_id: str,
    *,
    key: str,
) -> str:
    response = client.delete(
        f"/api/v1/files/{file_id}",
        headers={
            **ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "If-Match": '"1"',
            "Idempotency-Key": key,
        },
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]["id"]


def _file_row(file_setup, file_id: str) -> FileRecord:
    with db.session() as session:
        row = session.get(FileRecord, (file_setup["tenant"]["id"], file_id))
        assert row is not None
        session.expunge(row)
        return row


def _job_row(file_setup, job_id: str) -> JobRun:
    with db.session() as session:
        row = session.get(JobRun, (file_setup["tenant"]["id"], job_id))
        assert row is not None
        session.expunge(row)
        return row


def _file_path(file_setup, file_id: str):
    row = _file_row(file_setup, file_id)
    return file_setup["root"] / row.storage_key


def _seed_import_reference(file_setup, file_id: str) -> None:
    timestamp = now()
    with db.session() as session:
        session.add(
            ContactImport(
                tenant_id=file_setup["tenant"]["id"],
                id=str(uuid.uuid4()),
                source_kind="csv",
                file_id=file_id,
                mapping={"phone": "phone"},
                source_hash=hashlib.sha256(b"source").hexdigest(),
                config_hash=hashlib.sha256(b"config").hexdigest(),
                default_region="CN",
                status="validating",
                counts={
                    "total": 1,
                    "valid": 1,
                    "error": 0,
                    "duplicate": 0,
                    "conflict": 0,
                },
                validation_job_id=None,
                processing_job_id=None,
                initiator_member_id=file_setup["actors"]["admin"]["member_id"],
                confirmed_by=None,
                created_at=timestamp,
                updated_at=timestamp,
                version=1,
            )
        )
        session.commit()


def _revoke_file_write(file_setup, member_id: str) -> None:
    with file_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "DELETE rp FROM role_permissions rp "
                "JOIN member_roles mr ON mr.tenant_id=rp.tenant_id "
                "AND mr.role_id=rp.role_id "
                "WHERE mr.tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND mr.membership_id=UNHEX(REPLACE(:member,'-','')) "
                "AND rp.permission_code='files.write'"
            ),
            {
                "tenant": file_setup["tenant"]["id"],
                "member": member_id,
            },
        )


def test_worker_deletes_unreferenced_bytes_and_completes_job(
    client,
    file_setup,
    ready_file_factory,
):
    admin = file_setup["switch"]("admin")
    file_id = ready_file_factory()
    job_id = _delete_request(
        client,
        admin,
        file_id,
        key="worker-delete-success-0001",
    )
    path = _file_path(file_setup, file_id)
    assert path.is_file()

    assert run_once(settings=client.app.state.settings) is True
    assert run_once(settings=client.app.state.settings) is False

    file_row = _file_row(file_setup, file_id)
    job = _job_row(file_setup, job_id)
    assert file_row.status == "deleted"
    assert file_row.version == 2
    assert not path.exists()
    assert job.status == "succeeded"
    assert job.result_resource_type == "file"
    assert job.result_resource_id == file_id


def test_worker_fails_without_deleting_when_reference_appears(
    client,
    file_setup,
    ready_file_factory,
):
    admin = file_setup["switch"]("admin")
    file_id = ready_file_factory()
    job_id = _delete_request(
        client,
        admin,
        file_id,
        key="worker-delete-reference-0001",
    )
    _seed_import_reference(file_setup, file_id)
    path = _file_path(file_setup, file_id)

    assert run_once(settings=client.app.state.settings) is True

    assert _file_row(file_setup, file_id).status == "ready"
    assert path.is_file()
    job = _job_row(file_setup, job_id)
    assert job.status == "failed"
    assert job.error_code == "RESOURCE_IN_USE"


def test_worker_fails_on_version_change_or_revoked_permission(
    client,
    file_setup,
    ready_file_factory,
):
    admin = file_setup["switch"]("admin")
    version_file_id = ready_file_factory()
    version_job_id = _delete_request(
        client,
        admin,
        version_file_id,
        key="worker-delete-version-0001",
    )
    with db.session() as session:
        row = session.get(
            FileRecord,
            (file_setup["tenant"]["id"], version_file_id),
        )
        assert row is not None
        row.version += 1
        session.commit()
    assert run_once(settings=client.app.state.settings) is True
    assert _job_row(file_setup, version_job_id).error_code == "VERSION_CONFLICT"
    assert _file_path(file_setup, version_file_id).is_file()

    permission_file_id = ready_file_factory()
    permission_job_id = _delete_request(
        client,
        admin,
        permission_file_id,
        key="worker-delete-permission-0001",
    )
    _revoke_file_write(file_setup, admin["member_id"])
    assert run_once(settings=client.app.state.settings) is True
    assert (
        _job_row(file_setup, permission_job_id).error_code
        == "FILE_PERMISSION_REVOKED"
    )
    assert _file_path(file_setup, permission_file_id).is_file()


def test_worker_treats_missing_storage_as_success(
    client,
    file_setup,
    ready_file_factory,
):
    admin = file_setup["switch"]("admin")
    file_id = ready_file_factory()
    job_id = _delete_request(
        client,
        admin,
        file_id,
        key="worker-delete-not-found-0001",
    )
    _file_path(file_setup, file_id).unlink()

    assert run_once(settings=client.app.state.settings) is True

    assert _file_row(file_setup, file_id).status == "deleted"
    assert _job_row(file_setup, job_id).status == "succeeded"


def test_worker_storage_error_fails_job_and_preserves_file_metadata(
    client,
    file_setup,
    ready_file_factory,
    monkeypatch,
):
    admin = file_setup["switch"]("admin")
    file_id = ready_file_factory()
    job_id = _delete_request(
        client,
        admin,
        file_id,
        key="worker-delete-storage-error-0001",
    )
    path = _file_path(file_setup, file_id)

    def fail_delete(self, storage_key: str) -> None:
        raise OSError("storage unavailable")

    monkeypatch.setattr(LocalPrivateStorage, "delete", fail_delete)
    assert run_once(settings=client.app.state.settings) is True

    file_row = _file_row(file_setup, file_id)
    job = _job_row(file_setup, job_id)
    assert file_row.status == "ready"
    assert path.is_file()
    assert job.status == "failed"
    assert job.error_code == "FILE_DELETE_FAILED"


def test_stale_worker_generation_cannot_complete_job(
    client,
    file_setup,
    ready_file_factory,
):
    admin = file_setup["switch"]("admin")
    file_id = ready_file_factory()
    job_id = _delete_request(
        client,
        admin,
        file_id,
        key="worker-delete-generation-0001",
    )
    stale_claim = _claim_next_file_delete_job()
    assert stale_claim is not None
    assert stale_claim[2] == job_id
    tenant_id, claimed_file_id, claimed_job_id, stale_generation = stale_claim

    with db.session() as session:
        job = session.get(JobRun, (tenant_id, claimed_job_id))
        assert job is not None
        job.status = "running"
        job.lease_until = now() - timedelta(seconds=1)
        session.commit()
    fresh_claim = _claim_next_file_delete_job()
    assert fresh_claim is not None
    assert fresh_claim[3] > stale_generation

    assert not process_file_delete_job(
        tenant_id,
        claimed_file_id,
        claimed_job_id,
        stale_generation,
        settings=client.app.state.settings,
    )
    assert _file_row(file_setup, file_id).status == "ready"
    assert _file_path(file_setup, file_id).is_file()
