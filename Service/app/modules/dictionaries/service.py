"""F20.03-B fixed-category dictionary lifecycle."""

import base64
import binascii
import hashlib
import json
import re
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import INVALID_REQUEST, RESOURCE_NOT_FOUND, STATE_CONFLICT
from app.modules.developer.models import IdempotencyRecord
from app.modules.dictionaries.models import DictionaryValue
from app.modules.identity.services.common import ServiceError, now

_NOT_FOUND = "字典值不存在"
_CURSOR_INVALID = "cursor 无效或已失效"
_CURSOR_VERSION = 1
_CODE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{1,79}$")


def _view(row: DictionaryValue) -> dict[str, Any]:
    return {
        "id": row.id,
        "category": row.category,
        "code": row.code,
        "label": row.label,
        "enabled": row.enabled,
        "version": row.version,
    }


def _normalize_code(code: str) -> str:
    normalized = code.strip().lower()
    if _CODE_PATTERN.fullmatch(normalized) is None:
        raise ServiceError(
            INVALID_REQUEST,
            "字典代码格式无效",
            status_code=422,
        )
    return normalized


def _cursor_fingerprint(
    tenant_id: str,
    *,
    q: str | None,
    category: str | None,
    enabled: bool | None,
) -> str:
    payload = json.dumps(
        {
            "tenant_id": tenant_id,
            "q": q,
            "category": category,
            "enabled": enabled,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _encode_cursor(anchor_id: str, fingerprint: str) -> str:
    payload = json.dumps(
        {"v": _CURSOR_VERSION, "anchor": anchor_id, "filters": fingerprint},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str) -> tuple[str, str]:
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
            or not isinstance(payload.get("anchor"), str)
            or not isinstance(payload.get("filters"), str)
        ):
            raise ValueError
        anchor = str(uuid.UUID(payload["anchor"]))
        fingerprint = payload["filters"]
        if len(fingerprint) != 64:
            raise ValueError
        return anchor, fingerprint
    except (
        binascii.Error,
        UnicodeDecodeError,
        ValueError,
        TypeError,
        json.JSONDecodeError,
    ) as exc:
        raise ServiceError(
            INVALID_REQUEST,
            _CURSOR_INVALID,
            status_code=400,
        ) from exc


def list_dictionary_values(
    tenant_id: str,
    *,
    q: str | None,
    category: str | None,
    enabled: bool | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    normalized_q = q.strip() if q and q.strip() else None
    conditions = []
    if category is not None:
        conditions.append(DictionaryValue.category == category)
    if enabled is not None:
        conditions.append(DictionaryValue.enabled == enabled)
    if normalized_q:
        literal_q = (
            normalized_q.replace("!", "!!").replace("%", "!%").replace("_", "!_")
        )
        conditions.append(
            or_(
                DictionaryValue.code.like(f"%{literal_q}%", escape="!"),
                DictionaryValue.label.like(f"%{literal_q}%", escape="!"),
            )
        )
    fingerprint = _cursor_fingerprint(
        tenant_id,
        q=normalized_q,
        category=category,
        enabled=enabled,
    )
    with db.session() as session:
        statement = select(DictionaryValue).where(
            DictionaryValue.tenant_id == tenant_id,
            *conditions,
        )
        if cursor is not None:
            anchor_id, cursor_filters = _decode_cursor(cursor)
            if cursor_filters != fingerprint:
                raise ServiceError(INVALID_REQUEST, _CURSOR_INVALID, status_code=400)
            anchor_created = session.execute(
                select(DictionaryValue.created_at).where(
                    DictionaryValue.tenant_id == tenant_id,
                    DictionaryValue.id == anchor_id,
                    *conditions,
                )
            ).scalar_one_or_none()
            if anchor_created is None:
                raise ServiceError(INVALID_REQUEST, _CURSOR_INVALID, status_code=400)
            statement = statement.where(
                or_(
                    DictionaryValue.created_at > anchor_created,
                    and_(
                        DictionaryValue.created_at == anchor_created,
                        DictionaryValue.id > anchor_id,
                    ),
                )
            )
        rows = list(
            session.execute(
                statement.order_by(
                    DictionaryValue.created_at,
                    DictionaryValue.id,
                ).limit(limit + 1)
            )
            .scalars()
            .all()
        )
        page = rows[:limit]
        next_cursor = (
            _encode_cursor(page[-1].id, fingerprint)
            if len(rows) > limit and page
            else None
        )
        return [_view(row) for row in page], next_cursor


def get_dictionary_value(
    tenant_id: str,
    dictionary_id: str,
) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(DictionaryValue).where(
                DictionaryValue.tenant_id == tenant_id,
                DictionaryValue.id == dictionary_id,
            )
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        return _view(row)


def _request_hash(
    *,
    category: str,
    code: str,
    label: str,
    enabled: bool,
) -> str:
    payload = json.dumps(
        {
            "category": category,
            "code": code,
            "label": label,
            "enabled": enabled,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _idempotency_record(
    session: Session,
    tenant_id: str,
    member_id: str,
    key: str,
    *,
    hash_value: str,
    current: bool = False,
) -> IdempotencyRecord | None:
    lookup = select(IdempotencyRecord).where(
        IdempotencyRecord.tenant_id == tenant_id,
        IdempotencyRecord.actor_type == "member",
        IdempotencyRecord.actor_id == member_id,
        IdempotencyRecord.operation == "dictionary.create",
        IdempotencyRecord.key == key,
    )
    row = (
        session.execute(lookup.with_for_update()).scalar_one_or_none()
        if current
        else session.execute(lookup).scalar_one_or_none()
    )
    if row is None:
        return None
    if not current:
        row = session.execute(lookup.with_for_update()).scalar_one_or_none()
        if row is None:
            return None
    if row.expires_at <= now():
        session.delete(row)
        session.flush()
        return None
    if row.request_hash != hash_value:
        raise ServiceError(
            STATE_CONFLICT,
            "幂等键已用于不同字典值",
            status_code=409,
        )
    return row


def create_dictionary_value(
    tenant_id: str,
    member_id: str,
    *,
    category: str,
    code: str,
    label: str,
    enabled: bool,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    normalized_code = _normalize_code(code)
    normalized_label = label.strip()
    if not normalized_label or len(normalized_label) > 120:
        raise ServiceError(INVALID_REQUEST, "字典标签无效", status_code=422)
    hash_value = _request_hash(
        category=category,
        code=normalized_code,
        label=normalized_label,
        enabled=enabled,
    )
    with db.session() as session:
        existing = _idempotency_record(
            session,
            tenant_id,
            member_id,
            idempotency_key,
            hash_value=hash_value,
        )
        if existing is not None:
            row = session.get(DictionaryValue, (tenant_id, existing.resource_id))
            if row is None:
                raise ServiceError(
                    STATE_CONFLICT,
                    "幂等字典结果已失效",
                    status_code=409,
                )
            return _view(row), False

        duplicate = session.execute(
            select(DictionaryValue.id).where(
                DictionaryValue.tenant_id == tenant_id,
                DictionaryValue.category == category,
                DictionaryValue.code == normalized_code,
            )
        ).first()
        if duplicate is not None:
            raise ServiceError(
                STATE_CONFLICT,
                "同一类别下字典代码已存在",
                status_code=409,
            )

        row = DictionaryValue(
            tenant_id=tenant_id,
            category=category,
            code=normalized_code,
            label=normalized_label,
            enabled=enabled,
        )
        session.add(row)
        try:
            session.flush()
            session.add(
                IdempotencyRecord(
                    tenant_id=tenant_id,
                    actor_type="member",
                    actor_id=member_id,
                    operation="dictionary.create",
                    key=idempotency_key,
                    request_hash=hash_value,
                    resource_id=row.id,
                    http_status=201,
                    expires_at=now() + timedelta(hours=24),
                )
            )
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            existing = _idempotency_record(
                session,
                tenant_id,
                member_id,
                idempotency_key,
                hash_value=hash_value,
                current=True,
            )
            if existing is not None:
                row = session.get(DictionaryValue, (tenant_id, existing.resource_id))
                if row is not None:
                    return _view(row), False
            raise ServiceError(
                STATE_CONFLICT,
                "同一类别下字典代码已存在",
                status_code=409,
            ) from exc
        return _view(row), True


def patch_dictionary_value(
    tenant_id: str,
    dictionary_id: str,
    *,
    expected_version: int,
    changes: dict[str, Any],
) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(DictionaryValue)
            .where(
                DictionaryValue.tenant_id == tenant_id,
                DictionaryValue.id == dictionary_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        if row.version != expected_version:
            raise ServiceError(STATE_CONFLICT, "字典值版本冲突", status_code=409)
        if "label" in changes:
            row.label = changes["label"].strip()
        if "enabled" in changes:
            row.enabled = changes["enabled"]
        row.version += 1
        session.commit()
        return _view(row)
