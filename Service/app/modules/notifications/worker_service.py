"""Leased notification worker with bounded retry and no unknown resend."""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import or_, select

from app import db
from app.core.config import Settings
from app.modules.identity.models import Tenant
from app.modules.identity.services.common import now
from app.modules.notifications.models import (
    NotificationAttempt,
    NotificationDelivery,
)
from app.modules.notifications.provider import (
    EmailProvider,
    ProviderResult,
    get_email_provider,
)
from app.modules.notifications.secrets import (
    NotificationSecretError,
    NotificationSecretStore,
)
from app.modules.notifications.service import capability_available
from app.modules.notifications.templates import render_notification


def run_once(
    *,
    limit: int = 100,
    settings: Settings | None = None,
    provider: EmailProvider | None = None,
) -> int:
    selected = settings or Settings()
    selected_provider = provider or get_email_provider(selected)
    limit = max(1, min(limit, 100))
    processed = _recover_expired_processing(limit=limit)
    processed += _expire_payloads(selected)
    claimed = _claim(limit=limit, settings=selected)
    for delivery_id, tenant_id, lease_generation, attempt_no in claimed:
        result = _send(
            tenant_id=tenant_id,
            delivery_id=delivery_id,
            lease_generation=lease_generation,
            settings=selected,
            provider=selected_provider,
        )
        _record_result(
            tenant_id=tenant_id,
            delivery_id=delivery_id,
            lease_generation=lease_generation,
            attempt_no=attempt_no,
            result=result,
            settings=selected,
        )
        processed += 1
    return processed


def _claim(
    *,
    limit: int,
    settings: Settings,
) -> list[tuple[str, str, int, int]]:
    current = now()
    with db.session() as session:
        rows = list(
            session.execute(
                select(NotificationDelivery)
                .where(
                    NotificationDelivery.channel == "email",
                    NotificationDelivery.status.in_(("pending", "retrying")),
                    NotificationDelivery.next_attempt_at <= current,
                    NotificationDelivery.payload_expires_at > current,
                    NotificationDelivery.payload_ciphertext.is_not(None),
                    or_(
                        NotificationDelivery.lease_until.is_(None),
                        NotificationDelivery.lease_until < current,
                    ),
                )
                .order_by(
                    NotificationDelivery.next_attempt_at,
                    NotificationDelivery.id,
                )
                .limit(limit)
                .with_for_update(skip_locked=True)
            ).scalars()
        )
        claimed: list[tuple[str, str, int, int]] = []
        for row in rows:
            row.status = "processing"
            row.attempt_count += 1
            row.lease_generation += 1
            row.lease_until = current + timedelta(seconds=settings.notification_lease_seconds)
            row.next_attempt_at = None
            row.updated_at = current
            row.version += 1
            claimed.append(
                (
                    row.id,
                    row.tenant_id,
                    row.lease_generation,
                    row.attempt_count,
                )
            )
        session.commit()
        return claimed


def _send(
    *,
    tenant_id: str,
    delivery_id: str,
    lease_generation: int,
    settings: Settings,
    provider: EmailProvider,
) -> ProviderResult:
    with db.session() as session:
        row = session.get(NotificationDelivery, (tenant_id, delivery_id))
        if row is None or not row.payload_ciphertext:
            return ProviderResult(
                "failed",
                None,
                "PAYLOAD_UNAVAILABLE",
                False,
            )
        # 批量领取后逐封发送前仍须持有当前租约，防止排队耗时越过租期后发送。
        if (
            row.status != "processing"
            or row.lease_generation != lease_generation
            or row.lease_until is None
            or row.lease_until <= now()
        ):
            return ProviderResult("unknown", None, "NOTIFICATION_LEASE_LOST", False)
        tenant = session.get(Tenant, tenant_id)
        if (
            tenant is None
            or tenant.status != "active"
            or (tenant.expires_at is not None and tenant.expires_at <= now())
        ):
            return ProviderResult("failed", None, "TENANT_UNAVAILABLE", False)
        if row.payload_expires_at <= now():
            return ProviderResult("failed", None, "PAYLOAD_EXPIRED", False)
        ciphertext = row.payload_ciphertext
        kind = row.kind
        try:
            payload = NotificationSecretStore.from_settings(settings).decrypt(
                ciphertext,
                tenant_id=tenant_id,
                delivery_id=delivery_id,
            )
            # 一次性邀请或重置链接消费后失去投递资格；不能把旧链接再次发给收件人。
            if not capability_available(session, tenant_id=tenant_id, kind=kind, payload=payload):
                return ProviderResult("failed", None, "CAPABILITY_UNAVAILABLE", False)
            message = render_notification(
                kind,
                {key: str(value) for key, value in payload.items()},
                settings.public_app_base_url,
            )
        except (NotificationSecretError, ValueError):
            return ProviderResult(
                "failed",
                None,
                "PAYLOAD_INVALID",
                False,
            )
    try:
        return provider.send(message)
    except Exception:
        # Once a provider call starts, a generic exception may follow remote
        # acceptance. Treat it as unknown so neither automatic nor manual retry
        # can duplicate a possible send.
        return ProviderResult(
            "unknown",
            None,
            "PROVIDER_RESULT_UNKNOWN",
            False,
        )


