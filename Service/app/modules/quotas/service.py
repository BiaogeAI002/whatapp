"""配额预留原语：周期桶加行锁，预留 / 提交 / 释放三段。

约束：
- 额度上限只来自配置（Settings.message_quota_limit）或既有桶，不在代码里写死；
- 预留用 (tenant_id, metric, operation_id) 幂等，同一操作重复预留不会重复计数；
- 超限抛 QUOTA_EXCEEDED 业务错误（409），由调用方事务回滚，不留半份预留；
- 释放只对自己那条 reserved 预留生效，重复释放是空操作，保证无泄漏。
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.conversations.models import QuotaBucket, QuotaReservation
from app.modules.identity.services.common import ServiceError, iso

MESSAGES_METRIC = "messages"


def period_start(now: datetime | None = None) -> datetime:
    """与发送路径一致的周期口径：按自然月。"""

    moment = now or datetime.now(UTC).replace(tzinfo=None)
    return moment.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _limit_for(settings: Settings | None, metric: str) -> int | None:
    if metric == MESSAGES_METRIC and settings is not None:
        return settings.message_quota_limit
    return None


def _ttl(settings: Settings | None) -> timedelta:
    minutes = settings.quota_reservation_ttl_minutes if settings is not None else 60
    return timedelta(minutes=minutes)


def _lock_bucket(
    session: Session, *, tenant_id: str, metric: str, start: datetime
) -> QuotaBucket | None:
    return session.execute(
        select(QuotaBucket)
        .where(
            QuotaBucket.tenant_id == tenant_id,
            QuotaBucket.metric == metric,
            QuotaBucket.period_start == start,
        )
        .with_for_update()
    ).scalar_one_or_none()


def _ensure_bucket(
    session: Session,
    *,
    tenant_id: str,
    metric: str,
    start: datetime,
    settings: Settings | None,
) -> QuotaBucket:
    bucket = _lock_bucket(session, tenant_id=tenant_id, metric=metric, start=start)
    if bucket is not None:
        return bucket
    limit = _limit_for(settings, metric)
    if limit is None:
        raise ServiceError(
            "QUOTA_NOT_CONFIGURED",
            "消息额度尚未配置",
            status_code=409,
        )
    # 并发建桶用 INSERT IGNORE 语义：谁先到谁建，后到的复用，不引入 savepoint
    # （savepoint 在死锁回滚后会残留幻影，反而制造 1305）。
    now = datetime.now(UTC).replace(tzinfo=None)
    session.execute(
        mysql_insert(QuotaBucket)
        .values(
            id=str(uuid4()),
            tenant_id=tenant_id,
            metric=metric,
            period_start=start,
            limit=limit,
            reserved=0,
            consumed=0,
            created_at=now,
            updated_at=now,
            version=1,
        )
        .on_duplicate_key_update(limit=QuotaBucket.limit)
    )
    bucket = _lock_bucket(session, tenant_id=tenant_id, metric=metric, start=start)
    if bucket is None:  # 理论不可达：插入或复用后必有一行
        raise ServiceError(
            "QUOTA_NOT_CONFIGURED",
            "消息额度尚未配置",
            status_code=409,
        )
    return bucket


def _existing(
    session: Session, *, tenant_id: str, metric: str, operation_id: str
) -> QuotaReservation | None:
    return session.execute(
        select(QuotaReservation).where(
            QuotaReservation.tenant_id == tenant_id,
            QuotaReservation.metric == metric,
            QuotaReservation.operation_id == operation_id,
        )
    ).scalar_one_or_none()


def reserve(
    session: Session,
    *,
    tenant_id: str,
    operation_id: str,
    metric: str = MESSAGES_METRIC,
    units: int = 1,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> tuple[QuotaReservation, bool]:
    """预留 units 单位；返回 (预留, 是否新建)。同 operation_id 重复调用幂等。"""

    if units <= 0:
        raise ValueError("配额预留单位必须为正整数")
    existing = _existing(
        session, tenant_id=tenant_id, metric=metric, operation_id=operation_id
    )
    if existing is not None:
        return existing, False
    moment = now or datetime.now(UTC).replace(tzinfo=None)
    bucket = _ensure_bucket(
        session,
        tenant_id=tenant_id,
        metric=metric,
        start=period_start(moment),
        settings=settings,
    )
    if bucket.reserved + bucket.consumed + units > bucket.limit:
        raise ServiceError(
            "QUOTA_EXCEEDED",
            "消息额度不足",
            status_code=409,
        )
    bucket.reserved += units
    bucket.version += 1
    reservation = QuotaReservation(
        tenant_id=tenant_id,
        metric=metric,
        units=units,
        operation_id=operation_id,
        period_start=bucket.period_start,
        status="reserved",
        expires_at=moment + _ttl(settings),
    )
    session.add(reservation)
    session.flush()
    return reservation, True


# MySQL 死锁(1213)/锁等待超时(1205)：同一桶并发预留时的瞬时冲突，重试即可收敛。
_RETRYABLE_DB_CODES = {1205, 1213}


def reserve_with_retry(
    session: Session,
    *,
    tenant_id: str,
    operation_id: str,
    metric: str = MESSAGES_METRIC,
    units: int = 1,
    settings: Settings | None = None,
    now: datetime | None = None,
    attempts: int = 3,
) -> tuple[QuotaReservation, bool]:
    """并发安全的预留入口：瞬时锁冲突回滚后重试，其余异常照常抛出。"""

    for index in range(attempts):
        try:
            return reserve(
                session,
                tenant_id=tenant_id,
                operation_id=operation_id,
                metric=metric,
                units=units,
                settings=settings,
                now=now,
            )
        except OperationalError as exc:
            orig = getattr(exc, "orig", None)
            code = orig.args[0] if orig is not None and getattr(orig, "args", None) else None
            if code not in _RETRYABLE_DB_CODES or index == attempts - 1:
                raise
            session.rollback()
    raise AssertionError("unreachable")


def _settle(
    session: Session,
    *,
    tenant_id: str,
    operation_id: str,
    metric: str,
    target: str,
) -> bool:
    reservation = session.execute(
        select(QuotaReservation)
        .where(
            QuotaReservation.tenant_id == tenant_id,
            QuotaReservation.metric == metric,
            QuotaReservation.operation_id == operation_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if reservation is None or reservation.status != "reserved":
        return False
    bucket = _lock_bucket(
        session,
        tenant_id=tenant_id,
        metric=metric,
        start=reservation.period_start,
    )
    if bucket is None:
        reservation.status = "reconciliation_required"
        reservation.version += 1
        return False
    bucket.reserved = max(0, bucket.reserved - reservation.units)
    if target == "consumed":
        bucket.consumed += reservation.units
    bucket.version += 1
    reservation.status = target
    reservation.version += 1
    return True


def commit(
    session: Session,
    *,
    tenant_id: str,
    operation_id: str,
    metric: str = MESSAGES_METRIC,
) -> bool:
    """把预留转为已消耗（发送已确定发生）。"""

    return _settle(
        session,
        tenant_id=tenant_id,
        operation_id=operation_id,
        metric=metric,
        target="consumed",
    )


def rollback(
    session: Session,
    *,
    tenant_id: str,
    operation_id: str,
    metric: str = MESSAGES_METRIC,
) -> bool:
    """把预留退回桶（确定失败，不消耗额度）；rollback 是预留的逆操作。"""

    return _settle(
        session,
        tenant_id=tenant_id,
        operation_id=operation_id,
        metric=metric,
        target="released",
    )


def mark_reconciliation_required(
    session: Session,
    *,
    tenant_id: str,
    operation_id: str,
    metric: str = MESSAGES_METRIC,
) -> bool:
    """unknown 结算：只把预留转对账，保留 bucket.reserved。

    provider 结果未知时消息可能已经送达；释放额度会让同一条消息再花一次，
    因此不碰桶计数，由人工/对账流程凭可信事实再决定 consumed 或 released。
    """

    reservation = session.execute(
        select(QuotaReservation)
        .where(
            QuotaReservation.tenant_id == tenant_id,
            QuotaReservation.metric == metric,
            QuotaReservation.operation_id == operation_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if reservation is None or reservation.status != "reserved":
        return False
    reservation.status = "reconciliation_required"
    reservation.version += 1
    return True


def quota_snapshot(
    session: Session,
    *,
    tenant_id: str,
    metric: str = MESSAGES_METRIC,
    now: datetime | None = None,
) -> dict[str, Any]:
    """只读快照：当前周期桶的 limit/reserved/consumed 与剩余量。"""

    start = period_start(now)
    bucket = session.execute(
        select(QuotaBucket).where(
            QuotaBucket.tenant_id == tenant_id,
            QuotaBucket.metric == metric,
            QuotaBucket.period_start == start,
        )
    ).scalar_one_or_none()
    if bucket is None:
        return {
            "metric": metric,
            "period_start": start,
            "limit": None,
            "reserved": 0,
            "consumed": 0,
            "remaining": None,
        }
    return {
        "metric": metric,
        "period_start": start,
        "limit": bucket.limit,
        "reserved": bucket.reserved,
        "consumed": bucket.consumed,
        "remaining": max(0, bucket.limit - bucket.reserved - bucket.consumed),
    }


def current_quota_snapshot(
    session: Session,
    *,
    tenant_id: str,
    settings: Settings | None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """F17.01-A 只读快照：有桶取桶，无桶按配置给出「有配置未落桶」视图。

    `remaining` 严格等于 `limit - reserved - consumed`，不做 clamp；无任何写入。
    """

    start = period_start(now)
    bucket = session.execute(
        select(QuotaBucket).where(
            QuotaBucket.tenant_id == tenant_id,
            QuotaBucket.metric == MESSAGES_METRIC,
            QuotaBucket.period_start == start,
        )
    ).scalar_one_or_none()
    if bucket is not None:
        limit: int | None = bucket.limit
        reserved = bucket.reserved
        consumed = bucket.consumed
    else:
        # 桶在发送时惰性创建：首条发送前是「有配置无桶」，不能冒充未配置。
        limit = _limit_for(settings, MESSAGES_METRIC)
        reserved = 0
        consumed = 0
    return {
        "metric": MESSAGES_METRIC,
        "period_start": iso(start),
        "configured": limit is not None,
        "limit": limit,
        "reserved": reserved,
        "consumed": consumed,
        "remaining": None if limit is None else limit - reserved - consumed,
    }
