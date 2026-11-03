"""Fixtures for F21.02-H1C platform Job command tests."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pyotp
import pytest
from sqlalchemy.orm import Session

from app.modules.identity import security as sec
from app.modules.identity.models import (
    JobRun,
    PlatformMemberRole,
    PlatformMembership,
    PlatformRole,
    PlatformRolePermission,
    TenantDomain,
)
from app.modules.platform_jobs.models import PlatformJobRun

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "platform-job-command-password-123"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@pytest.fixture()
def platform_actor_factory(
    client,
    db_engine,
    make_user,
    mfa_keyring,
) -> Callable[..., dict[str, Any]]:
    def _make(
        *,
        permissions: tuple[str, ...] = (
            "platform.jobs.read",
            "platform.jobs.cancel",
            "platform.jobs.retry",
            "platform.tenant.update",
        ),
        status: str = "active",
        display_name: str = "Platform Command Operator",
    ) -> dict[str, Any]:
        secret = pyotp.random_base32()
        user_id = str(uuid.uuid4())
        user = make_user(
            id=user_id,
            email_normalized=f"h1c-{uuid.uuid4().hex[:10]}@platform.example.com",
            password_hash=sec.hash_password(PASSWORD),
            mfa_secret_ref=mfa_keyring.encrypt(
                secret,
                context=f"user-mfa:{user_id}",
            ),
        )
        with Session(db_engine) as session:
            membership = PlatformMembership(
                user_id=user["id"],
                display_name=display_name,
                status=status,
                authz_version=1,
            )
            role = PlatformRole(
                code=f"h1c-role-{uuid.uuid4().hex[:10]}",
                name="Platform Command Role",
                enabled=True,
            )
            session.add_all((membership, role))
            session.flush()
            for code in permissions:
                session.add(
                    PlatformRolePermission(
                        role_id=role.id,
                        permission_code=code,
                    )
                )
            session.add(
                PlatformMemberRole(
                    platform_membership_id=membership.id,
                    role_id=role.id,
                )
            )
            membership_id = membership.id
            role_id = role.id
            session.commit()

        client.cookies.clear()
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
            "role_id": role_id,
            "email": user["email_normalized"],
            "secret": secret,
            "permissions": permissions,
        }

    return _make


@pytest.fixture()
def platform_actor(platform_actor_factory) -> dict[str, Any]:
    return platform_actor_factory()


@pytest.fixture()
def platform_csrf(client, platform_actor) -> str:
    response = client.get("/api/v1/platform-auth/csrf")
    assert response.status_code == 200, response.text
    return response.json()["data"]["token"]


@pytest.fixture()
def identity_client(
    client,
    make_tenant,
    make_user,
    make_membership,
) -> Callable[[str], dict[str, str]]:
    def _prepare(identity: str) -> dict[str, str]:
        client.cookies.clear()
        if identity == "anonymous":
            return {}
        if identity == "tenant_m":
            tenant = make_tenant()
            user = make_user(password_hash=sec.hash_password(PASSWORD))
            make_membership(
                tenant_id=tenant["id"],
                user_id=user["id"],
                login_name="h1c-command-m",
                status="active",
            )
            response = client.post(
                "/api/v1/auth/login",
                json={
                    "tenant_code": tenant["code"],
                    "username": "h1c-command-m",
                    "password": PASSWORD,
                },
                headers=ORIGIN,
            )
            assert response.status_code == 200, response.text
            return {}
        if identity == "support_s":
            client.cookies.set("wa_support_session", "invalid")
            return {}
        if identity == "api_key":
            return {"X-API-Key": "invalid"}
        raise AssertionError(f"unknown identity fixture: {identity}")

    return _prepare


@pytest.fixture()
def platform_job_factory(db_engine, platform_actor):
    def _make(
        *,
        status: str = "pending",
        kind: str = "domain_verification",
        resource_type: str = "domain",
        resource_id: str | None = None,
        expected_resource_version: int = 1,
        error_code: str | None = None,
        version: int = 1,
        initiator_id: str | None = None,
        cancel_requested_at: datetime | None = None,
    ) -> str:
        job_id = str(uuid.uuid4())
        current = _now()
        with Session(db_engine) as session:
            session.add(
                PlatformJobRun(
                    id=job_id,
                    kind=kind,
                    resource_type=resource_type,
                    resource_id=resource_id or str(uuid.uuid4()),
                    initiator_type="platform_member",
                    initiator_id=initiator_id or platform_actor["membership_id"],
                    expected_resource_version=expected_resource_version,
                    processed=1 if status in {"succeeded", "failed"} else 0,
                    succeeded=1 if status == "succeeded" else 0,
                    failed=1 if status == "failed" else 0,
                    status=status,
                    attempt=1,
                    lease_until=None,
                    lease_generation=1,
                    next_retry_at=None,
                    error_code=(
                        "JOB_CANCELLED" if status == "cancelled" else error_code
                    ),
                    version=version,
                    cancel_requested_at=cancel_requested_at,
                    cancel_requested_by=(
                        platform_actor["membership_id"]
                        if cancel_requested_at is not None
                        else None
                    ),
                    created_at=current,
                    updated_at=current,
                )
            )
            session.commit()
        return job_id

    return _make


@pytest.fixture()
def domain_factory(db_engine, make_tenant):
    def _make(
        *,
        tenant: dict[str, Any] | None = None,
        version: int = 1,
        verified: bool = False,
    ) -> dict[str, Any]:
        tenant_row = tenant or make_tenant()
        current = _now()
        domain = TenantDomain(
            tenant_id=tenant_row["id"],
            host=f"h1c-{uuid.uuid4().hex}.example.com",
            verification_hash="a" * 64,
            verified_at=current if verified else None,
            enabled=verified,
            version=version,
            created_at=current,
            updated_at=current,
        )
        with Session(db_engine) as session:
            session.add(domain)
            session.commit()
            return {
                "id": domain.id,
                "tenant_id": tenant_row["id"],
                "host": domain.host,
                "version": domain.version,
                "verified_at": domain.verified_at,
            }

    return _make


@pytest.fixture()
def failed_domain_job(
    domain_factory,
    platform_job_factory,
) -> tuple[str, dict[str, Any]]:
    domain = domain_factory()
    job_id = platform_job_factory(
        status="failed",
        resource_id=domain["id"],
        expected_resource_version=domain["version"],
        error_code="DNS_RETRY_EXHAUSTED",
    )
    return job_id, domain


@pytest.fixture()
def shared_job_ids(
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    platform_actor,
):
    shared_id = str(uuid.uuid4())
    current = _now()
    tenant = make_tenant()
    user = make_user(password_hash=sec.hash_password(PASSWORD))
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name="h1c-tenant-member",
        status="active",
    )
    with Session(db_engine) as session:
        session.add_all(
            (
                PlatformJobRun(
                    id=shared_id,
                    kind="domain_verification",
                    resource_type="domain",
                    resource_id=str(uuid.uuid4()),
                    initiator_type="platform_member",
                    initiator_id=platform_actor["membership_id"],
                    expected_resource_version=1,
                    processed=0,
                    succeeded=0,
                    failed=0,
                    status="pending",
                    attempt=0,
                    lease_generation=0,
                    version=1,
                    created_at=current,
                    updated_at=current,
                ),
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
                    version=1,
                    created_at=current,
                    updated_at=current,
                ),
            )
        )
        session.commit()
    return {
        "id": shared_id,
        "tenant": tenant,
        "member": member,
        "password": PASSWORD,
    }


@pytest.fixture()
def cancel_running_job(client, platform_csrf, db_engine):
    def _cancel(job_id: str, expected_version: int):
        response = client.post(
            f"/api/v1/platform-jobs/{job_id}/cancel",
            headers={
                **ORIGIN,
                "X-CSRF-Token": platform_csrf,
                "If-Match": f'"{expected_version}"',
            },
        )
        assert response.status_code == 202, response.text
        return response.json()["data"]

    return _cancel
