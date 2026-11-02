"""Notification enqueue, read and controlled retry services."""

import hashlib
import json
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.core.errors import RESOURCE_NOT_FOUND, STATE_CONFLICT, VERSION_CONFLICT
from app.modules.audit_logs.service import (
    _decode_cursor,
    _encode_cursor,
    _invalid,
    _normalize_time,
    _validation,
)
from app.modules.developer.models import IdempotencyRecord
from app.modules.identity import audit
from app.modules.identity.models import MemberInvitation, PasswordResetToken
from app.modules.identity.security import token_hash
from app.modules.identity.services.common import ServiceError, now
from app.modules.notifications.models import NotificationAttempt, NotificationDelivery
from app.modules.notifications.secrets import NotificationSecretError, NotificationSecretStore

_RETRY_OPERATION = "notification.retry"
_IDEMPOTENCY_TTL = timedelta(hours=24)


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


def list_notifications(
    tenant_id: str,
    *,
    kind: str | None,
    channel: str | None,
    status: str | None,
    from_at: datetime | None,
    to_at: datetime | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    normalized_from = _normalize_time(from_at, "from")
    normalized_to = _normalize_time(to_at, "to")
    if (
        normalized_from is not None
        and normalized_to is not None
        and normalized_from > normalized_to
    ):
        raise _validation("from 不能晚于 to")
    conditions = [NotificationDelivery.tenant_id == tenant_id]
    if kind is not None:
        conditions.append(NotificationDelivery.kind == kind)
    if channel is not None:
        conditions.append(NotificationDelivery.channel == channel)
    if status is not None:
        conditions.append(NotificationDelivery.status == status)
    if normalized_from is not None:
        conditions.append(NotificationDelivery.created_at >= normalized_from)
    if normalized_to is not None:
        conditions.append(NotificationDelivery.created_at <= normalized_to)
    fingerprint = hashlib.sha256(
        json.dumps(
            {
                "tenant": tenant_id,
                "kind": kind,
                "channel": channel,
                "status": status,
                "from": (normalized_from.isoformat() if normalized_from is not None else None),
                "to": normalized_to.isoformat() if normalized_to is not None else None,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    with db.session() as session:
        if cursor is not None:
            anchor_time, anchor_id, cursor_filters = _decode_cursor(cursor)
            if cursor_filters != fingerprint:
                raise _invalid("cursor 无效或已失效", status_code=400)
            anchor = session.execute(
                select(NotificationDelivery.id).where(
                    *conditions,
                    NotificationDelivery.id == anchor_id,
                    NotificationDelivery.created_at == anchor_time,
                )
            ).scalar_one_or_none()
            if anchor is None:
                raise _invalid("cursor 无效或已失效", status_code=400)
            conditions.append(
                or_(
                    NotificationDelivery.created_at < anchor_time,
                    and_(
                        NotificationDelivery.created_at == anchor_time,
                        NotificationDelivery.id < anchor_id,
                    ),
                )
            )
        rows = list(
            session.execute(
                select(NotificationDelivery)
                .where(*conditions)
                .order_by(
                    NotificationDelivery.created_at.desc(),
                    NotificationDelivery.id.desc(),
                )
                .limit(limit + 1)
            ).scalars()
        )
        page = rows[:limit]
        next_cursor = (
            _encode_cursor(
                created_at=page[-1].created_at,
                anchor_id=page[-1].id,
                fingerprint=fingerprint,
            )
            if len(rows) > limit and page
            else None
        )
        return [_view(session, row) for row in page], next_cursor


def get_notification(tenant_id: str, notification_id: str) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(NotificationDelivery).where(
                NotificationDelivery.tenant_id == tenant_id,
                NotificationDelivery.id == notification_id,
            )
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(
                RESOURCE_NOT_FOUND,
                "通知记录不存在",
                status_code=404,
            )
        return _view(session, row)



def capability_available(
    session: Session, *, tenant_id: str, kind: str, payload: dict[str, Any],
) -> bool:
    token = payload.get("token")
    if not isinstance(token, str) or not token:
        return False
    if kind == "member_invitation":
        return session.scalar(select(MemberInvitation.id).where(
            MemberInvitation.tenant_id == tenant_id,
            MemberInvitation.token_hash == token_hash(token),
            MemberInvitation.consumed_at.is_(None),
            MemberInvitation.expires_at > now(),
        )) is not None
    if kind == "password_reset":
        return session.scalar(select(PasswordResetToken.id).where(
            PasswordResetToken.token_hash == token_hash(token),
            PasswordResetToken.consumed_at.is_(None),
            PasswordResetToken.expires_at > now(),
        )) is not None
    return False


def _retry_record(session, tenant_id, actor_id, key, *, current=False):
    query = select(IdempotencyRecord).where(
        IdempotencyRecord.tenant_id == tenant_id,
        IdempotencyRecord.actor_type == "member",
        IdempotencyRecord.actor_id == actor_id,
        IdempotencyRecord.operation == _RETRY_OPERATION,
        IdempotencyRecord.key == key,
    )
    return session.scalar(query.with_for_update() if current else query)


def _retry_replay(session, existing, request_hash):
    if existing is None:
        return None
    if existing.expires_at <= now():
        session.delete(existing)
        session.flush()
        return None
    if existing.request_hash != request_hash:
        raise ServiceError(STATE_CONFLICT, "Idempotency-Key 已用于不同的重试请求", status_code=409)
    row = session.get(NotificationDelivery, (existing.tenant_id, existing.resource_id))
    if row is None:
        raise ServiceError(STATE_CONFLICT, "重试幂等结果已失效", status_code=409)
    return _view(session, row)


def retry_notification(
    tenant_id: str,
    notification_id: str,
    *,
    actor_id: str,
    expected_version: int,
    idempotency_key: str,
    settings: Settings | None = None,
) -> dict[str, Any]:
    try:
        return _retry_notification(
            tenant_id,
            notification_id,
            actor_id=actor_id,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
            settings=settings,
        )
    except IntegrityError as exc:
        # 并发请求复用同 key 时，失败事务包含状态和审计的写入全部回滚。
        with db.session() as session:
            record = _retry_record(session, tenant_id, actor_id, idempotency_key)
            if record is not None and record.expires_at > now():
                intent = hashlib.sha256(
                    json.dumps(
                        {"notification_id": notification_id, "version": expected_version},
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode()
                ).hexdigest()
                replay = _retry_replay(session, record, intent)
                if replay is not None:
                    return replay
        raise ServiceError(STATE_CONFLICT, "通知重试发生并发冲突", status_code=409) from exc


def _retry_notification(
    tenant_id: str,
    notification_id: str,
    *,
    actor_id: str,
    expected_version: int,
    idempotency_key: str,
    settings: Settings | None = None,
) -> dict[str, Any]:
    request_hash = hashlib.sha256(
        json.dumps(
            {
                "notification_id": notification_id,
                "version": expected_version,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    with db.session() as session:
        existing = _retry_record(session, tenant_id, actor_id, idempotency_key)
        replay = _retry_replay(session, existing, request_hash)
        if replay is not None:
            return replay

        row = session.execute(
            select(NotificationDelivery)
            .where(
                NotificationDelivery.tenant_id == tenant_id,
                NotificationDelivery.id == notification_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(
                RESOURCE_NOT_FOUND,
                "通知记录不存在",
                status_code=404,
            )
        # 等待同一通知行锁后读取最新幂等事实，两个同 key 请求都返回首次结果。
        existing = _retry_record(session, tenant_id, actor_id, idempotency_key, current=True)
        replay = _retry_replay(session, existing, request_hash)
        if replay is not None:
            return replay
        if row.version != expected_version:
            raise ServiceError(
                VERSION_CONFLICT,
                "通知记录版本已变化",
                status_code=409,
            )
        if (
            row.status != "failed"
            or not row.retryable
            or not row.payload_ciphertext
            or row.payload_expires_at <= now()
        ):
            raise ServiceError(
                STATE_CONFLICT,
                "通知当前不可重试",
                status_code=409,
            )
        # 手动重试不能重新排队已消费或失效的邀请/重置链接；载荷始终留在服务端。
        try:
            payload = NotificationSecretStore.from_settings(settings or Settings()).decrypt(
                row.payload_ciphertext, tenant_id=tenant_id, delivery_id=row.id,
            )
        except NotificationSecretError as exc:
            raise ServiceError(STATE_CONFLICT, "通知当前不可重试", status_code=409) from exc
        if not capability_available(session, tenant_id=tenant_id, kind=row.kind, payload=payload):
            raise ServiceError(STATE_CONFLICT, "通知当前不可重试", status_code=409)
        row.status = "pending"
        row.next_attempt_at = now()
        row.lease_until = None
        row.version += 1
        row.updated_at = now()
        audit.record_tenant_audit(
            session,
            tenant_id=tenant_id,
            actor_id=actor_id,
            action="notification.retry",
            resource_type="notification",
            resource_id=notification_id,
            redacted_diff={
                "previous_status": "failed",
                "previous_error_code": row.last_error_code,
                "attempt_count": row.attempt_count,
            },
        )
        session.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                actor_type="member",
                actor_id=actor_id,
                operation=_RETRY_OPERATION,
                key=idempotency_key,
                request_hash=request_hash,
                resource_id=notification_id,
                http_status=202,
                expires_at=now() + _IDEMPOTENCY_TTL,
            )
        )
        session.commit()
        return _view(session, row)


def _view(session: Session, row: NotificationDelivery) -> dict[str, Any]:
    attempts = list(
        session.execute(
            select(NotificationAttempt)
            .where(
                NotificationAttempt.tenant_id == row.tenant_id,
                NotificationAttempt.notification_id == row.id,
            )
            .order_by(
                NotificationAttempt.attempt_no.desc(),
                NotificationAttempt.created_at.desc(),
            )
        ).scalars()
    )
    return {
        "id": row.id,
        "kind": row.kind,
        "channel": row.channel,
        "destination_masked": row.recipient_masked,
        "status": row.status,
        "attempt_count": row.attempt_count,
        "retryable": row.retryable,
        "next_attempt_at": row.next_attempt_at,
        "provider_id": row.provider_id,
        "last_error_code": row.last_error_code,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "version": row.version,
        "attempts": [
            {
                "attempt_no": attempt.attempt_no,
                "outcome": attempt.outcome,
                "provider_id": attempt.provider_id,
                "error_code": attempt.error_code,
                "trace_id": attempt.trace_id,
                "created_at": attempt.created_at,
            }
            for attempt in attempts
        ],
    }
