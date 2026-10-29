"""F21.02-E stale outbound recovery and trusted reservation resolution."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, select

from app import db
from app.modules.conversations.models import (
    DeliveryAttempt,
    Message,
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
