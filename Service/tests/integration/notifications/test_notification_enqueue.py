"""Transactional notification enqueue behavior."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.identity import security as sec
from app.modules.identity.models import (
    JobRun,
    MemberInvitation,
    PasswordResetToken,
)
from app.modules.identity.services import invitations, password_reset
from app.modules.notifications.models import NotificationDelivery
from app.modules.notifications.secrets import NotificationSecretStore
from app.modules.notifications.service import enqueue_notification, mask_email


def test_enqueue_encrypts_recipient_and_capability_payload(
    db_engine,
    clean_tables,
    make_tenant,
):
    tenant = make_tenant(code="acme-notify-enqueue")
    expires_at = datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1)
    settings = Settings(
        app_env="test",
        secret_key="notification-enqueue-test-secret",
    )

    with Session(db_engine) as session:
        delivery = enqueue_notification(
            session,
            tenant_id=tenant["id"],
            kind="member_invitation",
            recipient="member@example.com",
            payload={
                "recipient": "member@example.com",
                "token": "invite-secret-token",
                "login_name": "new-member",
            },
            expires_at=expires_at,
            settings=settings,
        )
        session.commit()

    with Session(db_engine) as session:
        stored = session.get(NotificationDelivery, (tenant["id"], delivery["id"]))
        assert stored is not None
        assert stored.recipient_masked == "m***@example.com"
        assert stored.payload_ciphertext
        assert "member@example.com" not in stored.payload_ciphertext
        assert "invite-secret-token" not in stored.payload_ciphertext
        assert stored.status == "pending"
        assert stored.attempt_count == 0
        assert stored.retryable is False
        assert NotificationSecretStore.from_settings(settings).decrypt(
            stored.payload_ciphertext,
            tenant_id=tenant["id"],
            delivery_id=stored.id,
        ) == {
            "recipient": "member@example.com",
            "token": "invite-secret-token",
            "login_name": "new-member",
        }


def test_mask_email_keeps_only_first_character_and_domain():
    assert mask_email("alice@example.com") == "a***@example.com"
    assert mask_email("a@example.com") == "a***@example.com"


def test_invitation_enqueues_encrypted_capability_with_job(
    db_engine,
    clean_tables,
    make_tenant,
    make_user,
    make_membership,
    monkeypatch,
):
    monkeypatch.setenv("SECRET_KEY", "notification-invite-enqueue-secret")
    tenant = make_tenant(code="acme-notify-invite")
    user = make_user(password_hash=sec.hash_password("password"))
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name="invite-actor",
        status="active",
    )

    result = invitations.create_invitation(
        tenant["id"],
        actor_id=member["id"],
        email="invitee@example.com",
        login_name="invitee",
        organization_id=None,
        role_ids=[],
    )

    with Session(db_engine) as session:
        delivery = session.execute(
            select(NotificationDelivery)
        ).scalar_one()
        assert delivery.kind == "member_invitation"
        assert delivery.recipient_masked == "i***@example.com"
        assert result["job"]["status"] == "succeeded"
        assert len(list(session.execute(select(JobRun)).scalars())) == 1
        payload = NotificationSecretStore(
            "notification-invite-enqueue-secret"
        ).decrypt(
            delivery.payload_ciphertext or "",
            tenant_id=tenant["id"],
            delivery_id=delivery.id,
        )
        assert payload["recipient"] == "invitee@example.com"
        assert payload["token"] == result["invitation_token"]


def test_invitation_rolls_back_if_notification_enqueue_fails(
    db_engine,
    clean_tables,
    make_tenant,
    make_user,
    make_membership,
    monkeypatch,
):
    tenant = make_tenant(code="acme-notify-invite-rollback")
    user = make_user(password_hash=sec.hash_password("password"))
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name="invite-rollback",
        status="active",
    )

    def fail(*_args, **_kwargs):
        raise RuntimeError("enqueue failed")

    monkeypatch.setattr(invitations, "enqueue_notification", fail)
    with pytest.raises(RuntimeError):
        invitations.create_invitation(
            tenant["id"],
            actor_id=member["id"],
            email="invitee@example.com",
            login_name="invitee",
            organization_id=None,
            role_ids=[],
        )
    with Session(db_engine) as session:
        assert session.execute(
            select(MemberInvitation)
        ).scalar_one_or_none() is None
        assert session.execute(select(JobRun)).scalar_one_or_none() is None
        assert session.execute(
            select(NotificationDelivery)
        ).scalar_one_or_none() is None


def test_password_reset_enqueues_notification_and_no_fake_success_job(
    db_engine,
    clean_tables,
    make_tenant,
    make_user,
    make_membership,
    monkeypatch,
):
    monkeypatch.setenv("SECRET_KEY", "notification-reset-enqueue-secret")
    tenant = make_tenant(code="acme-notify-reset")
    user = make_user(password_hash=sec.hash_password("password"))
    make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name="reset-subject",
        status="active",
    )

    password_reset.request_reset(tenant["code"], user["email_normalized"])

    with Session(db_engine) as session:
        delivery = session.execute(
            select(NotificationDelivery)
        ).scalar_one()
        assert delivery.kind == "password_reset"
        assert session.execute(
            select(JobRun).where(JobRun.kind == "password_reset_notice")
        ).scalar_one_or_none() is None
        reset = session.execute(select(PasswordResetToken)).scalar_one()
        payload = NotificationSecretStore(
            "notification-reset-enqueue-secret"
        ).decrypt(
            delivery.payload_ciphertext or "",
            tenant_id=tenant["id"],
            delivery_id=delivery.id,
        )
        assert payload["tenant_code"] == tenant["code"]
        assert sec.token_hash(payload["token"]) == reset.token_hash


def test_password_reset_rolls_back_token_if_notification_enqueue_fails(
    db_engine,
    clean_tables,
    make_tenant,
    make_user,
    make_membership,
    monkeypatch,
):
    tenant = make_tenant(code="acme-notify-reset-rollback")
    user = make_user(password_hash=sec.hash_password("password"))
    make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name="reset-rollback",
        status="active",
    )

    def fail(*_args, **_kwargs):
        raise RuntimeError("enqueue failed")

    monkeypatch.setattr(password_reset, "enqueue_notification", fail)
    with pytest.raises(RuntimeError):
        password_reset.request_reset(tenant["code"], user["email_normalized"])
    with Session(db_engine) as session:
        assert session.execute(
            select(PasswordResetToken)
        ).scalar_one_or_none() is None
        assert session.execute(
            select(NotificationDelivery)
        ).scalar_one_or_none() is None
