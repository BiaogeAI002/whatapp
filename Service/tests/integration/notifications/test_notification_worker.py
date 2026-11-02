"""Notification worker lifecycle, retry and unknown-result behavior."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.identity import security as sec
from app.modules.identity.models import MemberInvitation, Tenant
from app.modules.notifications.models import (
    NotificationAttempt,
    NotificationDelivery,
)
from app.modules.notifications.provider import ProviderResult
from app.modules.notifications.service import enqueue_notification
from app.modules.notifications.templates import EmailMessageData
from app.modules.notifications.worker_service import run_once


class FakeProvider:
    def __init__(self, result: ProviderResult | Exception) -> None:
        self.result = result
        self.calls = 0

    def send(self, message: EmailMessageData) -> ProviderResult:
        assert message.recipient == "member@example.com"
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _settings() -> Settings:
    return Settings(
        app_env="test",
        secret_key="notification-worker-test-secret",
        notification_max_attempts=3,
        notification_retry_delay_seconds=1,
        notification_lease_seconds=30,
    )


def _delivery(db_engine, make_tenant, *, suffix: str = "") -> tuple[str, str]:
    tenant = make_tenant(code=f"acme-notify-worker-{suffix or 'base'}")
    with Session(db_engine) as session:
        row = enqueue_notification(
            session,
            tenant_id=tenant["id"],
            kind="member_invitation",
            recipient="member@example.com",
            payload={
                "recipient": "member@example.com",
                "token": f"token-{suffix or 'base'}",
                "login_name": "new-member",
            },
            expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
            settings=_settings(),
        )
        session.add(
            MemberInvitation(
                tenant_id=tenant["id"],
                email="member@example.com",
                login_name="new-member",
                role_ids=[],
                token_hash=sec.token_hash(f"token-{suffix or 'base'}"),
                expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
            )
        )
        session.commit()
    return tenant["id"], row["id"]


def test_worker_accepts_delivery_and_records_attempt(
    db_engine,
    clean_tables,
    make_tenant,
):
    tenant_id, delivery_id = _delivery(db_engine, make_tenant)
    provider = FakeProvider(ProviderResult("accepted", "capture-final", None, False))

    assert run_once(limit=10, settings=_settings(), provider=provider) == 1

    with Session(db_engine) as session:
        delivery = session.get(NotificationDelivery, (tenant_id, delivery_id))
        attempts = list(session.execute(select(NotificationAttempt)).scalars())
        assert delivery is not None
        assert delivery.status == "accepted"
        assert delivery.attempt_count == 1
        assert delivery.payload_ciphertext is None
        assert delivery.provider_id == "capture-final"
        assert delivery.retryable is False
        assert len(attempts) == 1
        assert attempts[0].outcome == "accepted"
        assert attempts[0].attempt_no == 1


def test_worker_retries_retryable_failure_until_attempt_cap(
    db_engine,
    clean_tables,
    make_tenant,
):
    tenant_id, delivery_id = _delivery(db_engine, make_tenant, suffix="retry")
    provider = FakeProvider(ProviderResult("failed", None, "SMTP_UNAVAILABLE", True))
    settings = _settings()

    assert run_once(limit=10, settings=settings, provider=provider) == 1
    with Session(db_engine) as session:
        delivery = session.get(NotificationDelivery, (tenant_id, delivery_id))
        assert delivery is not None
        assert delivery.status == "retrying"
        delivery.next_attempt_at = datetime.now(UTC).replace(tzinfo=None)
        session.commit()
    assert run_once(limit=10, settings=settings, provider=provider) == 1
    with Session(db_engine) as session:
        delivery = session.get(NotificationDelivery, (tenant_id, delivery_id))
        assert delivery is not None
        assert delivery.status == "retrying"
        delivery.next_attempt_at = datetime.now(UTC).replace(tzinfo=None)
        session.commit()
    assert run_once(limit=10, settings=settings, provider=provider) == 1

    with Session(db_engine) as session:
        delivery = session.get(NotificationDelivery, (tenant_id, delivery_id))
        attempts = list(session.execute(select(NotificationAttempt)).scalars())
        assert delivery is not None
        assert delivery.status == "failed"
        assert delivery.attempt_count == 3
        assert delivery.retryable is True
        assert delivery.next_attempt_at is None
        assert len(attempts) == 3


def test_worker_marks_ambiguous_result_unknown_and_never_retries(
    db_engine,
    clean_tables,
    make_tenant,
):
    tenant_id, delivery_id = _delivery(db_engine, make_tenant, suffix="unknown")
    provider = FakeProvider(ProviderResult("unknown", None, "SMTP_RESULT_UNKNOWN", False))

    assert run_once(limit=10, settings=_settings(), provider=provider) == 1
    assert run_once(limit=10, settings=_settings(), provider=provider) == 0

    with Session(db_engine) as session:
        delivery = session.get(NotificationDelivery, (tenant_id, delivery_id))
        assert delivery is not None
        assert delivery.status == "unknown"
        assert delivery.payload_ciphertext is None
        assert delivery.retryable is False
        assert provider.calls == 1


def test_worker_expired_payload_fails_without_calling_provider(
    db_engine,
    clean_tables,
    make_tenant,
):
    tenant_id, delivery_id = _delivery(db_engine, make_tenant, suffix="expired")
    with Session(db_engine) as session:
        delivery = session.get(NotificationDelivery, (tenant_id, delivery_id))
        assert delivery is not None
        delivery.payload_expires_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
        session.commit()
    provider = FakeProvider(ProviderResult("accepted", "unused", None, False))

    assert run_once(limit=10, settings=_settings(), provider=provider) == 1

    with Session(db_engine) as session:
        delivery = session.get(NotificationDelivery, (tenant_id, delivery_id))
        assert delivery is not None
        assert delivery.status == "failed"
        assert delivery.last_error_code == "PAYLOAD_EXPIRED"
        assert delivery.payload_ciphertext is None
        assert provider.calls == 0


def test_worker_recovers_expired_processing_as_unknown_without_resend(
    db_engine,
    clean_tables,
    make_tenant,
):
    tenant_id, delivery_id = _delivery(db_engine, make_tenant, suffix="lost-lease")
    with Session(db_engine) as session:
        row = session.get(NotificationDelivery, (tenant_id, delivery_id))
        row.status = "processing"
        row.attempt_count = 1
        row.lease_generation = 1
        row.lease_until = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
        session.commit()
    provider = FakeProvider(ProviderResult("accepted", "unused", None, False))
    assert run_once(settings=_settings(), provider=provider) == 1
    assert run_once(settings=_settings(), provider=provider) == 0
    with Session(db_engine) as session:
        row = session.get(NotificationDelivery, (tenant_id, delivery_id))
        assert row.status == "unknown"
        assert row.retryable is False
        assert row.payload_ciphertext is None
        attempts = list(session.scalars(select(NotificationAttempt)))
        assert len(attempts) == 1
        assert attempts[0].outcome == "unknown"
    assert provider.calls == 0


def test_worker_refuses_consumed_invitation(db_engine, clean_tables, make_tenant):
    tenant_id, delivery_id = _delivery(db_engine, make_tenant, suffix="consumed")
    with Session(db_engine) as session:
        invite = session.scalar(select(MemberInvitation))
        invite.consumed_at = datetime.now(UTC).replace(tzinfo=None)
        session.commit()
    provider = FakeProvider(ProviderResult("accepted", "unused", None, False))
    run_once(settings=_settings(), provider=provider)
    with Session(db_engine) as session:
        row = session.get(NotificationDelivery, (tenant_id, delivery_id))
        assert row.status == "failed"
        assert row.retryable is False
        assert row.last_error_code == "CAPABILITY_UNAVAILABLE"
    assert provider.calls == 0


def test_worker_refuses_suspended_tenant(db_engine, clean_tables, make_tenant):
    tenant_id, delivery_id = _delivery(db_engine, make_tenant, suffix="suspended")
    with Session(db_engine) as session:
        session.get(Tenant, tenant_id).status = "suspended"
        session.commit()
    provider = FakeProvider(ProviderResult("accepted", "unused", None, False))
    run_once(settings=_settings(), provider=provider)
    with Session(db_engine) as session:
        row = session.get(NotificationDelivery, (tenant_id, delivery_id))
        assert row.status == "failed"
        assert row.last_error_code == "TENANT_UNAVAILABLE"
    assert provider.calls == 0


def test_worker_late_retryable_result_becomes_unknown(db_engine, clean_tables, make_tenant):
    tenant_id, delivery_id = _delivery(db_engine, make_tenant, suffix="late-result")

    class SlowProvider:
        def send(self, message):
            with Session(db_engine) as session:
                row = session.get(NotificationDelivery, (tenant_id, delivery_id))
                row.lease_until = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
                session.commit()
            return ProviderResult("failed", None, "SMTP_UNAVAILABLE", True)

    run_once(settings=_settings(), provider=SlowProvider())
    with Session(db_engine) as session:
        row = session.get(NotificationDelivery, (tenant_id, delivery_id))
        assert row.status == "unknown"
        assert row.retryable is False
        assert row.next_attempt_at is None


def test_worker_checks_expired_lease_before_provider_io(db_engine, clean_tables, make_tenant):
    from app.modules.notifications.worker_service import _claim, _send

    tenant_id, delivery_id = _delivery(db_engine, make_tenant, suffix="presend")
    claimed = _claim(limit=1, settings=_settings())
    assert len(claimed) == 1
    with Session(db_engine) as session:
        session.get(NotificationDelivery, (tenant_id, delivery_id)).lease_until = (
            datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
        )
        session.commit()
    provider = FakeProvider(ProviderResult("accepted", "unused", None, False))
    result = _send(tenant_id=tenant_id, delivery_id=delivery_id,
                   lease_generation=claimed[0][2], settings=_settings(), provider=provider)
    assert result.outcome == "unknown"
    assert provider.calls == 0


def test_worker_delivers_only_live_password_reset_capability(
    db_engine, clean_tables, make_tenant, make_user,
):
    from app.modules.identity.models import PasswordResetToken

    tenant = make_tenant()
    user = make_user()
    with Session(db_engine) as session:
        expiry = datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1)
        session.add(PasswordResetToken(user_id=user["id"],
                    token_hash=sec.token_hash("reset-worker-token"), expires_at=expiry))
        delivery = enqueue_notification(
            session, tenant_id=tenant["id"], kind="password_reset",
            recipient="member@example.com",
            payload={"recipient": "member@example.com", "token": "reset-worker-token",
                     "tenant_code": tenant["code"]},
            expires_at=expiry, settings=_settings(),
        )
        session.commit()
    provider = FakeProvider(ProviderResult("accepted", "reset-accepted", None, False))
    assert run_once(settings=_settings(), provider=provider) == 1
    assert provider.calls == 1
    with Session(db_engine) as session:
        row = session.get(NotificationDelivery, (tenant["id"], delivery["id"]))
        assert row.status == "accepted"
