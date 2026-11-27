"""Notification read and controlled retry API."""

import uuid
from datetime import UTC, datetime, timedelta

import pyotp
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyring
from app.modules.identity.models import (
    MemberInvitation,
    MemberRole,
    Role,
    RolePermission,
    User,
)
from app.modules.notifications.models import NotificationDelivery
from app.modules.notifications.service import enqueue_notification

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "notification-api-password-123"


def _tenant_actor(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    *,
    permissions: tuple[str, ...],
) -> dict:
    tenant = make_tenant()
    secret = pyotp.random_base32()
    user_id = str(uuid.uuid4())
    make_user(
        id=user_id,
        email_normalized=f"notify-{uuid.uuid4().hex[:8]}@example.com",
        password_hash=sec.hash_password(PASSWORD),
        mfa_secret_ref=None,
    )
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user_id,
        login_name=f"notify-{uuid.uuid4().hex[:8]}",
        status="active",
    )
    with Session(db_engine) as session:
        user_row = session.get(User, user_id)
        assert user_row is not None
        user_row.mfa_secret_ref = SecretKeyring.from_settings(Settings(app_env="test")).encrypt(
            secret, context=f"user-mfa:{user_id}"
        )
        role = Role(
            tenant_id=tenant["id"],
            name=f"notification-{uuid.uuid4().hex[:8]}",
            enabled=True,
        )
        session.add(role)
        session.flush()
        for code in permissions:
            session.add(
                RolePermission(
                    tenant_id=tenant["id"],
                    role_id=role.id,
                    permission_code=code,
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

    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": member["login_name"],
            "password": PASSWORD,
        },
        headers=ORIGIN,
    )
    assert login.status_code == 202, login.text
    verified = client.post(
        "/api/v1/auth/mfa/verify",
        json={
            "challenge_id": login.json()["data"]["challenge_id"],
            "code": pyotp.TOTP(secret).now(),
        },
        headers=ORIGIN,
    )
    assert verified.status_code == 200, verified.text
    csrf = client.get("/api/v1/auth/csrf")
    assert csrf.status_code == 200
    return {
        "tenant": tenant,
        "member_id": member["id"],
        "csrf": csrf.json()["data"]["token"],
    }


def _seed_notification(
    db_engine,
    tenant_id: str,
    *,
    status: str = "failed",
    retryable: bool = True,
) -> str:
    settings = Settings(app_env="test")
    capability_token = uuid.uuid4().hex
    with Session(db_engine) as session:
        delivery = enqueue_notification(
            session,
            tenant_id=tenant_id,
            kind="member_invitation",
            recipient="member@example.com",
            payload={
                "recipient": "member@example.com",
                "token": capability_token,
                "login_name": "new-member",
            },
            expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
            settings=settings,
        )
        session.add(MemberInvitation(
            tenant_id=tenant_id, email="member@example.com", login_name="new-member",
            role_ids=[], token_hash=sec.token_hash(capability_token),
            expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
        ))
        row = session.get(NotificationDelivery, (tenant_id, delivery["id"]))
        assert row is not None
        row.status = status
        row.attempt_count = 1
        row.retryable = retryable
        row.next_attempt_at = None
        row.last_error_code = "SMTP_UNAVAILABLE"
        row.version = 2
        session.commit()
        return row.id


def test_notification_list_detail_and_cursor_are_tenant_scoped(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
):
    actor = _tenant_actor(
        client,
        db_engine,
        make_tenant,
        make_user,
        make_membership,
        permissions=("notifications.read",),
    )
    first = _seed_notification(db_engine, actor["tenant"]["id"])
    second = _seed_notification(db_engine, actor["tenant"]["id"])

    listed = client.get(
        "/api/v1/notification-logs",
        params={"status": "failed", "limit": 1},
    )
    assert listed.status_code == 200, listed.text
    assert listed.headers["cache-control"] == "private, no-store"
    assert len(listed.json()["data"]) == 1
    cursor = listed.json()["page"]["next_cursor"]
    assert cursor
    next_page = client.get(
        "/api/v1/notification-logs",
        params={"status": "failed", "limit": 1, "cursor": cursor},
    )
    assert next_page.status_code == 200
    ids = {
        listed.json()["data"][0]["id"],
        next_page.json()["data"][0]["id"],
    }
    assert ids == {first, second}

    detail = client.get(f"/api/v1/notification-logs/{first}")
    assert detail.status_code == 200
    body = detail.json()["data"]
    assert body["destination_masked"] == "m***@example.com"
    assert "payload" not in body
    assert "token" not in str(body)


def test_notification_retry_requires_cas_permission_idempotency_and_failed_state(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
):
    actor = _tenant_actor(
        client,
        db_engine,
        make_tenant,
        make_user,
        make_membership,
        permissions=("notifications.read", "notifications.retry"),
    )
    delivery_id = _seed_notification(db_engine, actor["tenant"]["id"])
    headers = {
        **ORIGIN,
        "X-CSRF-Token": actor["csrf"],
        "If-Match": '"2"',
        "Idempotency-Key": "notification-retry-key-0001",
    }

    missing_csrf = client.post(
        f"/api/v1/notification-logs/{delivery_id}/retry",
        headers={**headers, "X-CSRF-Token": ""},
    )
    assert missing_csrf.status_code == 403
    retry = client.post(
        f"/api/v1/notification-logs/{delivery_id}/retry",
        headers=headers,
    )
    assert retry.status_code == 202, retry.text
    assert retry.json()["data"]["status"] == "pending"
    replay = client.post(
        f"/api/v1/notification-logs/{delivery_id}/retry",
        headers=headers,
    )
    assert replay.status_code == 202
    assert replay.json()["data"]["version"] == retry.json()["data"]["version"]


