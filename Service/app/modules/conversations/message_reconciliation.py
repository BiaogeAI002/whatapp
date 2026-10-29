"""F21.02-E stale outbound recovery and trusted reservation resolution."""

from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app import db
from app.modules.connections.models import BusinessConnection  # noqa: F401
from app.modules.conversations.models import (
    DeliveryAttempt,
    Message,
    QuotaBucket,
    QuotaReservation,
)

MESSAGE_METRIC = "messages"
WORKER_LEASE_LOST = "worker_lease_lost"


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