def _record_result(
    *,
    tenant_id: str,
    delivery_id: str,
    lease_generation: int,
    attempt_no: int,
    result: ProviderResult,
    settings: Settings,
) -> None:
    current = now()
    with db.session() as session:
        row = session.execute(
            select(NotificationDelivery)
            .where(
                NotificationDelivery.tenant_id == tenant_id,
                NotificationDelivery.id == delivery_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None or row.status != "processing" or row.lease_generation != lease_generation:
            return
        # 提交后租约丢失时无法证明是否已发送，结果固定为 unknown，禁止自动重放。
        if row.lease_until is None or row.lease_until <= current:
            result = ProviderResult("unknown", None, "NOTIFICATION_LEASE_LOST", False)
        session.add(
            NotificationAttempt(
                tenant_id=tenant_id,
                notification_id=delivery_id,
                attempt_no=attempt_no,
                outcome=result.outcome,
                provider_id=result.provider_id,
                error_code=result.error_code,
                trace_id=str(uuid4()),
                created_at=current,
            )
        )
        row.provider_id = result.provider_id
        row.last_error_code = result.error_code
        row.lease_until = None
        row.updated_at = current
        row.version += 1
        if result.outcome == "accepted":
            row.status = "accepted"
            row.payload_ciphertext = None
            row.retryable = False
        elif result.outcome == "unknown":
            row.status = "unknown"
            row.payload_ciphertext = None
            row.next_attempt_at = None
            row.retryable = False
        elif result.retryable and row.attempt_count < settings.notification_max_attempts:
            row.status = "retrying"
            row.retryable = True
            delay = settings.notification_retry_delay_seconds * (2 ** max(row.attempt_count - 1, 0))
            row.next_attempt_at = current + timedelta(seconds=delay)
        else:
            row.status = "failed"
            row.next_attempt_at = None
            row.retryable = result.retryable
            if not result.retryable:
                row.payload_ciphertext = None
        session.commit()


def _expire_payloads(settings: Settings) -> int:
    del settings
    current = now()
    with db.session() as session:
        rows = list(
            session.execute(
                select(NotificationDelivery)
                .where(
                    NotificationDelivery.payload_expires_at <= current,
                    NotificationDelivery.payload_ciphertext.is_not(None),
                )
                .limit(100)
                .with_for_update(skip_locked=True)
            ).scalars()
        )
        for row in rows:
            row.payload_ciphertext = None
            row.updated_at = current
            row.version += 1
            if row.status in {"pending", "retrying"}:
                row.status = "failed"
                row.retryable = False
                row.next_attempt_at = None
                row.last_error_code = "PAYLOAD_EXPIRED"
        session.commit()
        return len(rows)


def _recover_expired_processing(*, limit: int) -> int:
    current = now()
    with db.session() as session:
        rows = list(
            session.scalars(
                select(NotificationDelivery)
                .where(
                    NotificationDelivery.status == "processing",
                    or_(
                        NotificationDelivery.lease_until <= current,
                        NotificationDelivery.lease_until.is_(None),
                    ),
                )
                .order_by(NotificationDelivery.id)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        )
        for row in rows:
            # worker 中断前可能已提交邮件，恢复只记录未知事实，绝不重新领取发送。
            session.add(
                NotificationAttempt(
                    tenant_id=row.tenant_id,
                    notification_id=row.id,
                    attempt_no=row.attempt_count,
                    outcome="unknown",
                    provider_id=None,
                    error_code="NOTIFICATION_LEASE_LOST",
                    trace_id=str(uuid4()),
                    created_at=current,
                )
            )
            row.status = "unknown"
            row.retryable = False
            row.payload_ciphertext = None
            row.lease_until = None
            row.next_attempt_at = None
            row.last_error_code = "NOTIFICATION_LEASE_LOST"
            row.version += 1
            row.updated_at = current
        session.commit()
        return len(rows)