def test_notification_permissions_and_unknown_retry_are_denied(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
):
    without_session = client.get("/api/v1/notification-logs")
    assert without_session.status_code == 401
    actor = _tenant_actor(
        client,
        db_engine,
        make_tenant,
        make_user,
        make_membership,
        permissions=("notifications.read",),
    )
    unknown_id = _seed_notification(
        db_engine,
        actor["tenant"]["id"],
        status="unknown",
        retryable=False,
    )
    denied = client.post(
        f"/api/v1/notification-logs/{unknown_id}/retry",
        headers={
            **ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "If-Match": '"2"',
            "Idempotency-Key": "notification-retry-key-0002",
        },
    )
    assert denied.status_code == 403
    with Session(db_engine) as session:
        row = session.get(NotificationDelivery, (actor["tenant"]["id"], unknown_id))
        assert row is not None and row.status == "unknown"


def test_notification_retry_rejects_stale_version_and_unknown_with_permission(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
):
    actor = _tenant_actor(
        client,
        db_engine,
        make_tenant,
        make_user,
        make_membership,
        permissions=("notifications.read", "notifications.retry"),
    )
    failed_id = _seed_notification(db_engine, actor["tenant"]["id"])
    stale = client.post(
        f"/api/v1/notification-logs/{failed_id}/retry",
        headers={
            **ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "If-Match": '"1"',
            "Idempotency-Key": "notification-retry-key-stale",
        },
    )
    assert stale.status_code == 409

    unknown_id = _seed_notification(
        db_engine,
        actor["tenant"]["id"],
        status="unknown",
        retryable=False,
    )
    unknown = client.post(
        f"/api/v1/notification-logs/{unknown_id}/retry",
        headers={
            **ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "If-Match": '"2"',
            "Idempotency-Key": "notification-retry-key-unknown",
        },
    )
    assert unknown.status_code == 409


def test_notification_detail_is_tenant_isolated(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
):
    _tenant_actor(
        client,
        db_engine,
        make_tenant,
        make_user,
        make_membership,
        permissions=("notifications.read",),
    )
    other = make_tenant(code="acme-notification-other")
    other_id = _seed_notification(db_engine, other["id"])

    response = client.get(f"/api/v1/notification-logs/{other_id}")

    assert response.status_code == 404


def test_retry_reuses_expired_idempotency_key_without_integrity_error(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
):
    from sqlalchemy import select

    from app.modules.developer.models import IdempotencyRecord

    actor = _tenant_actor(
        client,
        db_engine,
        make_tenant,
        make_user,
        make_membership,
        permissions=("notifications.read", "notifications.retry"),
    )
    tenant_id = actor["tenant"]["id"]
    delivery_id = _seed_notification(db_engine, tenant_id)
    headers = {
        **ORIGIN,
        "X-CSRF-Token": actor["csrf"],
        "If-Match": '"2"',
        "Idempotency-Key": "notification-expired-retry-01",
    }
    response = client.post(f"/api/v1/notification-logs/{delivery_id}/retry", headers=headers)
    assert response.status_code == 202
    with Session(db_engine) as session:
        record = session.scalar(
            select(IdempotencyRecord).where(IdempotencyRecord.key == headers["Idempotency-Key"])
        )
        record.expires_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
        row = session.get(NotificationDelivery, (tenant_id, delivery_id))
        row.status = "failed"
        row.retryable = True
        row.version += 1
        headers["If-Match"] = f'"{row.version}"'
        session.commit()
    retry = client.post(f"/api/v1/notification-logs/{delivery_id}/retry", headers=headers)
    assert retry.status_code == 202, retry.text


def test_manual_retry_refuses_consumed_capability(
    client, db_engine, make_tenant, make_user, make_membership,
):
    from sqlalchemy import select

    actor = _tenant_actor(
        client, db_engine, make_tenant, make_user, make_membership,
        permissions=("notifications.read", "notifications.retry"),
    )
    notification_id = _seed_notification(db_engine, actor["tenant"]["id"])
    with Session(db_engine) as session:
        invite = session.scalar(select(MemberInvitation))
        invite.consumed_at = datetime.now(UTC).replace(tzinfo=None)
        session.commit()
    response = client.post(
        f"/api/v1/notification-logs/{notification_id}/retry",
        headers={**ORIGIN, "X-CSRF-Token": actor["csrf"], "If-Match": '"2"',
                 "Idempotency-Key": "consumed-capability-retry"},
    )
    assert response.status_code == 409, response.text
    with Session(db_engine) as session:
        row = session.get(NotificationDelivery, (actor["tenant"]["id"], notification_id))
        assert row.status == "failed"
        assert row.version == 2


def test_manual_retry_without_if_match_is_428(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
):
    """POST /notification-logs/{id}/retry 缺 If-Match → 428；带正确版本则不是 428。"""

    actor = _tenant_actor(
        client,
        db_engine,
        make_tenant,
        make_user,
        make_membership,
        permissions=("notifications.read", "notifications.retry"),
    )
    delivery_id = _seed_notification(db_engine, actor["tenant"]["id"])
    headers = {
        **ORIGIN,
        "X-CSRF-Token": actor["csrf"],
        "Idempotency-Key": "notification-428-retry-01",
    }

    missing = client.post(f"/api/v1/notification-logs/{delivery_id}/retry", headers=headers)
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    with_version = client.post(
        f"/api/v1/notification-logs/{delivery_id}/retry",
        headers={**headers, "If-Match": '"2"', "Idempotency-Key": "notification-428-retry-02"},
    )
    assert with_version.status_code != 428, with_version.text
    assert with_version.status_code == 202, with_version.text
