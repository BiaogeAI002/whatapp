"""T05-B tenant-scoped API request reads and non-billing observations."""

import base64
import binascii
import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import and_, case, delete, func, or_, select, tuple_
from sqlalchemy.sql.elements import ColumnElement

from app import db
from app.core.errors import INVALID_REQUEST
from app.modules.developer.models import ApiRequest
from app.modules.identity.services.common import ServiceError, iso

_DEFAULT_WINDOW = timedelta(hours=24)
_MAX_WINDOW = timedelta(days=90)
_INVALID_WINDOW = "时间范围必须满足 from < to 且不超过 90 天"
_INVALID_CURSOR = "cursor 无效或已失效"
API_REQUEST_RETENTION_DAYS = 90


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def _window(
    created_from: datetime | None,
    created_to: datetime | None,
) -> tuple[datetime, datetime]:
    end = _utc_naive(created_to) if created_to is not None else _now()
    start = (
        _utc_naive(created_from)
        if created_from is not None
        else end - _DEFAULT_WINDOW
    )
    if start >= end or end - start > _MAX_WINDOW:
        raise ServiceError(INVALID_REQUEST, _INVALID_WINDOW, status_code=400)
    return start, end


def _conditions(
    tenant_id: str,
    *,
    start: datetime,
    end: datetime,
    key_id: str | None,
    actor_id: str | None,
    route: str | None,
    method: str | None,
    status_code: int | None,
) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = [
        ApiRequest.tenant_id == tenant_id,
        ApiRequest.created_at >= start,
        ApiRequest.created_at < end,
    ]
    if key_id is not None:
        conditions.append(ApiRequest.api_key_id == key_id)
    if actor_id is not None:
        conditions.append(ApiRequest.actor_id == actor_id)
    if route:
        conditions.append(ApiRequest.route == route)
    if method:
        conditions.append(ApiRequest.method == method.upper())
    if status_code is not None:
        conditions.append(ApiRequest.status_code == status_code)
    return conditions


