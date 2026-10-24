"""F07.02 quick reply domain service."""

import hashlib
import json
from datetime import timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import (
    FORBIDDEN,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
)
from app.modules.developer.models import IdempotencyRecord
from app.modules.identity.repository import created_at_cursor_page
from app.modules.identity.services.common import ServiceError, now
from app.modules.quick_replies.models import QuickReply

_NOT_FOUND = "话术不存在"
_IDEMPOTENCY_CONFLICT = "幂等键已用于不同请求"


def _view(row: QuickReply) -> dict[str, Any]:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "title": row.title,
        "category": row.category,
        "body": row.body,
        "enabled": row.enabled,
        "version": row.version,
    }


def _visible_conditions(organization_id: str | None):
    if organization_id is None:
        return QuickReply.organization_id.is_(None)
    return or_(
        QuickReply.organization_id.is_(None),
        QuickReply.organization_id == organization_id,
    )


def _visible_row(
    session: Session,
    tenant_id: str,
    quick_reply_id: str,
    organization_id: str | None,
    *,
    lock: bool = False,
) -> QuickReply | None:
    statement = select(QuickReply).where(
        QuickReply.tenant_id == tenant_id,
        QuickReply.id == quick_reply_id,
        _visible_conditions(organization_id),
    )
    if lock:
        statement = statement.with_for_update()
    return session.execute(statement).scalar_one_or_none()


def list_quick_replies(
    tenant_id: str,
    organization_id: str | None,
    *,
    q: str | None,
    enabled: bool | None,
    requested_organization_id: str | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    conditions = [_visible_conditions(organization_id)]
    if requested_organization_id is not None:
        conditions.append(QuickReply.organization_id == requested_organization_id)
    if enabled is not None:
        conditions.append(QuickReply.enabled == enabled)
    if q:
        conditions.append(
            or_(
                QuickReply.title.like(f"%{q}%"),
                QuickReply.category.like(f"%{q}%"),
            )
        )
    with db.session() as session:
        rows, next_cursor = created_at_cursor_page(
            session,
            QuickReply,
            tenant_id,
            limit=limit,
            cursor=cursor,
            extra_conditions=conditions,
        )
        return [_view(row) for row in rows], next_cursor


def get_quick_reply(
    tenant_id: str,
    organization_id: str | None,
    quick_reply_id: str,
) -> dict[str, Any]:
    with db.session() as session:
        row = _visible_row(
            session,
            tenant_id,
            quick_reply_id,
            organization_id,
        )
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        return _view(row)


def _request_hash(
    *,
    organization_id: str | None,
    title: str,
    category: str | None,
    body: str,
    enabled: bool,
) -> str:
    payload = json.dumps(
        {
            "organization_id": organization_id,
            "title": title,
            "category": category,
            "body": body,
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
) -> IdempotencyRecord | None:
    row = session.execute(
        select(IdempotencyRecord)
        .where(
            IdempotencyRecord.tenant_id == tenant_id,
            IdempotencyRecord.actor_type == "member",
            IdempotencyRecord.actor_id == member_id,
            IdempotencyRecord.operation == "quick_reply.create",
            IdempotencyRecord.key == key,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if row is not None and row.request_hash != hash_value:
        raise ServiceError(STATE_CONFLICT, _IDEMPOTENCY_CONFLICT, status_code=409)
    return row


def create_quick_reply(
    tenant_id: str,
    member_id: str,
    member_organization_id: str | None,
    *,
    organization_id: str | None,
    title: str,
    category: str | None,
    body: str,
    enabled: bool,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    if organization_id is not None and organization_id != member_organization_id:
        raise ServiceError(FORBIDDEN, "不能创建其他组织的话术", status_code=403)
    normalized_title = title.strip()
    normalized_body = body.strip()
    normalized_category = category.strip() if category else None
    if not normalized_title or not normalized_body or len(normalized_title) > 80:
        raise ServiceError("INVALID_REQUEST", "话术标题或正文无效", status_code=400)
    if len(normalized_body) > 4096:
        raise ServiceError("INVALID_REQUEST", "话术正文过长", status_code=400)
    if normalized_category is not None and len(normalized_category) > 40:
        raise ServiceError("INVALID_REQUEST", "话术分类过长", status_code=400)
    hash_value = _request_hash(
        organization_id=organization_id,
        title=normalized_title,
        category=normalized_category,
        body=normalized_body,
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
            row = session.get(QuickReply, (tenant_id, existing.resource_id))
            if row is None:
                raise ServiceError(STATE_CONFLICT, "幂等结果已失效", status_code=409)
            return _view(row), False

        row = QuickReply(
            tenant_id=tenant_id,
            organization_id=organization_id,
            title=normalized_title,
            category=normalized_category,
            body=normalized_body,
            enabled=enabled,
            created_by=member_id,
        )
        session.add(row)
        session.flush()
        session.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                actor_type="member",
                actor_id=member_id,
                operation="quick_reply.create",
                key=idempotency_key,
                request_hash=hash_value,
                resource_id=row.id,
                http_status=201,
                expires_at=now() + timedelta(hours=24),
            )
        )
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            existing = _idempotency_record(
                session,
                tenant_id,
                member_id,
                idempotency_key,
                hash_value=hash_value,
            )
            if existing is not None:
                row = session.get(QuickReply, (tenant_id, existing.resource_id))
                if row is not None:
                    return _view(row), False
            raise ServiceError(STATE_CONFLICT, "话术创建冲突", status_code=409) from exc
        return _view(row), True


def patch_quick_reply(
    tenant_id: str,
    organization_id: str | None,
    quick_reply_id: str,
    *,
    expected_version: int,
    changes: dict[str, Any],
) -> dict[str, Any]:
    with db.session() as session:
        row = _visible_row(
            session,
            tenant_id,
            quick_reply_id,
            organization_id,
            lock=True,
        )
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        if row.version != expected_version:
            raise ServiceError(STATE_CONFLICT, "话术版本冲突", status_code=409)
        if "title" in changes:
            row.title = changes["title"].strip()
        if "category" in changes:
            category = changes["category"]
            row.category = category.strip() if category else None
        if "body" in changes:
            row.body = changes["body"].strip()
        if "enabled" in changes:
            row.enabled = changes["enabled"]
        row.version += 1
        session.commit()
        return _view(row)


def disable_quick_reply(
    tenant_id: str,
    organization_id: str | None,
    quick_reply_id: str,
    *,
    expected_version: int,
) -> None:
    with db.session() as session:
        row = _visible_row(
            session,
            tenant_id,
            quick_reply_id,
            organization_id,
            lock=True,
        )
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        if row.version != expected_version:
            raise ServiceError(STATE_CONFLICT, "话术版本冲突", status_code=409)
        if row.enabled:
            row.enabled = False
            row.version += 1
            session.commit()
