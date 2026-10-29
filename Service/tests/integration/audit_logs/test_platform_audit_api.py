"""F21.01-C P-only platform audit read."""

import uuid
from datetime import UTC, datetime, timedelta

import pyotp
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyring
from app.modules.identity.models import (
    PlatformAuditLog,
    PlatformMemberRole,
    PlatformMembership,
    PlatformRole,
    PlatformRolePermission,
    User,
)

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "platform-audit-password-123"


def _platform_actor(
    client,
    db_engine,
    make_tenant,
    make_user,
    *,
    name: str,
    permissions: tuple[str, ...],
) -> dict:
    tenant = make_tenant()
    secret = pyotp.random_base32()
    user_id = str(uuid.uuid4())
    user = make_user(
        id=user_id,
        email_normalized=f"{name}@platform.example.com",
        password_hash=sec.hash_password(PASSWORD),
        mfa_secret_ref=None,
    )
    with Session(db_engine) as session:
        user_row = session.get(User, user_id)
        assert user_row is not None
        user_row.mfa_secret_ref = SecretKeyring.from_settings(
            Settings(app_env="test")
        ).encrypt(secret, context=f"user-mfa:{user_id}")
        membership = PlatformMembership(
            user_id=user_id,
            display_name=name,
            status="active",
            authz_version=1,
        )
        role = PlatformRole(
            code=f"audit-{uuid.uuid4().hex[:8]}",
            name=name,
            enabled=True,
        )
        session.add_all([membership, role])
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
        "tenant": tenant,
        "membership_id": membership_id,
        "email": user["email_normalized"],
    }


def _audit_row(
    db_engine,
    *,
    action: str,
    target_tenant_id: str | None,
    offset_seconds: int,
    metadata: dict,
) -> str:
    row_id = str(uuid.uuid4())
    created_at = datetime(2026, 10, 29, 0, 0, tzinfo=UTC).replace(
        tzinfo=None
    ) + timedelta(seconds=offset_seconds)
    with Session(db_engine) as session:
        session.add(
            PlatformAuditLog(
                id=row_id,
                created_at=created_at,
                actor_id=None,
                actor_type="system",
                action=action,
                target_tenant_id=target_tenant_id,
                resource_type="auth",
                resource_id=None,
                result="failure",
                trace_id=str(uuid.uuid4()),
                redacted_metadata=metadata,
            )
        )
        session.commit()
    return row_id


def test_platform_audit_list_filters_cursor_and_sanitizes(
    client,
    db_engine,
    make_tenant,
    make_user,
):
    actor = _platform_actor(
        client,
        db_engine,
        make_tenant,
        make_user,
        name="audit-reader",
        permissions=("platform.audit.read",),
    )
    target = actor["tenant"]
    first = _audit_row(
        db_engine,
        action="auth.login_failed",
        target_tenant_id=target["id"],
        offset_seconds=1,
        metadata={
            "realm": "tenant",
            "stage": "password",
            "reason": "invalid_password",
            "password": "must-not-leak",
            "username": "must-not-leak",
            "email": "must-not-leak",
            "totp": "must-not-leak",
            "csrf": "must-not-leak",
            "identity_hash": "must-not-leak",
        },
    )
    _audit_row(
        db_engine,
        action="auth.login_failed",
        target_tenant_id=target["id"],
        offset_seconds=2,
        metadata={
            "realm": "tenant",
            "stage": "password",
            "reason": "tenant_not_found",
        },
    )
    _audit_row(
        db_engine,
        action="auth.mfa_failed",
        target_tenant_id=None,
        offset_seconds=3,
        metadata={
            "realm": "platform",
            "stage": "mfa",
            "reason": "invalid_code",
        },
    )

    page1 = client.get(
        "/api/v1/platform-audit-logs",
        params={
            "action": "auth.login_failed",
            "target_tenant_id": target["id"],
            "result": "failure",
            "limit": 1,
        },
    )
    assert page1.status_code == 200, page1.text
    assert page1.headers["cache-control"] == "private, no-store"
    body = page1.json()
    assert len(body["data"]) == 1
    assert body["data"][0]["id"] != first
    assert body["data"][0]["redacted_metadata"] == {
        "realm": "tenant",
        "stage": "password",
        "reason": "tenant_not_found",
    }
    cursor = body["page"]["next_cursor"]
    assert cursor

    page2 = client.get(
        "/api/v1/platform-audit-logs",
        params={
            "action": "auth.login_failed",
            "target_tenant_id": target["id"],
            "result": "failure",
            "limit": 1,
            "cursor": cursor,
        },
    )
    assert page2.status_code == 200, page2.text
    second = page2.json()
    assert len(second["data"]) == 1
    assert second["data"][0]["id"] == first
    assert second["data"][0]["redacted_metadata"] == {
        "realm": "tenant",
        "stage": "password",
        "reason": "invalid_password",
    }
    assert second["page"]["next_cursor"] is None


def test_platform_audit_requires_p_permission_and_p_cookie(
    client,
    db_engine,
    make_tenant,
    make_user,
):
    without = client.get("/api/v1/platform-audit-logs")
    assert without.status_code == 401

    _platform_actor(
        client,
        db_engine,
        make_tenant,
        make_user,
        name="audit-denied",
        permissions=(),
    )
    denied = client.get("/api/v1/platform-audit-logs")
    assert denied.status_code == 403


def test_platform_audit_rejects_m_s_and_k_audiences(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
):
    tenant = make_tenant()
    user = make_user(password_hash=sec.hash_password(PASSWORD))
    make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name="platform-audit-m",
        status="active",
    )
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "platform-audit-m",
            "password": PASSWORD,
        },
        headers=ORIGIN,
    )
    assert login.status_code == 200, login.text
    assert client.get("/api/v1/platform-audit-logs").status_code == 401

    client.cookies.clear()
    client.cookies.set("wa_support_session", "not-a-support-session")
    assert client.get("/api/v1/platform-audit-logs").status_code == 401

    client.cookies.clear()
    denied_key = client.get(
        "/api/v1/platform-audit-logs",
        headers={"Authorization": "Bearer not-a-platform-key"},
    )
    assert denied_key.status_code == 401


def test_platform_audit_cursor_rejects_filter_change(
    client,
    db_engine,
    make_tenant,
    make_user,
):
    _platform_actor(
        client,
        db_engine,
        make_tenant,
        make_user,
        name="audit-cursor",
        permissions=("platform.audit.read",),
    )
    for offset, action in enumerate(
        ("auth.login_failed", "auth.mfa_failed"),
        start=1,
    ):
        _audit_row(
            db_engine,
            action=action,
            target_tenant_id=None,
            offset_seconds=offset,
            metadata={"realm": "platform", "stage": "mfa", "reason": action},
        )
    page = client.get(
        "/api/v1/platform-audit-logs",
        params={"limit": 1},
    ).json()
    cursor = page["page"]["next_cursor"]
    changed = client.get(
        "/api/v1/platform-audit-logs",
        params={"limit": 1, "result": "failure", "cursor": cursor},
    )
    assert changed.status_code == 400
