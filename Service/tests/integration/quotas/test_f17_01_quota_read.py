"""F17.01-A M-only quota read snapshot: counters, period and zero-write."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.conversations.models import QuotaBucket, QuotaReservation
from app.modules.quotas.service import period_start as quota_period_start

QUOTA = "/api/v1/quota"
METRIC = "messages"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_bucket(
    db_engine,
    tenant_id: str,
    *,
    limit: int,
    reserved: int = 0,
    consumed: int = 0,
    start: datetime | None = None,
) -> datetime:
    period = start or quota_period_start()
    with Session(db_engine) as session:
        session.add(
            QuotaBucket(
                tenant_id=tenant_id,
                metric=METRIC,
                period_start=period,
                limit=limit,
                reserved=reserved,
                consumed=consumed,
            )
        )
        session.commit()
    return period


def _seed_reconciliation_reservation(
    db_engine,
    tenant_id: str,
    *,
    start: datetime,
    units: int = 1,
) -> None:
    with Session(db_engine) as session:
        session.add(
            QuotaReservation(
                tenant_id=tenant_id,
                metric=METRIC,
                units=units,
                operation_id=str(uuid4()),
                period_start=start,
                status="reconciliation_required",
                expires_at=_now() + timedelta(hours=1),
            )
        )
        session.commit()


def _quota_row_counts(db_engine, tenant_id: str) -> tuple[int, int]:
    with Session(db_engine) as session:
        buckets = session.execute(
            select(func.count())
            .select_from(QuotaBucket)
            .where(QuotaBucket.tenant_id == tenant_id)
        ).scalar_one()
        reservations = session.execute(
            select(func.count())
            .select_from(QuotaReservation)
            .where(QuotaReservation.tenant_id == tenant_id)
        ).scalar_one()
    return buckets, reservations


def _get(client):
    return client.get(QUOTA)


def test_quota_requires_session_permission_and_is_no_store(
    client,
    quota_setup,
    switch_quota_actor,
):
    assert _get(client).status_code == 401

    switch_quota_actor(quota_setup["actors"]["no_permission"])
    denied = _get(client)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN"

    tenant_id = quota_setup["tenant"]["id"]
    other_tenant_id = quota_setup["other_tenant"]["id"]
    _seed_bucket(quota_setup["db_engine"], tenant_id, limit=10, reserved=1, consumed=2)
    _seed_bucket(quota_setup["db_engine"], other_tenant_id, limit=77, consumed=5)

    switch_quota_actor(quota_setup["actors"]["reader"])
    response = _get(client)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    assert "etag" not in {key.lower() for key in response.headers}

    data = response.json()["data"]
    assert set(data) == {
        "metric",
        "period_start",
        "configured",
        "limit",
        "reserved",
        "consumed",
        "remaining",
    }
    assert data["metric"] == "messages"
    # 租户只来自会话：看不到 other_tenant 的 77。
    assert (data["limit"], data["reserved"], data["consumed"], data["remaining"]) == (
        10,
        1,
        2,
        7,
    )


def test_remaining_is_limit_minus_reserved_minus_consumed(
    client,
    quota_setup,
    switch_quota_actor,
):
    tenant_id = quota_setup["tenant"]["id"]
    period = _seed_bucket(
        quota_setup["db_engine"],
        tenant_id,
        limit=10,
        reserved=4,
        consumed=3,
    )
    switch_quota_actor(quota_setup["actors"]["reader"])

    data = _get(client).json()["data"]
    assert data["period_start"] == period.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    assert (data["limit"], data["reserved"], data["consumed"]) == (10, 4, 3)
    # 严格 limit - reserved - consumed；写成 limit - consumed 会得到 7。
    assert data["remaining"] == 3

    # reconciliation_required 是在途挂账：桶 reserved 不变，读面仍按 4 扣。
    _seed_reconciliation_reservation(
        quota_setup["db_engine"],
        tenant_id,
        start=period,
    )
    again = _get(client).json()["data"]
    assert (again["reserved"], again["consumed"], again["remaining"]) == (4, 3, 3)


def test_period_is_current_utc_month_and_ignores_other_months(
    client,
    quota_setup,
    switch_quota_actor,
):
    tenant_id = quota_setup["tenant"]["id"]
    current = quota_period_start()
    previous = quota_period_start(current - timedelta(days=1))
    assert previous < current
    _seed_bucket(
        quota_setup["db_engine"],
        tenant_id,
        limit=999,
        consumed=999,
        start=previous,
    )
    _seed_bucket(
        quota_setup["db_engine"],
        tenant_id,
        limit=10,
        consumed=2,
        start=current,
    )
    switch_quota_actor(quota_setup["actors"]["reader"])

    data = _get(client).json()["data"]
    assert data["period_start"] == current.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    assert data["limit"] == 10
    assert data["remaining"] == 8


def test_configured_without_bucket_uses_settings_and_never_writes(
    client,
    quota_setup,
    switch_quota_actor,
):
    tenant_id = quota_setup["tenant"]["id"]
    db_engine = quota_setup["db_engine"]
    object.__setattr__(client.app.state.settings, "message_quota_limit", 10)
    switch_quota_actor(quota_setup["actors"]["reader"])
    before = _quota_row_counts(db_engine, tenant_id)

    response = _get(client)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    # 首条发送前是「有配置无桶」：configured=true 且 limit=配置，不是 limit:null。
    assert (data["configured"], data["limit"]) == (True, 10)
    assert (data["reserved"], data["consumed"], data["remaining"]) == (0, 0, 10)
    # 读路径不许 _ensure_bucket/reserve：调用后零新增行。
    assert _quota_row_counts(db_engine, tenant_id) == before == (0, 0)


def test_unconfigured_without_bucket_returns_nulls_and_never_writes(
    client,
    quota_setup,
    switch_quota_actor,
):
    tenant_id = quota_setup["tenant"]["id"]
    db_engine = quota_setup["db_engine"]
    object.__setattr__(client.app.state.settings, "message_quota_limit", None)
    switch_quota_actor(quota_setup["actors"]["reader"])
    before = _quota_row_counts(db_engine, tenant_id)

    data = _get(client).json()["data"]
    assert data["configured"] is False
    assert data["limit"] is None
    assert (data["reserved"], data["consumed"], data["remaining"]) == (0, 0, None)
    assert _quota_row_counts(db_engine, tenant_id) == before == (0, 0)


def test_bucket_snapshot_wins_over_changed_settings(
    client,
    quota_setup,
    switch_quota_actor,
):
    tenant_id = quota_setup["tenant"]["id"]
    _seed_bucket(
        quota_setup["db_engine"],
        tenant_id,
        limit=10,
        consumed=2,
    )
    object.__setattr__(client.app.state.settings, "message_quota_limit", 99)
    switch_quota_actor(quota_setup["actors"]["reader"])

    data = _get(client).json()["data"]
    assert data["limit"] == 10
    assert data["remaining"] == 8
