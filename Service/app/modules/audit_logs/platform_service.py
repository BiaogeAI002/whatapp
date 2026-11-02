"""P-only platform audit query with bound cursor and read-side sanitization."""

import hashlib
import json
from datetime import datetime
from typing import Any

from sqlalchemy import and_, or_, select

from app import db
from app.modules.audit_logs.service import (
    _decode_cursor,
    _encode_cursor,
    _invalid,
    _normalize_time,
    _sanitize_json,
    _validation,
)
from app.modules.identity.models import PlatformAuditLog


def _fingerprint(
    *,
    action: str | None,
    target_tenant_id: str | None,
    from_at: datetime | None,
    to_at: datetime | None,
    result: str | None,
) -> str:
    payload = json.dumps(
        {
            "scope": "platform",
            "action": action,
            "target_tenant_id": target_tenant_id,
            "from": from_at.isoformat() if from_at is not None else None,
            "to": to_at.isoformat() if to_at is not None else None,
            "result": result,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _view(row: PlatformAuditLog) -> dict[str, Any]:
    return {
        "id": row.id,
        "created_at": row.created_at,
        "actor_type": row.actor_type,
        "actor_id": row.actor_id,
        "action": row.action,
        "target_tenant_id": row.target_tenant_id,
        "resource_type": row.resource_type,
        "resource_id": row.resource_id,
        "result": row.result,
        "trace_id": row.trace_id,
        "redacted_metadata": _sanitize_json(row.redacted_metadata) or {},
    }


def list_platform_audit_logs(
    *,
    action: str | None,
    target_tenant_id: str | None,
    from_at: datetime | None,
    to_at: datetime | None,
    result: str | None,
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

    conditions = []
    if action is not None:
        conditions.append(PlatformAuditLog.action == action)
    if target_tenant_id is not None:
        conditions.append(PlatformAuditLog.target_tenant_id == target_tenant_id)
    if normalized_from is not None:
        conditions.append(PlatformAuditLog.created_at >= normalized_from)
    if normalized_to is not None:
        conditions.append(PlatformAuditLog.created_at <= normalized_to)
    if result is not None:
        conditions.append(PlatformAuditLog.result == result)

    fingerprint = _fingerprint(
        action=action,
        target_tenant_id=target_tenant_id,
        from_at=normalized_from,
        to_at=normalized_to,
        result=result,
    )
    with db.session() as session:
        if cursor is not None:
            anchor_time, anchor_id, cursor_filters = _decode_cursor(cursor)
            if cursor_filters != fingerprint:
                raise _invalid("cursor 无效或已失效", status_code=400)
            anchor_exists = session.execute(
                select(PlatformAuditLog.id).where(
                    *conditions,
                    PlatformAuditLog.id == anchor_id,
                    PlatformAuditLog.created_at == anchor_time,
                )
            ).scalar_one_or_none()
            if anchor_exists is None:
                raise _invalid("cursor 无效或已失效", status_code=400)
            conditions.append(
                or_(
                    PlatformAuditLog.created_at < anchor_time,
                    and_(
                        PlatformAuditLog.created_at == anchor_time,
                        PlatformAuditLog.id < anchor_id,
                    ),
                )
            )
        rows = list(
            session.execute(
                select(PlatformAuditLog)
                .where(*conditions)
                .order_by(
                    PlatformAuditLog.created_at.desc(),
                    PlatformAuditLog.id.desc(),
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
        return [_view(row) for row in page], next_cursor