def _filter_fingerprint(
    *,
    start: datetime,
    end: datetime,
    key_id: str | None,
    actor_id: str | None,
    route: str | None,
    method: str | None,
    status_code: int | None,
) -> str:
    canonical = json.dumps(
        {
            "from": iso(start),
            "to": iso(end),
            "key_id": key_id,
            "actor_id": actor_id,
            "route": route,
            "method": method.upper() if method else None,
            "status_code": status_code,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _encode_cursor(
    anchor_id: str,
    fingerprint: str,
    start: datetime,
    end: datetime,
) -> str:
    payload = json.dumps(
        {
            "anchor": anchor_id,
            "filters": fingerprint,
            "from": iso(start),
            "to": iso(end),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def _cursor_time(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("cursor time must be a string")
    return _utc_naive(datetime.fromisoformat(value.replace("Z", "+00:00")))


def _decode_cursor(cursor: str) -> dict[str, Any]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode())
        anchor_id = str(uuid.UUID(payload["anchor"]))
        filters = payload["filters"]
        start = _cursor_time(payload["from"])
        end = _cursor_time(payload["to"])
    except (
        KeyError,
        TypeError,
        ValueError,
        binascii.Error,
        json.JSONDecodeError,
    ) as exc:
        raise ServiceError(INVALID_REQUEST, _INVALID_CURSOR, status_code=400) from exc
    if not isinstance(filters, str):
        raise ServiceError(INVALID_REQUEST, _INVALID_CURSOR, status_code=400)
    return {
        "anchor": anchor_id,
        "filters": filters,
        "from": start,
        "to": end,
    }


def _request_view(row: ApiRequest) -> dict[str, Any]:
    return {
        "id": row.id,
        "api_key_id": row.api_key_id,
        "actor_id": row.actor_id,
        "route": row.route,
        "method": row.method,
        "status_code": row.status_code,
        "duration_ms": row.duration_ms,
        "trace_id": row.trace_id,
        "created_at": row.created_at,
    }


def list_api_requests(
    tenant_id: str,
    *,
    created_from: datetime | None,
    created_to: datetime | None,
    key_id: str | None,
    actor_id: str | None,
    route: str | None,
    method: str | None,
    status_code: int | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    cursor_data = _decode_cursor(cursor) if cursor is not None else None
    effective_from = (
        created_from
        if created_from is not None
        else cursor_data["from"] if cursor_data is not None else None
    )
    effective_to = (
        created_to
        if created_to is not None
        else cursor_data["to"] if cursor_data is not None else None
    )
    start, end = _window(effective_from, effective_to)
    conditions = _conditions(
        tenant_id,
        start=start,
        end=end,
        key_id=key_id,
        actor_id=actor_id,
        route=route,
        method=method,
        status_code=status_code,
    )
    fingerprint = _filter_fingerprint(
        start=start,
        end=end,
        key_id=key_id,
        actor_id=actor_id,
        route=route,
        method=method,
        status_code=status_code,
    )
    with db.session() as session:
        stmt = select(ApiRequest).where(*conditions)
        if cursor_data is not None:
            if cursor_data["filters"] != fingerprint:
                raise ServiceError(INVALID_REQUEST, _INVALID_CURSOR, status_code=400)
            anchor_id = cursor_data["anchor"]
            anchor = session.execute(
                select(ApiRequest.created_at).where(
                    *conditions,
                    ApiRequest.id == anchor_id,
                )
            ).scalar_one_or_none()
            if anchor is None:
                raise ServiceError(INVALID_REQUEST, _INVALID_CURSOR, status_code=400)
            stmt = stmt.where(
                or_(
                    ApiRequest.created_at < anchor,
                    and_(
                        ApiRequest.created_at == anchor,
                        ApiRequest.id < anchor_id,
                    ),
                )
            )
        rows = list(
            session.execute(
                stmt.order_by(
                    ApiRequest.created_at.desc(),
                    ApiRequest.id.desc(),
                ).limit(limit + 1)
            )
            .scalars()
            .all()
        )
        page = rows[:limit]
        next_cursor = (
            _encode_cursor(page[-1].id, fingerprint, start, end)
            if len(rows) > limit
            else None
        )
        return [_request_view(row) for row in page], next_cursor


def _metrics(columns: Any) -> dict[str, Any]:
    count, success, client_error, server_error, average, maximum = columns
    total = int(count or 0)
    success_count = int(success or 0)
    return {
        "request_count": total,
        "success_count": success_count,
        "client_error_count": int(client_error or 0),
        "server_error_count": int(server_error or 0),
        "other_count": int(
            total
            - success_count
            - int(client_error or 0)
            - int(server_error or 0)
        ),
        "success_rate": round(success_count / total, 4) if total else None,
        "average_duration_ms": round(float(average)) if average is not None else None,
        "max_duration_ms": int(maximum) if maximum is not None else None,
    }


def _metric_columns() -> tuple[Any, ...]:
    return (
        func.count(ApiRequest.id),
        func.sum(case((ApiRequest.status_code.between(200, 299), 1), else_=0)),
        func.sum(case((ApiRequest.status_code.between(400, 499), 1), else_=0)),
        func.sum(case((ApiRequest.status_code.between(500, 599), 1), else_=0)),
        func.avg(ApiRequest.duration_ms),
        func.max(ApiRequest.duration_ms),
    )


def get_api_usage(
    tenant_id: str,
    *,
    created_from: datetime | None,
    created_to: datetime | None,
    key_id: str | None,
    actor_id: str | None,
    group_by: Literal["actor", "route"],
    limit: int,
) -> dict[str, Any]:
    start, end = _window(created_from, created_to)
    conditions = _conditions(
        tenant_id,
        start=start,
        end=end,
        key_id=key_id,
        actor_id=actor_id,
        route=None,
        method=None,
        status_code=None,
    )
    metric_columns = _metric_columns()
    with db.session() as session:
        totals_row = session.execute(
            select(*metric_columns).where(*conditions)
        ).one()
        group_column = (
            ApiRequest.actor_id if group_by == "actor" else ApiRequest.route
        )
        groups = session.execute(
            select(group_column.label("group_key"), *metric_columns)
            .where(*conditions)
            .group_by(group_column)
            .order_by(func.count(ApiRequest.id).desc(), group_column.asc())
            .limit(limit)
        ).all()
        return {
            "from_at": start,
            "to": end,
            "group_by": group_by,
            "totals": _metrics(totals_row),
            "groups": [
                {"group_key": str(row.group_key), **_metrics(tuple(row)[1:])}
                for row in groups
            ],
        }


def purge_expired_api_requests(
    *,
    retain_days: int = API_REQUEST_RETENTION_DAYS,
    batch_size: int = 1000,
    now: datetime | None = None,
) -> int:
    """Delete one ordered batch strictly older than the DEC05 retention boundary.

    Selecting identifiers before deletion keeps each transaction bounded. Rows exactly at the
    cutoff remain available; repeated runs converge without changing newer telemetry.
    """
    if retain_days < 1 or not 1 <= batch_size <= 10_000:
        raise ValueError("retain_days must be positive and batch_size must be 1..10000")
    cutoff = (now or _now()) - timedelta(days=retain_days)
    with db.session() as session:
        targets = list(
            session.execute(
                select(ApiRequest.tenant_id, ApiRequest.id)
                .where(ApiRequest.created_at < cutoff)
                .order_by(ApiRequest.created_at, ApiRequest.id)
                .limit(batch_size)
            ).all()
        )
        if not targets:
            return 0
        session.execute(
            delete(ApiRequest).where(
                tuple_(ApiRequest.tenant_id, ApiRequest.id).in_(targets)
            )
        )
        session.commit()
        return len(targets)
