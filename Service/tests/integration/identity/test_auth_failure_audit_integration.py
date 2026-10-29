"""F21.01-C tenant/platform login and MFA failure integration audit."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.identity import security as sec
from app.modules.identity.models import (
    AuthChallenge,
    AuthFailureCounter,
    MemberRole,
    PlatformAuditLog,
    PlatformMembership,
    Role,
    RolePermission,
    User,
)
from app.modules.identity.services.common import ServiceError

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "auth-audit-password-123"


def _tenant_login(client, tenant_code: str, username: str, password: str):
    return client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant_code,
            "username": username,
            "password": password,
        },
        headers=ORIGIN,
    )


def _platform_login(client, email: str, password: str):
    return client.post(
        "/api/v1/platform-auth/login",
        json={"email": email, "password": password},
        headers=ORIGIN,
    )


def _audit_rows(db_engine):
    with Session(db_engine) as session:
        return list(
            session.execute(
                select(PlatformAuditLog).order_by(PlatformAuditLog.created_at)
            ).scalars()
        )


def test_tenant_login_failures_and_lock_are_audited_without_identity(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
):
    tenant = make_tenant(code="acme-auth-audit")
    user = make_user(password_hash=sec.hash_password(PASSWORD))
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name="auth-subject",
        status="active",
    )

    for _ in range(5):
        response = _tenant_login(
            client,
            tenant["code"],
            member["login_name"],
            "wrong-password",
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == sec.INVALID_CREDENTIALS
    limited = _tenant_login(
        client,
        tenant["code"],
        member["login_name"],
        "wrong-password",
    )
    assert limited.status_code == 429

    rows = _audit_rows(db_engine)
    assert [row.action for row in rows] == [
        "auth.login_failed",
        "auth.login_failed",
        "auth.login_failed",
        "auth.login_failed",
        "auth.login_failed",
        "auth.rate_limited",
    ]
    assert all(row.actor_id is None for row in rows)
    assert all(row.actor_type == "system" for row in rows)
    assert all(row.target_tenant_id == tenant["id"] for row in rows)
    assert rows[0].redacted_metadata == {
        "realm": "tenant",
        "stage": "password",
        "reason": "invalid_password",
    }
    assert rows[-1].redacted_metadata["reason"] == "throttle_locked"
    serialized = " ".join(str(row.redacted_metadata) for row in rows)
    assert PASSWORD not in serialized
    assert "wrong-password" not in serialized
    assert member["login_name"] not in serialized
    assert tenant["code"] not in serialized


def test_unknown_tenant_password_error_keeps_audit_tenant_null(
    client,
    db_engine,
):
    response = _tenant_login(
        client,
        "missing-tenant",
        "missing-user",
        "wrong-password",
    )
    assert response.status_code == 401
    rows = _audit_rows(db_engine)
    assert len(rows) == 1
    assert rows[0].target_tenant_id is None
    assert rows[0].redacted_metadata == {
        "realm": "tenant",
        "stage": "password",
        "reason": "tenant_not_found",
    }


def test_platform_login_failure_uses_system_audit(
    client,
    db_engine,
    make_user,
):
    user = make_user(
        email_normalized="platform-auth@example.com",
        password_hash=sec.hash_password(PASSWORD),
    )
    with Session(db_engine) as session:
        session.add(
            PlatformMembership(
                user_id=user["id"],
                display_name="Platform Auth",
                status="active",
                authz_version=1,
            )
        )
        session.commit()

    response = _platform_login(
        client,
        "platform-auth@example.com",
        "wrong-password",
    )
    assert response.status_code == 401
    rows = _audit_rows(db_engine)
    assert len(rows) == 1
    assert rows[0].target_tenant_id is None
    assert rows[0].actor_type == "system"
    assert rows[0].action == "auth.login_failed"
    assert rows[0].redacted_metadata == {
        "realm": "platform",
        "stage": "password",
        "reason": "invalid_password",
    }
    serialized = str(rows[0].redacted_metadata)
    assert "platform-auth@example.com" not in serialized
    assert "wrong-password" not in serialized


def _admin_with_mfa(
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    mfa_keyring,
):
    tenant = make_tenant(code="acme-auth-mfa")
    secret = "JBSWY3DPEHPK3PXP"
    user_id = str(uuid.uuid4())
    user = make_user(
        id=user_id,
        password_hash=sec.hash_password(PASSWORD),
        mfa_secret_ref=mfa_keyring.encrypt(
            secret,
            context=f"user-mfa:{user_id}",
        ),
    )
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name="auth-mfa-admin",
        status="active",
    )
    role = Role(
        tenant_id=tenant["id"],
        name="auth-mfa-role",
        enabled=True,
    )
    with Session(db_engine) as session:
        session.add(role)
        session.flush()
        session.add(
            RolePermission(
                tenant_id=tenant["id"],
                role_id=role.id,
                permission_code="jobs.read",
            )
        )
        session.add(
            MemberRole(
                tenant_id=tenant["id"],
                membership_id=member["id"],
                role_id=role.id,
            )
        )
        session.commit()
    return tenant, member, secret


def test_tenant_mfa_failures_and_fifth_attempt_lock_are_audited(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    mfa_keyring,
):
    tenant, member, _ = _admin_with_mfa(
        db_engine,
        make_tenant,
        make_user,
        make_membership,
        mfa_keyring,
    )
    challenge = _tenant_login(client, tenant["code"], member["login_name"], PASSWORD)
    assert challenge.status_code == 202
    challenge_id = challenge.json()["data"]["challenge_id"]
    statuses = []
    for _ in range(5):
        response = client.post(
            "/api/v1/auth/mfa/verify",
            json={"challenge_id": challenge_id, "code": "000000"},
            headers=ORIGIN,
        )
        statuses.append(response.status_code)
    assert statuses == [401, 401, 401, 401, 409]

    rows = _audit_rows(db_engine)
    assert [row.action for row in rows] == [
        "auth.mfa_failed",
        "auth.mfa_failed",
        "auth.mfa_failed",
        "auth.mfa_failed",
        "auth.mfa_failed",
        "auth.rate_limited",
    ]
    assert all(row.target_tenant_id == tenant["id"] for row in rows)
    assert rows[-1].redacted_metadata["reason"] == "challenge_locked"


def test_platform_mfa_failure_is_audited_without_tenant(
    client,
    db_engine,
    make_user,
    mfa_keyring,
):
    secret = "JBSWY3DPEHPK3PXP"
    user_id = str(uuid.uuid4())
    user = make_user(
        id=user_id,
        email_normalized="platform-auth@example.com",
        password_hash=sec.hash_password(PASSWORD),
        mfa_secret_ref=mfa_keyring.encrypt(
            secret,
            context=f"user-mfa:{user_id}",
        ),
    )
    with Session(db_engine) as session:
        user_row = session.get(User, user["id"])
        assert user_row is not None
        session.add(
            PlatformMembership(
                user_id=user["id"],
                display_name="Platform MFA",
                status="active",
                authz_version=1,
            )
        )
        session.commit()
    challenge = _platform_login(
        client,
        "platform-auth@example.com",
        PASSWORD,
    )
    assert challenge.status_code == 202
    challenge_id = challenge.json()["data"]["challenge_id"]
    response = client.post(
        "/api/v1/platform-auth/mfa/verify",
        json={"challenge_id": challenge_id, "code": "000000"},
        headers=ORIGIN,
    )
    assert response.status_code == 401
    rows = _audit_rows(db_engine)
    assert len(rows) == 1
    assert rows[0].target_tenant_id is None
    assert rows[0].action == "auth.mfa_failed"
    assert rows[0].redacted_metadata == {
        "realm": "platform",
        "stage": "mfa",
        "reason": "invalid_code",
    }


def test_login_audit_failure_rolls_back_throttle_increment(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    monkeypatch,
):
    from app.modules.identity.services import authentication

    tenant = make_tenant(code="acme-audit-failure")
    user = make_user(password_hash=sec.hash_password(PASSWORD))
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name="audit-failure-subject",
        status="active",
    )

    def fail(*args, **kwargs):
        del args, kwargs
        raise ServiceError("INTERNAL", "audit failed", status_code=500)

    monkeypatch.setattr(authentication, "record_auth_failure", fail)
    response = _tenant_login(
        client,
        tenant["code"],
        member["login_name"],
        "wrong-password",
    )
    assert response.status_code == 500
    with Session(db_engine) as session:
        assert session.execute(
            select(AuthFailureCounter)
        ).scalar_one_or_none() is None
        assert session.execute(
            select(PlatformAuditLog)
        ).scalar_one_or_none() is None


def test_expired_or_unknown_mfa_challenge_is_audited(
    client,
    db_engine,
):
    response = client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge_id": str(uuid.uuid4()), "code": "000000"},
        headers=ORIGIN,
    )
    assert response.status_code == 409
    rows = _audit_rows(db_engine)
    assert len(rows) == 1
    assert rows[0].action == "auth.mfa_failed"
    assert rows[0].target_tenant_id is None
    assert rows[0].redacted_metadata == {
        "realm": "tenant",
        "stage": "mfa",
        "reason": "CHALLENGE_EXPIRED",
    }


def test_mfa_audit_failure_rolls_back_challenge_attempt(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    mfa_keyring,
    monkeypatch,
):
    from app.modules.identity.services import authentication

    tenant, member, _ = _admin_with_mfa(
        db_engine,
        make_tenant,
        make_user,
        make_membership,
        mfa_keyring,
    )
    challenge = _tenant_login(client, tenant["code"], member["login_name"], PASSWORD)
    challenge_id = challenge.json()["data"]["challenge_id"]

    def fail(*args, **kwargs):
        del args, kwargs
        raise ServiceError("INTERNAL", "audit failed", status_code=500)

    monkeypatch.setattr(authentication, "record_auth_failure", fail)
    response = client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge_id": challenge_id, "code": "000000"},
        headers=ORIGIN,
    )
    assert response.status_code == 500
    with Session(db_engine) as session:
        row = session.execute(select(AuthChallenge)).scalar_one()
        assert row.attempts == 0
