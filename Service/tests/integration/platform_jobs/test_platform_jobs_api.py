"""F21.02-H1A P-only Platform Job read API."""

import uuid
from datetime import datetime, timedelta

import pyotp
from sqlalchemy.orm import Session

from app.modules.identity import security as sec
from app.modules.identity.models import (
    JobRun,
    PlatformMemberRole,
    PlatformMembership,
    PlatformRole,
    PlatformRolePermission,
)
from app.modules.platform_jobs.models import PlatformJobRun

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "platform-jobs-password-123"


def _platform_actor(
    client,
    db_engine,
    make_user,
    mfa_keyring,
    *,
    permissions: tuple[str, ...],
) -> dict:
    secret = pyotp.random_base32()
    user_id = str(uuid.uuid4())
    user = make_user(
        id=user_id,
        email_normalized=f"platform-jobs-{uuid.uuid4().hex[:8]}@example.com",
        password_hash=sec.hash_password(PASSWORD),
        mfa_secret_ref=mfa_keyring.encrypt(
            secret,
            context=f"user-mfa:{user_id}",
        ),
    )
    with Session(db_engine) as session:
        membership = PlatformMembership(
            user_id=user_id,
            display_name="Platform Job Reader",
            status="active",
            authz_version=1,
        )
        role = PlatformRole(
            code=f"platform-jobs-{uuid.uuid4().hex[:8]}",
            name="Platform Job Reader",
            enabled=True,
        )
        session.add_all((membership, role))
        session.flush()
        session.add_all(
            [
                PlatformRolePermission(
                    role_id=role.id,
                    permission_code=code,
                )
                for code in permissions
            ]
        )
        session.add(
            PlatformMemberRole(
                platform_membership_id=membership.id,
                role_id=role.id,
            )
        )
        membership_id = membership.id
        session.commit()

    login = client.post(
        "/api/v1/platform-auth/login",
        json={
            "email": user["email_normalized"],
            "password": PASSWORD,
        },
        headers=ORIGIN,
    )
    assert login.status_code == 202, login.text
    verified = client.post(
        "/api/v1/platform-auth/mfa/verify",
        json={
            "challenge_id": login.json()["data"]["challenge_id"],
            "code": pyotp.TOTP(secret).now(),
        },
        headers=ORIGIN,
    )
    assert verified.status_code == 200, verified.text
    return {
        "membership_id": membership_id,
        "email": user["email_normalized"],
    }


def _platform_job(
    db_engine,
    *,
    kind: str,
    status: str,
    created_at: datetime,
    initiator_id: str,
    result: bool = False,
) -> str:
    job_id = str(uuid.uuid4())
    resource_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        session.add(
            PlatformJobRun(
                id=job_id,
                kind=kind,
                resource_type="template_version",
                resource_id=resource_id,
                initiator_type="platform_member",
                initiator_id=initiator_id,
                expected_resource_version=2,
                result_resource_type="template_version" if result else None,
                result_resource_id=resource_id if result else None,
                processed=1,
                succeeded=1 if status == "succeeded" else 0,
                failed=1 if status == "failed" else 0,
                status=status,
                attempt=1,
                lease_until=None,
                lease_generation=1,
                next_retry_at=None,
                error_code="PROVIDER_REJECTED" if status == "failed" else None,
                created_at=created_at,
                updated_at=created_at,
                version=1,
            )
        )
        session.commit()
    return job_id


def test_platform_jobs_list_detail_filters_cursor_and_dto(
    client,
    db_engine,
    make_user,
    mfa_keyring,
):
    actor = _platform_actor(
        client,
        db_engine,
        make_user,
        mfa_keyring,
        permissions=("platform.jobs.read",),
    )
    base = datetime(2026, 10, 29, 0, 0)
    older = _platform_job(
        db_engine,
        kind="template_validation",
        status="succeeded",
        created_at=base,
        initiator_id=actor["membership_id"],
        result=True,
    )
    newer = _platform_job(
        db_engine,
        kind="template_validation",
        status="failed",
        created_at=base + timedelta(seconds=1),
        initiator_id=actor["membership_id"],
    )
    _platform_job(
        db_engine,
        kind="platform_file_scan",
        status="running",
        created_at=base + timedelta(seconds=2),
        initiator_id=actor["membership_id"],
    )

    page = client.get(
        "/api/v1/platform-jobs",
        params={"kind": "template_validation", "limit": 1},
    )
    assert page.status_code == 200, page.text
    assert page.headers["cache-control"] == "private, no-store"
    body = page.json()
    assert len(body["data"]) == 1
    assert body["data"][0]["id"] == newer
    assert body["data"][0]["status_url"] == (
        f"/api/v1/platform-jobs/{newer}"
    )
    assert body["data"][0]["resource"]["url"] is None
    assert body["data"][0]["result_resource"] is None
    for forbidden in (
        "tenant_id",
        "initiator_type",
        "initiator_id",
        "lease_until",
        "lease_generation",
        "next_retry_at",
    ):
        assert forbidden not in body["data"][0]
    cursor = body["page"]["next_cursor"]
    assert cursor

    next_page = client.get(
        "/api/v1/platform-jobs",
        params={
            "kind": "template_validation",
            "limit": 1,
            "cursor": cursor,
        },
    )
    assert next_page.status_code == 200, next_page.text
    assert next_page.json()["data"][0]["id"] == older

    changed = client.get(
        "/api/v1/platform-jobs",
        params={
            "kind": "template_validation",
            "status": "failed",
            "limit": 1,
            "cursor": cursor,
        },
    )
    assert changed.status_code == 400

    detail = client.get(f"/api/v1/platform-jobs/{older}")
    assert detail.status_code == 200, detail.text
    assert detail.headers["cache-control"] == "private, no-store"
    assert detail.json()["data"]["result_resource"] == {
        "type": "template_version",
        "id": detail.json()["data"]["resource"]["id"],
        "url": None,
    }
    assert client.get(f"/api/v1/platform-jobs/{uuid.uuid4()}").status_code == 404


