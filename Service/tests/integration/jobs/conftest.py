"""F21.02-A tenant Job list fixtures."""

import uuid
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from sqlalchemy import text

from app.modules.identity import security as sec

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "job-read-password-123"


def _seed_role(
    db_engine,
    tenant_id: str,
    *,
    member_id: str,
    codes: tuple[str, ...],
) -> None:
    if not codes:
        return
    timestamp = datetime.now(UTC).replace(tzinfo=None)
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
                "name": f"job-{uuid.uuid4().hex[:8]}",
            },
        )
        for code in codes:
            connection.execute(
                text(
                    "INSERT INTO role_permissions "
                    "(tenant_id,id,created_at,updated_at,version,role_id,permission_code) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                    "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    "UNHEX(REPLACE(:role,'-','')),:code)"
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
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:member,'-','')),UNHEX(REPLACE(:role,'-','')))"
            ),
            {
                "tenant": tenant_id,
                "id": str(uuid.uuid4()),
                "now": timestamp,
                "member": member_id,
                "role": role_id,
            },
        )


def _insert_job(
    db_engine,
    *,
    tenant_id: str,
    actor_id: str,
    job_id: str,
    created_at: datetime,
    kind: str,
    status: str,
    resource_type: str,
    resource_id: str | None = None,
    lease_until: datetime | None = None,
    next_retry_at: datetime | None = None,
) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO job_runs "
                "(tenant_id,id,created_at,updated_at,version,kind,resource_type,"
                "resource_id,initiator_type,initiator_id,expected_resource_version,"
                "result_resource_type,result_resource_id,processed,succeeded,failed,"
                "status,attempt,lease_until,lease_generation,next_retry_at,error_code) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                ":created,:created,1,:kind,:resource_type,"
                "UNHEX(REPLACE(:resource_id,'-','')),'member',"
                "UNHEX(REPLACE(:actor,'-','')),1,NULL,NULL,:processed,"
                ":succeeded,:failed,:status,1,:lease_until,0,:next_retry_at,:error_code)"
            ),
            {
                "tenant": tenant_id,
                "id": job_id,
                "created": created_at,
                "kind": kind,
                "resource_type": resource_type,
                "resource_id": resource_id or str(uuid.uuid4()),
                "actor": actor_id,
                "processed": 1,
                "succeeded": 1 if status == "succeeded" else 0,
                "failed": 1 if status == "failed" else 0,
                "status": status,
                "lease_until": lease_until,
                "next_retry_at": next_retry_at,
                "error_code": "JOB_FAILED" if status == "failed" else None,
            },
        )


@pytest.fixture()
def insert_job():
    return _insert_job


@pytest.fixture()
def job_setup(
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    mfa_keyring,
):
    tenant = make_tenant()
    other_tenant = make_tenant()

    def make_actor(
        actor_tenant: dict,
        login_name: str,
        codes: tuple[str, ...],
    ) -> dict:
        user_id = str(uuid.uuid4())
        secret = pyotp.random_base32() if "jobs.read" in codes else None
        user = make_user(
            id=user_id,
            password_hash=sec.hash_password(PASSWORD),
            mfa_secret_ref=(
                mfa_keyring.encrypt(secret, context=f"user-mfa:{user_id}")
                if secret is not None
                else None
            ),
        )
        member = make_membership(
            tenant_id=actor_tenant["id"],
            user_id=user["id"],
            login_name=login_name,
            display_name=login_name,
            status="active",
        )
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
            "secret": secret,
        }

    actors = {
        "reader": make_actor(tenant, "job-reader", ("jobs.read",)),
        "cancel_operator": make_actor(
            tenant,
            "job-cancel-operator",
            ("jobs.read", "jobs.cancel"),
        ),
        "retry_operator": make_actor(
            tenant,
            "job-retry-operator",
            ("jobs.read", "jobs.retry"),
        ),
        "detail_only": make_actor(tenant, "job-detail-only", ()),
        "other_reader": make_actor(
            other_tenant,
            "job-other-reader",
            ("jobs.read",),
        ),
        "other_cancel_operator": make_actor(
            other_tenant,
            "job-other-cancel",
            ("jobs.read", "jobs.cancel"),
        ),
        "other_retry_operator": make_actor(
            other_tenant,
            "job-other-retry",
            ("jobs.read", "jobs.retry"),
        ),
    }

    base = datetime(2026, 10, 21, 10, 0, tzinfo=UTC).replace(tzinfo=None)
    jobs = {
        "same_time_low": "60000000-0000-4000-8000-000000000001",
        "same_time_high": "60000000-0000-4000-8000-000000000002",
        "export": "60000000-0000-4000-8000-000000000003",
        "running": "60000000-0000-4000-8000-000000000004",
        "other": "60000000-0000-4000-8000-000000000005",
    }
    _insert_job(
        db_engine,
        tenant_id=tenant["id"],
        actor_id=actors["reader"]["member_id"],
        job_id=jobs["same_time_low"],
        created_at=base,
        kind="member_invitation",
        status="succeeded",
        resource_type="invitation",
    )
    _insert_job(
        db_engine,
        tenant_id=tenant["id"],
        actor_id=actors["reader"]["member_id"],
        job_id=jobs["same_time_high"],
        created_at=base,
        kind="member_invitation",
        status="failed",
        resource_type="invitation",
    )
    _insert_job(
        db_engine,
        tenant_id=tenant["id"],
        actor_id=actors["reader"]["member_id"],
        job_id=jobs["export"],
        created_at=base.replace(hour=11),
        kind="export_generate",
        status="succeeded",
        resource_type="export",
    )
    _insert_job(
        db_engine,
        tenant_id=tenant["id"],
        actor_id=actors["reader"]["member_id"],
        job_id=jobs["running"],
        created_at=base.replace(hour=12),
        kind="contact_import_validate",
        status="running",
        resource_type="contact_import",
    )
    _insert_job(
        db_engine,
        tenant_id=other_tenant["id"],
        actor_id=actors["other_reader"]["member_id"],
        job_id=jobs["other"],
        created_at=base.replace(hour=11),
        kind="member_invitation",
        status="succeeded",
        resource_type="invitation",
    )
    return {
        "tenant": tenant,
        "other_tenant": other_tenant,
        "actors": actors,
        "jobs": jobs,
        "base": base,
        "db_engine": db_engine,
    }


