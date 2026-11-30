"""F11.02 配额预留原语：reserve → commit/release 与并发不超发。

额度值全部走 Settings.message_quota_limit（配置），用例不硬编码额度来源。
"""

import threading
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.conversations.models import QuotaBucket, QuotaReservation
from app.modules.identity.services.common import ServiceError
from app.modules.quotas import service as quotas


def _settings(limit: int | None = 5, ttl: int = 60) -> Settings:
    return Settings(app_env="test", message_quota_limit=limit, quota_reservation_ttl_minutes=ttl)


def _bucket(db_engine, tenant_id: str) -> QuotaBucket | None:
    with Session(db_engine) as session:
        return session.execute(
            select(QuotaBucket).where(
                QuotaBucket.tenant_id == tenant_id,
                QuotaBucket.metric == quotas.MESSAGES_METRIC,
            )
        ).scalar_one_or_none()


def _reservations(db_engine, tenant_id: str) -> list[QuotaReservation]:
    with Session(db_engine) as session:
        return list(
            session.execute(
                select(QuotaReservation).where(QuotaReservation.tenant_id == tenant_id)
            ).scalars()
        )


def test_reserve_creates_bucket_from_config_and_holds_units(db_engine, make_tenant):
    tenant = make_tenant()
    with Session(db_engine) as session:
        reservation, created = quotas.reserve(
            session,
            tenant_id=tenant["id"],
            operation_id=str(uuid.uuid4()),
            units=2,
            settings=_settings(limit=5, ttl=30),
        )
        session.commit()
        assert created is True
        assert reservation.status == "reserved"
        assert reservation.units == 2

    bucket = _bucket(db_engine, tenant["id"])
    assert bucket is not None
    assert bucket.limit == 5
    assert bucket.reserved == 2
    assert bucket.consumed == 0
    ttl = reservation.expires_at - datetime.now(UTC).replace(tzinfo=None)
    assert 25 * 60 < ttl.total_seconds() <= 30 * 60


def test_reserve_over_limit_raises_business_error_and_leaves_no_trace(db_engine, make_tenant):
    tenant = make_tenant()
    first_id, over_id = str(uuid.uuid4()), str(uuid.uuid4())
    with Session(db_engine) as session:
        quotas.reserve(
            session,
            tenant_id=tenant["id"],
            operation_id=first_id,
            units=4,
            settings=_settings(limit=5),
        )
        session.commit()

    with Session(db_engine) as session:
        with pytest.raises(ServiceError) as caught:
            quotas.reserve(
                session,
                tenant_id=tenant["id"],
                operation_id=over_id,
                units=2,
                settings=_settings(limit=5),
            )
        session.rollback()
    assert caught.value.code == "QUOTA_EXCEEDED"
    assert caught.value.status_code == 409

    bucket = _bucket(db_engine, tenant["id"])
    assert bucket is not None
    assert bucket.reserved == 4
    assert {row.operation_id for row in _reservations(db_engine, tenant["id"])} == {first_id}


def test_reserve_without_config_keeps_not_configured_error(db_engine, make_tenant):
    tenant = make_tenant()
    op_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        with pytest.raises(ServiceError) as caught:
            quotas.reserve(
                session,
                tenant_id=tenant["id"],
                operation_id=op_id,
                settings=_settings(limit=None),
            )
        session.rollback()
    assert caught.value.code == "QUOTA_NOT_CONFIGURED"
    assert caught.value.status_code == 409
    assert _bucket(db_engine, tenant["id"]) is None


def test_same_operation_is_idempotent_and_never_double_reserves(db_engine, make_tenant):
    tenant = make_tenant()
    op_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        first, created = quotas.reserve(
            session, tenant_id=tenant["id"], operation_id=op_id, settings=_settings(limit=5)
        )
        second, created_again = quotas.reserve(
            session, tenant_id=tenant["id"], operation_id=op_id, settings=_settings(limit=5)
        )
        session.commit()
        assert first.id == second.id
        assert created is True and created_again is False

    bucket = _bucket(db_engine, tenant["id"])
    assert bucket is not None
    assert bucket.reserved == 1
    assert len(_reservations(db_engine, tenant["id"])) == 1


