"""F06.02A Evolution 发送回执耐久化与单调状态合并。"""

import hashlib
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.integrations.providers.base import ProviderEvent
from app.modules.connections.models import BusinessConnection
from app.modules.conversations.message_reconciliation import (
    resolve_message_reservation,
)
from app.modules.conversations.models import (
    DeliveryAttempt,
    Message,
    MessageReceipt,
    MessageReconciliationRecord,
)

_RECEIPT_EVENTS = {"send.message.update", "messages.update"}
_STATUS = {
    "PENDING": "accepted",
    "SERVER_ACK": "accepted",
    "DELIVERY_ACK": "delivered",
    "READ": "read",
    "PLAYED": "read",
    "ERROR": "failed",
    "FAILED": "failed",
    "0": "failed",
    "1": "accepted",
    "2": "accepted",
    "3": "delivered",
    "4": "read",
}
_RANK = {
    "unknown": 0,
    "submitting": 0,
    "queued": 0,
    "failed": 0,
    "accepted": 1,
    "delivered": 2,
    "read": 3,
}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _normalize_status(value: Any) -> str | None:
    if isinstance(value, dict):
        value = value.get("status")
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        value = str(int(value))
    if not isinstance(value, str):
        return None
    return _STATUS.get(value.strip().upper())


def _items(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def _external_id(item: dict[str, Any]) -> str | None:
    key = item.get("key")
    value = (
        key.get("id")
        if isinstance(key, dict)
        else item.get("keyId")
    )
    return value if isinstance(value, str) and value else None


def _correlation_ref(item: dict[str, Any]) -> str | None:
    value = item.get("correlationRef", item.get("correlation_ref"))
    if not isinstance(value, str) or not value:
        return None
    try:
        return str(UUID(value))
    except ValueError:
        return None


def _item_status(item: dict[str, Any]) -> str | None:
    update = item.get("update")
    for value in (
        item.get("status"),
        update.get("status") if isinstance(update, dict) else None,
        item.get("messageStatus"),
    ):
        normalized = _normalize_status(value)
        if normalized is not None:
            return normalized
    return None


def apply_receipt_status(message: Message, status: str) -> bool:
    """按 accepted < delivered < read 单调推进；失败不覆盖已投递事实。"""

    current = message.status or "unknown"
    if status == "failed":
        if _RANK.get(current, 0) >= _RANK["delivered"]:
            return False
    elif _RANK[status] <= _RANK.get(current, 0):
        return False
    message.status = status
    message.error_code = "provider_receipt_failed" if status == "failed" else None
    message.version += 1
    return True


def _finish_submitting_attempt(
    session: Session,
    message: Message,
    *,
    status: str,
    external_message_id: str,
) -> None:
    """可信回执先于 HTTP 结果到达时，封口当前 generation 的发送尝试。"""

    if message.status not in {"accepted", "delivered", "read", "failed"}:
        return
    attempt = session.execute(
        select(DeliveryAttempt)
        .where(
            DeliveryAttempt.tenant_id == message.tenant_id,
            DeliveryAttempt.message_id == message.id,
            DeliveryAttempt.dispatch_generation == message.dispatch_generation,
            DeliveryAttempt.outcome.is_(None),
        )
        .with_for_update()
    ).scalar_one_or_none()
    if attempt is None:
        return
    attempt.outcome = "rejected" if status == "failed" else "accepted"
    attempt.external_id = external_message_id
    attempt.error_code = "provider_receipt_failed" if status == "failed" else None
    attempt.finished_at = _now()
    attempt.version += 1


def _has_manual_failed_reconciliation(session: Session, message: Message) -> bool:
    """人工 failed 是终态，迟到正向回执不能再次结算或翻转消息。"""

    return (
        session.execute(
            select(MessageReconciliationRecord.id)
            .where(
                MessageReconciliationRecord.tenant_id == message.tenant_id,
                MessageReconciliationRecord.message_id == message.id,
                MessageReconciliationRecord.target_status == "failed",
            )
            # 必须使用当前读：webhook 的 REPEATABLE READ 快照可能早于人工
            # failed 事务提交；锁定读才能看到已提交的终态记录。
            .with_for_update()
        ).scalar_one_or_none()
        is not None
    )


def _resolve_bound_receipt(
    session: Session,
    message: Message,
    *,
    status: str,
    external_message_id: str,
) -> None:
    # 回执仍已持久化为审计事实，但人工 failed 后不得把消息翻回
    # accepted/delivered/read，也不得把已释放的预留再消费。
    if _has_manual_failed_reconciliation(session, message):
        return
    apply_receipt_status(message, status)
    _finish_submitting_attempt(
        session,
        message,
        status=status,
        external_message_id=external_message_id,
    )
    if message.status in {"accepted", "delivered", "read"}:
        resolve_message_reservation(
            session,
            tenant_id=message.tenant_id,
            message_id=message.id,
            target="consumed",
        )
    elif message.status == "failed":
        resolve_message_reservation(
            session,
            tenant_id=message.tenant_id,
            message_id=message.id,
            target="released",
        )


def _message_for_receipt(
    session: Session,
    *,
    tenant_id: str,
    connection_id: str,
    external_message_id: str,
    correlation_ref: str | None,
) -> Message | None:
    message = session.execute(
        select(Message)
        .where(
            Message.tenant_id == tenant_id,
            Message.connection_id == connection_id,
            Message.external_message_id == external_message_id,
            Message.direction == "outbound",
        )
        .with_for_update()
    ).scalar_one_or_none()
    if message is not None or correlation_ref is None:
        return message

    # Correlation only reconciles outbound work already claimed by a worker.
    candidates = list(
        session.execute(
            select(Message)
            .where(
                Message.tenant_id == tenant_id,
                Message.connection_id == connection_id,
                Message.direction == "outbound",
                Message.client_message_id == correlation_ref,
                Message.status.in_(("submitting", "unknown")),
            )
            .limit(2)
            .with_for_update()
        ).scalars()
    )
    return candidates[0] if len(candidates) == 1 else None


def match_unmatched_receipts(
    session: Session,
    *,
    tenant_id: str,
    connection_id: str,
    external_message_id: str,
) -> None:
    """发送响应拿到外部 ID 后补关联更早到达的回执。"""

    message = session.execute(
        select(Message)
        .where(
            Message.tenant_id == tenant_id,
            Message.connection_id == connection_id,
            Message.external_message_id == external_message_id,
            Message.direction == "outbound",
        )
        .with_for_update()
    ).scalar_one_or_none()
    if message is None:
        return
    receipts = list(
        session.execute(
            select(MessageReceipt)
            .where(
                MessageReceipt.tenant_id == tenant_id,
                MessageReceipt.connection_id == connection_id,
                MessageReceipt.external_message_id == external_message_id,
                MessageReceipt.message_id.is_(None),
            )
            .order_by(MessageReceipt.occurred_at, MessageReceipt.id)
            .with_for_update()
        ).scalars()
    )
    for receipt in receipts:
        receipt.message_id = message.id
        receipt.matched_at = _now()
        receipt.version += 1
        _resolve_bound_receipt(
            session,
            message,
            status=receipt.status,
            external_message_id=external_message_id,
        )


def ingest_message_receipt(
    session: Session,
    tenant_id: str,
    connection: BusinessConnection,
    event: ProviderEvent,
) -> bool:
    """保存一条发送回执；早到事件允许暂不绑定消息。"""

    normalized_event = event.event.lower().replace("_", ".")
    if normalized_event not in _RECEIPT_EVENTS:
        return False
    inserted = False
    for item in _items(event.payload.get("data")):
        external_message_id = _external_id(item)
        status = _item_status(item)
        if external_message_id is None or status is None:
            continue
        provider_event_id = hashlib.sha256(
            (
                f"{event.event}|{event.instance}|"
                f"{event.provider_event_at.isoformat()}|"
                f"{external_message_id}|{status}"
            ).encode()
        ).hexdigest()
        existing = session.execute(
            select(MessageReceipt.id).where(
                MessageReceipt.tenant_id == tenant_id,
                MessageReceipt.connection_id == connection.id,
                MessageReceipt.provider_event_id == provider_event_id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            continue
        correlation_ref = _correlation_ref(item)
        message = _message_for_receipt(
            session,
            tenant_id=tenant_id,
            connection_id=connection.id,
            external_message_id=external_message_id,
            correlation_ref=correlation_ref,
        )
        now = _now()
        if message is not None and message.external_message_id is None:
            message.external_message_id = external_message_id
        receipt = MessageReceipt(
            tenant_id=tenant_id,
            connection_id=connection.id,
            message_id=message.id if message is not None else None,
            provider_event_id=provider_event_id,
            external_message_id=external_message_id,
            correlation_ref=correlation_ref,
            status=status,
            occurred_at=event.provider_event_at,
            matched_at=now if message is not None else None,
        )
        session.add(receipt)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            return inserted
        inserted = True
        if message is not None:
            _resolve_bound_receipt(
                session,
                message,
                status=status,
                external_message_id=external_message_id,
            )
    return inserted
