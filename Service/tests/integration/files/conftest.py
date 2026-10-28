"""F20.01-A private upload fixtures."""

import hashlib
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import text
from starlette.testclient import TestClient

from app import db
from app.core.config import Settings
from app.main import create_app
from app.modules.exports.models import ExportJob
from app.modules.files.models import FileRecord
from app.modules.identity import security as sec
from app.modules.identity.models import JobRun

ORIGIN = {"Origin": "http://testserver"}
FILE_PERMISSIONS = (
    "files.read",
    "files.write",
    "contacts.import",
    "contacts.pii.read",
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_role(
    db_engine,
    tenant_id: str,
    *,
    member_id: str,
    codes: tuple[str, ...],
) -> None:
    timestamp = _now()
    role_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO roles "
                "(tenant_id,id,created_at,updated_at,version,name,enabled) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:role,'-','')),:now,:now,1,:name,1)"
            ),
            {
                "tenant": tenant_id,
                "role": role_id,
                "now": timestamp,
                "name": f"files-{uuid.uuid4().hex[:8]}",
            },
        )
        for code in codes:
            connection.execute(
                text(
                    "INSERT INTO role_permissions "
                    "(tenant_id,id,created_at,updated_at,version,role_id,"
                    "permission_code) VALUES "
                    "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                    ":now,:now,1,UNHEX(REPLACE(:role,'-','')),:code)"
                ),
                {
                    "tenant": tenant_id,
                    "id": str(uuid.uuid4()),
                    "now": timestamp,
                    "role": role_id,
                    "code": code,
                },
            )
        connection.execute(
            text(
                "INSERT INTO member_roles "
                "(tenant_id,id,created_at,updated_at,version,membership_id,role_id) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                ":now,:now,1,UNHEX(REPLACE(:member,'-','')),"
                "UNHEX(REPLACE(:role,'-','')))"
            ),
            {
                "tenant": tenant_id,
                "id": str(uuid.uuid4()),
                "now": timestamp,
                "member": member_id,
                "role": role_id,
            },
        )


@pytest.fixture()
def client(clean_tables, mfa_test_settings, tmp_path, monkeypatch):
    monkeypatch.setenv("FILES_PRIVATE_DIR", str(tmp_path / "private-files"))
    app = create_app(Settings(app_env="test"))
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def file_setup(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
):
    tenant = make_tenant()
    other_tenant = make_tenant()

    def make_actor(
        actor_tenant: dict,
        login_name: str,
        codes: tuple[str, ...],
    ) -> dict:
        user = make_user(password_hash=sec.hash_password("file-password-123"))
        member = make_membership(
            tenant_id=actor_tenant["id"],
            user_id=user["id"],
            login_name=login_name,
            display_name=login_name,
            status="active",
        )
        if codes:
            _seed_role(
                db_engine,
                actor_tenant["id"],
                member_id=member["id"],
                codes=codes,
            )
        return {
            "tenant": actor_tenant,
            "member_id": member["id"],
            "login_name": login_name,
        }

    actors = {
        "admin": make_actor(tenant, "file-admin", FILE_PERMISSIONS),
        "reader": make_actor(tenant, "file-reader", ("files.read",)),
        "no_permission": make_actor(tenant, "file-denied", ()),
        "other": make_actor(other_tenant, "file-other", FILE_PERMISSIONS),
    }

    def switch(actor_name: str) -> dict:
        actor = actors[actor_name]
        client.cookies.clear()
        response = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": actor["tenant"]["code"],
                "username": actor["login_name"],
                "password": "file-password-123",
            },
            headers=ORIGIN,
        )
        assert response.status_code == 200, response.text
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
        return {**actor, "csrf": csrf}

    return {
        "tenant": tenant,
        "other_tenant": other_tenant,
        "actors": actors,
        "switch": switch,
        "db_engine": db_engine,
        "root": Path(os.environ["FILES_PRIVATE_DIR"]),
    }


@pytest.fixture()
def ready_file_factory(file_setup):
    def create(
        *,
        purpose: str = "contact_import",
        status: str = "ready",
        filename: str = "contacts.csv",
        content: bytes = b"name,phone\nAlice,+8613800138000\n",
    ) -> str:
        file_id = str(uuid.uuid4())
        tenant_id = file_setup["tenant"]["id"]
        storage_key = (
            f"tenants/{tenant_id}/quarantine/{file_id}"
        )
        path = file_setup["root"] / storage_key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        timestamp = _now()
        with db.session() as session:
            session.add(
                FileRecord(
                    tenant_id=tenant_id,
                    id=file_id,
                    purpose=purpose,
                    storage_key=storage_key,
                    filename=filename,
                    declared_mime="text/csv",
                    detected_mime="text/csv",
                    size_bytes=len(content),
                    sha256=hashlib.sha256(content).hexdigest(),
                    status=status,
                    upload_token_hash=None,
                    upload_expires_at=(
                        timestamp if purpose == "contact_import" else None
                    ),
                    uploaded_at=timestamp,
                    expires_at=(
                        timestamp + timedelta(hours=24)
                        if purpose == "export"
                        else None
                    ),
                    scan_engine=(
                        "test"
                        if status in {"ready", "rejected"}
                        else None
                    ),
                    scan_checked_at=(
                        timestamp
                        if status in {"ready", "rejected"}
                        else None
                    ),
                    error_code=(
                        "FILE_INFECTED" if status == "rejected" else None
                    ),
                    created_by=file_setup["actors"]["admin"]["member_id"],
                    created_at=timestamp,
                    updated_at=timestamp,
                    version=1,
                )
            )
            session.commit()
        return file_id

    return create


@pytest.fixture()
def expired_export_factory(file_setup, ready_file_factory):
    def create(
        *,
        file_expires_at: datetime | None = None,
        export_expires_at: datetime | None = None,
        owner_status: str = "succeeded",
        purpose: str = "export",
        file_status: str = "ready",
    ) -> dict[str, str]:
        timestamp = _now()
        file_id = ready_file_factory(
            purpose=purpose,
            status=file_status,
            filename=f"{uuid.uuid4().hex[:8]}.csv",
        )
        tenant_id = file_setup["tenant"]["id"]
        export_id = str(uuid.uuid4())
        with db.session() as session:
            file_row = session.get(FileRecord, (tenant_id, file_id))
            assert file_row is not None
            file_row.expires_at = file_expires_at or timestamp - timedelta(minutes=1)

            owner_job = JobRun(
                tenant_id=tenant_id,
                kind="export_generate",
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
                created_at=timestamp - timedelta(hours=1),
                updated_at=timestamp - timedelta(hours=1),
                version=2,
            )
            session.add(owner_job)
            session.flush()
            session.add(
                ExportJob(
                    tenant_id=tenant_id,
                    id=export_id,
                    job_id=owner_job.id,
                    dataset="contacts",
                    requested_by=file_setup["actors"]["admin"]["member_id"],
                    filters={},
                    fields=["contact_id"],
                    file_id=file_id,
                    expires_at=(
                        export_expires_at
                        or file_expires_at
                        or timestamp - timedelta(minutes=1)
                    ),
                    created_at=timestamp - timedelta(hours=1),
                    updated_at=timestamp - timedelta(hours=1),
                    version=2,
                )
            )
            session.commit()
        return {
            "file_id": file_id,
            "export_id": export_id,
            "owner_job_id": owner_job.id,
        }

    return create