@pytest.fixture()
def job_cancel_setup(job_setup, db_engine):
    base = job_setup["base"]
    pending_id = "60000000-0000-4000-8000-000000000006"
    retrying_id = "60000000-0000-4000-8000-000000000007"
    leased_id = "60000000-0000-4000-8000-000000000008"
    _insert_job(
        db_engine,
        tenant_id=job_setup["tenant"]["id"],
        actor_id=job_setup["actors"]["cancel_operator"]["member_id"],
        job_id=pending_id,
        created_at=base.replace(hour=13),
        kind="file_scan",
        status="pending",
        resource_type="file",
    )
    _insert_job(
        db_engine,
        tenant_id=job_setup["tenant"]["id"],
        actor_id=job_setup["actors"]["cancel_operator"]["member_id"],
        job_id=retrying_id,
        created_at=base.replace(hour=14),
        kind="contact_import_apply",
        status="retrying",
        resource_type="contact_import",
    )
    _insert_job(
        db_engine,
        tenant_id=job_setup["tenant"]["id"],
        actor_id=job_setup["actors"]["cancel_operator"]["member_id"],
        job_id=leased_id,
        created_at=base.replace(hour=15),
        kind="file_scan",
        status="pending",
        resource_type="file",
        lease_until=base.replace(hour=16),
    )
    return {
        **job_setup,
        "pending_id": pending_id,
        "retrying_id": retrying_id,
        "leased_id": leased_id,
    }


@pytest.fixture()
def job_retry_setup(job_setup, db_engine):
    owner = job_setup["actors"]["reader"]
    _seed_role(
        db_engine,
        job_setup["tenant"]["id"],
        member_id=owner["member_id"],
        codes=(
            "files.read",
            "files.write",
            "contacts.import",
            "contacts.read",
            "keyword_scan.run",
        ),
    )
    return {
        **job_setup,
        "owner": owner,
        "retry_operator": job_setup["actors"]["retry_operator"],
    }


@pytest.fixture()
def failed_file_scan(db_engine, insert_job, job_retry_setup):
    tenant_id = job_retry_setup["tenant"]["id"]
    owner_id = job_retry_setup["owner"]["member_id"]
    file_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    timestamp = datetime.now(UTC).replace(tzinfo=None)
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO files "
                "(tenant_id,id,created_at,updated_at,version,purpose,storage_key,"
                "filename,declared_mime,detected_mime,size_bytes,sha256,status,"
                "upload_token_hash,upload_expires_at,uploaded_at,expires_at,"
                "scan_engine,scan_checked_at,error_code,created_by) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,3,'contact_import',:key,"
                "'retry.csv','text/csv','text/csv',12,:sha,'failed',NULL,:expiry,"
                ":now,NULL,NULL,NULL,'FILE_SCAN_UNAVAILABLE',"
                "UNHEX(REPLACE(:owner,'-','')))"
            ),
            {
                "tenant": tenant_id,
                "id": file_id,
                "now": timestamp,
                "key": f"retry/{uuid.uuid4().hex}.csv",
                "sha": "d" * 64,
                "expiry": timestamp + timedelta(days=1),
                "owner": owner_id,
            },
        )
    insert_job(
        db_engine,
        tenant_id=tenant_id,
        actor_id=owner_id,
        job_id=job_id,
        created_at=timestamp - timedelta(minutes=5),
        kind="file_scan",
        status="failed",
        resource_type="file",
        resource_id=file_id,
    )
    return {
        **job_retry_setup,
        "tenant_id": tenant_id,
        "owner_id": owner_id,
        "file_id": file_id,
        "source_job_id": job_id,
    }


@pytest.fixture()
def switch_job_actor(client, job_setup):
    def _switch(actor: dict) -> dict:
        client.cookies.clear()
        response = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": actor["tenant"]["code"],
                "username": actor["login_name"],
                "password": PASSWORD,
            },
            headers=ORIGIN,
        )
        if response.status_code == 202:
            assert actor["secret"] is not None
            verified = client.post(
                "/api/v1/auth/mfa/verify",
                json={
                    "challenge_id": response.json()["data"]["challenge_id"],
                    "code": pyotp.TOTP(actor["secret"]).now(),
                },
                headers=ORIGIN,
            )
            assert verified.status_code == 200, verified.text
        else:
            assert response.status_code == 200, response.text
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
        return {**actor, "csrf": csrf}

    return _switch
