"""Notification worker lifecycle, retry and unknown-result behavior."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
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
        session.commit()
    return tenant["id"], row["id"]


def test_worker_accepts_delivery_and_records_attempt(
    db_engine,
    clean_tables,
    make_tenant,
):
    tenant_id, delivery_id = _delivery(db_engine, make_tenant)
    provider = FakeProvider(
        ProviderResult("accepted", "capture-final", None, False)
    )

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
    provider = FakeProvider(
        ProviderResult("failed", None, "SMTP_UNAVAILABLE", True)
    )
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
    provider = FakeProvider(
        ProviderResult("unknown", None, "SMTP_RESULT_UNKNOWN", False)
    )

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
        delivery.payload_expires_at = (
            datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
        )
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
