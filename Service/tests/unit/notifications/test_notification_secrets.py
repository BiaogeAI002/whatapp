"""Notification payload encryption and context binding."""

import pytest

from app.core.config import Settings
from app.modules.notifications.secrets import (
    NotificationSecretError,
    NotificationSecretStore,
)


def _store() -> NotificationSecretStore:
    return NotificationSecretStore.from_settings(
        Settings(
            app_env="test",
            secret_key="notification-secret-store-test-key",
        )
    )


def test_notification_payload_roundtrips_with_delivery_context():
    store = _store()
    payload = {
        "recipient": "member@example.com",
        "token": "invite-token",
        "expires_at": "2026-11-05T00:00:00Z",
    }

    encrypted = store.encrypt(
        payload,
        tenant_id="10000000-0000-4000-8000-000000000001",
        delivery_id="20000000-0000-4000-8000-000000000001",
    )

    assert encrypted.startswith("enc:v1:")
    assert "member@example.com" not in encrypted
    assert store.decrypt(
        encrypted,
        tenant_id="10000000-0000-4000-8000-000000000001",
        delivery_id="20000000-0000-4000-8000-000000000001",
    ) == payload


def test_notification_payload_rejects_wrong_tenant_or_delivery_context():
    store = _store()
    encrypted = store.encrypt(
        {"recipient": "member@example.com", "token": "secret"},
        tenant_id="10000000-0000-4000-8000-000000000001",
        delivery_id="20000000-0000-4000-8000-000000000001",
    )

    with pytest.raises(NotificationSecretError):
        store.decrypt(
            encrypted,
            tenant_id="10000000-0000-4000-8000-000000000002",
            delivery_id="20000000-0000-4000-8000-000000000001",
        )
    with pytest.raises(NotificationSecretError):
        store.decrypt(
            encrypted,
            tenant_id="10000000-0000-4000-8000-000000000001",
            delivery_id="20000000-0000-4000-8000-000000000002",
        )


@pytest.mark.parametrize(
    "envelope",
    [
        "not-an-envelope",
        "enc:v1:bad:bad",
        "enc:v2:AAAA:AAAA",
        "enc:v1:AAAA:not-base64",
    ],
)
def test_notification_payload_rejects_malformed_envelopes(envelope: str):
    with pytest.raises(NotificationSecretError):
        _store().decrypt(
            envelope,
            tenant_id="10000000-0000-4000-8000-000000000001",
            delivery_id="20000000-0000-4000-8000-000000000001",
        )


def test_notification_secret_requires_configured_secret():
    with pytest.raises(NotificationSecretError):
        NotificationSecretStore("")
