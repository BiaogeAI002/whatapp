"""Queue short-lived encrypted notification deliveries."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.identity.services.common import now
from app.modules.notifications.models import NotificationDelivery
from app.modules.notifications.secrets import NotificationSecretStore


def mask_email(value: str) -> str:
    local, separator, domain = value.strip().partition("@")
    if not separator or not local or not domain:
        raise ValueError("notification recipient is not a valid email")
    return f"{local[0]}***@{domain}"


def enqueue_notification(
    session: Session,
    *,
    tenant_id: str,
    kind: str,
    recipient: str,
    payload: dict[str, Any],
    expires_at: datetime,
    settings: Settings | None = None,
) -> dict[str, Any]:
    selected = settings or Settings()
    delivery_id = str(uuid.uuid4())
    store = NotificationSecretStore.from_settings(selected)
    encrypted = store.encrypt(
        payload,
        tenant_id=tenant_id,
        delivery_id=delivery_id,
    )
    delivery = NotificationDelivery(
        tenant_id=tenant_id,
        id=delivery_id,
        kind=kind,
        channel="email",
        recipient_masked=mask_email(recipient),
        template_key=kind,
        payload_ciphertext=encrypted,
        payload_expires_at=expires_at,
        status="pending",
        attempt_count=0,
        next_attempt_at=now(),
        lease_until=None,
        lease_generation=0,
        provider_id=None,
        last_error_code=None,
        retryable=False,
    )
    session.add(delivery)
    session.flush()
    return {
        "id": delivery.id,
        "tenant_id": delivery.tenant_id,
        "kind": delivery.kind,
        "channel": delivery.channel,
    }
