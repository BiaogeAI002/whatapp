"""F21.02-E stale outbound recovery and trusted reservation resolution."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app import db
from app.modules.connections.models import BusinessConnection
from app.modules.conversations.models import (
    DeliveryAttempt,
    Message,
    QuotaBucket,
    QuotaReservation,
)

MESSAGE_METRIC = "messages"
WORKER_LEASE_LOST = "worker_lease_lost"
PROVIDER_ACTIVE_FAILED = "provider_active_evidence_failed"


@dataclass(frozen=True)
class ProviderReconciliationCandidate:
    tenant_id: str
    connection_id: str
    message_id: str
    instance: str
    external_message_id: str


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def recover_stale_submitting_messages(
    *,
    tenant_id: str | None = None,
    older_than_seconds: int = 120,
    now: datetime | None = None,
    batch_size: int = 200,
) -> dict[str, int]:
    """把租约丢失的发送尝试收敛为 unknown，并保留额度等待可信回执对账。"""

    if not 30 <= older_than_seconds <= 3600:
        raise ValueError("older_than_seconds must be between 30 and 3600")
    if not 1 <= batch_size <= 10_000:
        raise ValueError("batch_size must be between 1 and 10000")

    cutoff = (now or _now()) - timedelta(seconds=older_than_seconds)
    statement = (
        select(Message, DeliveryAttempt, QuotaReservation)
        .join(
            DeliveryAttempt,
            and_(
                DeliveryAttempt.tenant_id == Message.tenant_id,
                DeliveryAttempt.message_id == Message.id,
            ),
        )
        .outerjoin(
            QuotaReservation,
            and_(
                QuotaReservation.tenant_id == Message.tenant_id,
                QuotaReservation.metric == MESSAGE_METRIC,
                QuotaReservation.operation_id == Message.id,
            ),
        )
        .where(
            Message.direction == "outbound",
            Message.status == "submitting",
            DeliveryAttempt.outcome.is_(None),
            DeliveryAttempt.started_at <= cutoff,
            DeliveryAttempt.dispatch_generation == Message.dispatch_generation,
        )
        .order_by(DeliveryAttempt.started_at, DeliveryAttempt.id)
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    )
    if tenant_id is not None:
        statement = statement.where(Message.tenant_id == tenant_id)

    finished_at = now or _now()
    with db.session() as session:
        rows = session.execute(statement).all()
        for message, attempt, reservation in rows:
            message.status = "unknown"
            message.error_code = WORKER_LEASE_LOST
            message.version += 1

            attempt.outcome = "unknown"
            attempt.error_code = WORKER_LEASE_LOST
            attempt.finished_at = finished_at
            attempt.version += 1

            if reservation is not None and reservation.status == "reserved":
                # Provider 结果未知时不能释放预留，避免租约丢失造成免费发送。
                reservation.status = "reconciliation_required"
                reservation.version += 1
        session.commit()
        return {"scanned": len(rows), "recovered": len(rows)}


def claim_provider_reconciliation_candidates(
    *,
    now: datetime | None = None,
    batch_size: int = 20,
    retry_after_seconds: int = 300,
) -> list[ProviderReconciliationCandidate]:
    """领取有精确 provider 消息 ID 的待对账消息，先用现有字段退避避免重复查询。"""

    if not 1 <= batch_size <= 100:
        raise ValueError("batch_size must be between 1 and 100")
    if not 30 <= retry_after_seconds <= 86_400:
        raise ValueError("retry_after_seconds must be between 30 and 86400")
    observed_at = now or _now()
    statement = (
        select(Message, BusinessConnection)
        .join(
            BusinessConnection,
            and_(
                BusinessConnection.tenant_id == Message.tenant_id,
                BusinessConnection.id == Message.connection_id,
            ),
        )
        .where(
            Message.direction == "outbound",
            Message.kind == "text",
            Message.status == "unknown",
            Message.external_message_id.is_not(None),
            Message.external_message_id != "",
            or_(
                Message.next_attempt_at.is_(None),
                Message.next_attempt_at <= observed_at,
            ),
            BusinessConnection.provider == "evolution",
            BusinessConnection.status == "active",
            BusinessConnection.external_business_id.is_not(None),
            BusinessConnection.external_business_id != "",
        )
        .order_by(Message.occurred_at, Message.id)
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    )
    next_attempt_at = observed_at + timedelta(seconds=retry_after_seconds)
    with db.session() as session:
        rows = session.execute(statement).all()
        candidates: list[ProviderReconciliationCandidate] = []
        for message, connection in rows:
            instance = connection.external_business_id or ""
            external_message_id = message.external_message_id or ""
            if not instance or not external_message_id:
                continue
            message.next_attempt_at = next_attempt_at
            candidates.append(
                ProviderReconciliationCandidate(
                    tenant_id=message.tenant_id,
                    connection_id=message.connection_id,
                    message_id=message.id,
                    instance=instance,
                    external_message_id=external_message_id,
                )
            )
        session.commit()
        return candidates


def _strongest_provider_evidence(statuses: Sequence[str]) -> str | None:
    allowed = {"accepted", "delivered", "read", "failed"}
    if any(status not in allowed for status in statuses):
        raise ValueError("provider evidence contains an unsupported status")
    for status in ("read", "delivered", "accepted"):
        if status in statuses:
            return status
    return "failed" if "failed" in statuses else None


def apply_provider_message_evidence(
    candidate: ProviderReconciliationCandidate,
    statuses: Sequence[str],
    *,
    now: datetime | None = None,
) -> bool:
    """在租户和连接锁内应用主动查询证据；空结果和竞争后的新状态保持原样。"""

    target = _strongest_provider_evidence(statuses)
    if target is None:
        return False
    finished_at = now or _now()
    with db.session() as session:
        row = session.execute(
            select(Message, BusinessConnection)
            .join(
                BusinessConnection,
                and_(
                    BusinessConnection.tenant_id == Message.tenant_id,
                    BusinessConnection.id == Message.connection_id,
                ),
            )
            .where(
                Message.tenant_id == candidate.tenant_id,
                Message.connection_id == candidate.connection_id,
                Message.id == candidate.message_id,
                Message.direction == "outbound",
                Message.status == "unknown",
                Message.external_message_id == candidate.external_message_id,
                BusinessConnection.provider == "evolution",
                BusinessConnection.status == "active",
            )
            .with_for_update()
        ).one_or_none()
        if row is None:
            return False

        message, _connection = row
        from app.modules.conversations.receipts import apply_receipt_status

        # 先在同一事务内结算额度，再推进消息终态；额度缺失时保留 unknown，等待人工对账。
        if not resolve_message_reservation(
            session,
            tenant_id=message.tenant_id,
            message_id=message.id,
            target="released" if target == "failed" else "consumed",
        ):
            return False
        if not apply_receipt_status(message, target):
            return False
        if target == "failed":
            message.error_code = PROVIDER_ACTIVE_FAILED
        message.next_attempt_at = None
        message.updated_at = finished_at
        session.commit()
        return True


def resolve_message_reservation(
    session: Session,
    *,
    tenant_id: str,
    message_id: str,
    target: Literal["consumed", "released"],
) -> bool:
    """用可信 provider 事实结算待对账预留，并同步原额度桶计数。"""

    if target not in {"consumed", "released"}:
        raise ValueError("target must be consumed or released")
    reservation = session.execute(
        select(QuotaReservation)
        .where(
            QuotaReservation.tenant_id == tenant_id,
            QuotaReservation.metric == MESSAGE_METRIC,
            QuotaReservation.operation_id == message_id,
            QuotaReservation.status.in_(("reserved", "reconciliation_required")),
        )
        .with_for_update()
    ).scalar_one_or_none()
    if reservation is None:
        return False
    bucket = session.execute(
        select(QuotaBucket)
        .where(
            QuotaBucket.tenant_id == tenant_id,
            QuotaBucket.metric == reservation.metric,
            QuotaBucket.period_start == reservation.period_start,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if bucket is None or bucket.reserved < reservation.units:
        return False

    bucket.reserved -= reservation.units
    if target == "consumed":
        bucket.consumed += reservation.units
    bucket.version += 1
    reservation.status = target
    reservation.version += 1
    return True