def test_rollback_and_commit_move_bucket_without_leak(db_engine, make_tenant):
    tenant = make_tenant()
    rolled_back_id, commit_id = str(uuid.uuid4()), str(uuid.uuid4())
    with Session(db_engine) as session:
        quotas.reserve(
            session,
            tenant_id=tenant["id"],
            operation_id=rolled_back_id,
            settings=_settings(limit=5),
        )
        first = quotas.rollback(
            session, tenant_id=tenant["id"], operation_id=rolled_back_id
        )
        assert first is True
        # 重复释放是空操作，不会把 reserved 压成负数。
        again = quotas.rollback(
            session, tenant_id=tenant["id"], operation_id=rolled_back_id
        )
        assert again is False
        session.commit()

    bucket = _bucket(db_engine, tenant["id"])
    assert bucket is not None
    assert bucket.reserved == 0
    assert bucket.consumed == 0
    statuses = {row.operation_id: row.status for row in _reservations(db_engine, tenant["id"])}
    assert statuses == {rolled_back_id: "released"}

    with Session(db_engine) as session:
        quotas.reserve(
            session, tenant_id=tenant["id"], operation_id=commit_id, settings=_settings(limit=5)
        )
        assert quotas.commit(session, tenant_id=tenant["id"], operation_id=commit_id) is True
        session.commit()

    bucket = _bucket(db_engine, tenant["id"])
    assert bucket is not None
    assert bucket.reserved == 0
    assert bucket.consumed == 1


def test_unknown_settlement_keeps_reserved_until_reconciliation(db_engine, make_tenant):
    """unknown 只转对账：桶计数不动，commit/rollback 都不能绕过对账。"""

    tenant = make_tenant()
    op_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        quotas.reserve(
            session,
            tenant_id=tenant["id"],
            operation_id=op_id,
            settings=_settings(limit=5),
        )
        assert (
            quotas.mark_reconciliation_required(
                session, tenant_id=tenant["id"], operation_id=op_id
            )
            is True
        )
        # 重复标记是空操作；也绝不退化成 released。
        assert (
            quotas.mark_reconciliation_required(
                session, tenant_id=tenant["id"], operation_id=op_id
            )
            is False
        )
        assert quotas.rollback(session, tenant_id=tenant["id"], operation_id=op_id) is False
        assert quotas.commit(session, tenant_id=tenant["id"], operation_id=op_id) is False
        session.commit()

    bucket = _bucket(db_engine, tenant["id"])
    assert bucket is not None
    assert (bucket.reserved, bucket.consumed) == (1, 0)
    statuses = {row.operation_id: row.status for row in _reservations(db_engine, tenant["id"])}
    assert statuses == {op_id: "reconciliation_required"}


def test_two_concurrent_requests_cannot_oversell_last_unit(db_engine, make_tenant):
    tenant = make_tenant()
    seed_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        quotas.reserve(
            session,
            tenant_id=tenant["id"],
            operation_id=seed_id,
            units=4,
            settings=_settings(limit=5),
        )
        session.commit()

    results: list[str] = []
    barrier = threading.Barrier(2)

    def attempt(operation_id: str) -> None:
        with Session(db_engine) as session:
            barrier.wait(timeout=10)
            try:
                quotas.reserve(
                    session,
                    tenant_id=tenant["id"],
                    operation_id=operation_id,
                    settings=_settings(limit=5),
                )
                session.commit()
                results.append("ok")
            except ServiceError as exc:
                session.rollback()
                results.append(exc.code)

    threads = [
        threading.Thread(target=attempt, args=(str(uuid.uuid4()),)) for index in range(2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert sorted(results) == ["QUOTA_EXCEEDED", "ok"]
    bucket = _bucket(db_engine, tenant["id"])
    assert bucket is not None
    assert bucket.reserved == 5
    with Session(db_engine) as session:
        total = session.execute(
            select(func.count())
            .select_from(QuotaReservation)
            .where(QuotaReservation.tenant_id == tenant["id"])
        ).scalar_one()
    assert total == 2


def test_ten_concurrent_reservations_never_exceed_capacity(db_engine, make_tenant, capsys):
    """AC11.02 额度部分：容量 5，10 个并发各抢 1 单位，成功数必须正好 5。"""

    tenant = make_tenant()
    capacity, attempts = 5, 10
    results: list[str] = []
    barrier = threading.Barrier(attempts)

    def attempt() -> None:
        with Session(db_engine) as session:
            barrier.wait(timeout=20)
            try:
                quotas.reserve_with_retry(
                    session,
                    tenant_id=tenant["id"],
                    operation_id=str(uuid.uuid4()),
                    settings=_settings(limit=capacity),
                )
                session.commit()
                results.append("ok")
            except ServiceError as exc:
                session.rollback()
                results.append(exc.code)

    threads = [threading.Thread(target=attempt) for _ in range(attempts)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    bucket = _bucket(db_engine, tenant["id"])
    assert bucket is not None
    with Session(db_engine) as session:
        stored = session.execute(
            select(func.count())
            .select_from(QuotaReservation)
            .where(QuotaReservation.tenant_id == tenant["id"])
        ).scalar_one()
    print(
        f"[concurrency] capacity={capacity} attempts={attempts} "
        f"ok={results.count('ok')} rejected={results.count('QUOTA_EXCEEDED')} "
        f"bucket_reserved={bucket.reserved} reservations={stored}"
    )
    assert results.count("ok") == capacity
    assert results.count("QUOTA_EXCEEDED") == attempts - capacity
    assert bucket.reserved == capacity
    assert stored == capacity