def test_platform_jobs_requires_p_permission_and_p_identity(
    client,
    db_engine,
    make_user,
    make_membership,
    mfa_keyring,
):
    assert client.get("/api/v1/platform-jobs").status_code == 401

    _platform_actor(
        client,
        db_engine,
        make_user,
        mfa_keyring,
        permissions=(),
    )
    assert client.get("/api/v1/platform-jobs").status_code == 403

    client.cookies.clear()
    user = make_user(password_hash=sec.hash_password(PASSWORD))
    tenant_id = make_membership(
        user_id=user["id"],
        login_name="platform-jobs-m",
        status="active",
    )["tenant_id"]
    with db_engine.connect() as connection:
        from sqlalchemy import text

        code = connection.execute(
            text("SELECT code FROM tenants WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"id": tenant_id},
        ).scalar_one()
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": code,
            "username": "platform-jobs-m",
            "password": PASSWORD,
        },
        headers=ORIGIN,
    )
    assert login.status_code == 200, login.text
    assert client.get("/api/v1/platform-jobs").status_code == 401

    client.cookies.clear()
    client.cookies.set("wa_support_session", "invalid")
    assert client.get("/api/v1/platform-jobs").status_code == 401

    client.cookies.clear()
    assert (
        client.get(
            "/api/v1/platform-jobs",
            headers={"Authorization": "Bearer invalid"},
        ).status_code
        == 401
    )


def test_platform_and_tenant_jobs_are_physically_separate(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    mfa_keyring,
):
    _platform_actor(
        client,
        db_engine,
        make_user,
        mfa_keyring,
        permissions=("platform.jobs.read",),
    )
    shared_id = str(uuid.uuid4())
    created_at = datetime(2026, 10, 29, 1, 0)
    with Session(db_engine) as session:
        session.add(
            PlatformJobRun(
                id=shared_id,
                kind="platform_file_scan",
                resource_type="catalog_asset",
                resource_id=str(uuid.uuid4()),
                initiator_type="system",
                initiator_id=str(uuid.uuid4()),
                expected_resource_version=1,
                processed=0,
                succeeded=0,
                failed=0,
                status="pending",
                attempt=0,
                lease_generation=0,
                created_at=created_at,
                updated_at=created_at,
                version=1,
            )
        )
        session.commit()
    platform_ids = {
        row["id"]
        for row in client.get("/api/v1/platform-jobs").json()["data"]
    }
    assert shared_id in platform_ids

    client.cookies.clear()
    tenant = make_tenant()
    user = make_user(password_hash=sec.hash_password(PASSWORD))
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name="platform-jobs-separate",
        status="active",
    )
    with Session(db_engine) as session:
        session.add(
            JobRun(
                id=shared_id,
                tenant_id=tenant["id"],
                kind="file_scan",
                resource_type="file",
                resource_id=str(uuid.uuid4()),
                initiator_type="member",
                initiator_id=member["id"],
                expected_resource_version=1,
                processed=0,
                succeeded=0,
                failed=0,
                status="pending",
                attempt=0,
                lease_generation=0,
                created_at=created_at,
                updated_at=created_at,
                version=1,
            )
        )
        session.commit()
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "platform-jobs-separate",
            "password": PASSWORD,
        },
        headers=ORIGIN,
    )
    assert login.status_code == 200, login.text
    assert client.get(f"/api/v1/jobs/{shared_id}").status_code == 200
    assert client.get("/api/v1/platform-jobs").status_code == 401

    client.cookies.clear()
    _platform_actor(
        client,
        db_engine,
        make_user,
        mfa_keyring,
        permissions=("platform.jobs.read",),
    )
    platform_detail = client.get(f"/api/v1/platform-jobs/{shared_id}")
    assert platform_detail.status_code == 200
    assert platform_detail.json()["data"]["kind"] == "platform_file_scan"
    assert client.get(f"/api/v1/jobs/{shared_id}").status_code == 401


def test_read_only_platform_actor_cannot_mutate_jobs(
    client,
    db_engine,
    make_user,
    mfa_keyring,
):
    actor = _platform_actor(
        client,
        db_engine,
        make_user,
        mfa_keyring,
        permissions=("platform.jobs.read",),
    )
    job_id = _platform_job(
        db_engine,
        kind="template_validation",
        status="pending",
        created_at=datetime(2026, 10, 29, 2, 0),
        initiator_id=actor["membership_id"],
    )
    assert client.post(f"/api/v1/platform-jobs/{job_id}/cancel").status_code == 403
    assert client.post("/api/v1/platform-jobs", json={}).status_code == 405
    assert client.delete(f"/api/v1/platform-jobs/{job_id}").status_code == 405
    assert client.post(f"/api/v1/platform-jobs/{job_id}/retry").status_code == 403
