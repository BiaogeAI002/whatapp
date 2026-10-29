"""Tenant-scoped read-only audit query."""

import base64
import binascii
import hashlib
import json
import math
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, or_, select

from app import db
from app.core.errors import INVALID_REQUEST, VALIDATION_FAILED
from app.modules.identity.models import AuditLog
from app.modules.identity.services.common import ServiceError

_CURSOR_VERSION = 1
_CURSOR_INVALID = "cursor 无效或已失效"
_FORBIDDEN_KEYS = frozenset(
    {
        "password",
        "token",
        "secret",
        "cookie",
        "authorization",
        "mfa",
        "otp",
        "uri",
        "body",
        "query",
        "sql",
        "username",
        "email",
        "phone",
        "totp",
        "csrf",
        "identity_hash",
        "session",
    }
)
_MAX_DEPTH = 20
_MAX_STRING = 512


def _invalid(message: str, *, status_code: int = 422) -> ServiceError:
    return ServiceError(INVALID_REQUEST, message, status_code=status_code)


def _validation(message: str) -> ServiceError:
    return ServiceError(VALIDATION_FAILED, message, status_code=422)


def _normalize_time(value: datetime | None, field: str) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise _validation(f"{field} 必须包含时区")
    return value.astimezone(UTC).replace(tzinfo=None)


def _sanitize_json(value: Any, *, depth: int = 0) -> Any:
    """Reapply the write-side safety boundary to legacy or manually inserted JSON."""

    if depth > _MAX_DEPTH:
        return None
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        return value if len(value) <= _MAX_STRING else None
    if isinstance(value, Mapping):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                return None
            if key.lower() in _FORBIDDEN_KEYS:
                continue
            sanitized_item = _sanitize_json(item, depth=depth + 1)
            # A nested object containing only forbidden values carries no safe
            # audit detail; omit it rather than returning an empty placeholder.
            if isinstance(item, Mapping) and item and not sanitized_item:
                continue
            sanitized[key] = sanitized_item
        return sanitized
    if isinstance(value, list):
        if len(value) > 100:
            return None
        return [_sanitize_json(item, depth=depth + 1) for item in value]
    return None


def _view(row: AuditLog) -> dict[str, Any]:
    return {
        "id": row.id,
        "created_at": row.created_at,
        "actor_type": row.actor_type,
        "actor_id": row.actor_id,
        "action": row.action,
        "resource_type": row.resource_type,
        "resource_id": row.resource_id,
        "result": row.result,
        "trace_id": row.trace_id,
        "redacted_diff": _sanitize_json(row.redacted_diff),
    }


def _cursor_fingerprint(
    tenant_id: str,
    *,
    actor: str | None,
    action: str | None,
    from_at: datetime | None,
    to_at: datetime | None,
    result: str | None,
) -> str:
    payload = json.dumps(
        {
            "tenant_id": tenant_id,
            "actor": actor,
            "action": action,
            "from": from_at.isoformat() if from_at is not None else None,
            "to": to_at.isoformat() if to_at is not None else None,
            "result": result,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _encode_cursor(
    *,
    created_at: datetime,
    anchor_id: str,
    fingerprint: str,
) -> str:
    payload = json.dumps(
        {
            "v": _CURSOR_VERSION,
            "created_at": created_at.replace(tzinfo=UTC).isoformat(),
            "anchor": anchor_id,
            "filters": fingerprint,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, str, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.b64decode(
            padded.encode("ascii"),
            altchars=b"-_",
            validate=True,
        )
        payload = json.loads(raw)
        if (
            not isinstance(payload, dict)
            or payload.get("v") != _CURSOR_VERSION
            or not isinstance(payload.get("created_at"), str)
            or not isinstance(payload.get("anchor"), str)
            or not isinstance(payload.get("filters"), str)
        ):
            raise ValueError
        created_at = datetime.fromisoformat(payload["created_at"])
        if created_at.tzinfo is None:
            raise ValueError
        anchor = str(uuid.UUID(payload["anchor"]))
        fingerprint = payload["filters"]
        if len(fingerprint) != 64:
            raise ValueError
        return (
            created_at.astimezone(UTC).replace(tzinfo=None),
            anchor,
            fingerprint,
        )
    except (
        binascii.Error,
        UnicodeDecodeError,
        ValueError,
        TypeError,
        json.JSONDecodeError,
    ) as exc:
        raise _invalid(_CURSOR_INVALID, status_code=400) from exc


def list_audit_logs(
    tenant_id: str,
    *,
    actor: str | None,
    action: str | None,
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

    conditions = [AuditLog.tenant_id == tenant_id]
    if actor is not None:
        conditions.append(AuditLog.actor_id == actor)
    if action is not None:
        conditions.append(AuditLog.action == action)
    if normalized_from is not None:
        conditions.append(AuditLog.created_at >= normalized_from)
    if normalized_to is not None:
        conditions.append(AuditLog.created_at <= normalized_to)
    if result is not None:
        conditions.append(AuditLog.result == result)

    fingerprint = _cursor_fingerprint(
        tenant_id,
        actor=actor,
        action=action,
        from_at=normalized_from,
        to_at=normalized_to,
        result=result,
    )

    with db.session() as session:
        statement = select(AuditLog).where(*conditions)
        if cursor is not None:
            anchor_time, anchor_id, cursor_filters = _decode_cursor(cursor)
            if cursor_filters != fingerprint:
                raise _invalid(_CURSOR_INVALID, status_code=400)
            anchor_exists = session.execute(
                select(AuditLog.id).where(
                    *conditions,
                    AuditLog.id == anchor_id,
                    AuditLog.created_at == anchor_time,
                )
            ).scalar_one_or_none()
            if anchor_exists is None:
                raise _invalid(_CURSOR_INVALID, status_code=400)
            statement = statement.where(
                or_(
                    AuditLog.created_at < anchor_time,
                    and_(
                        AuditLog.created_at == anchor_time,
                        AuditLog.id < anchor_id,
                    ),
                )
            )

        rows = list(
            session.execute(
                statement.order_by(
                    AuditLog.created_at.desc(),
                    AuditLog.id.desc(),
                ).limit(limit + 1)
            )
            .scalars()
            .all()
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
