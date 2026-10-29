"""F21.01-C tenant/platform login failure audit."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.identity import security as sec
from app.modules.identity.models import PlatformAuditLog, PlatformMembership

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
