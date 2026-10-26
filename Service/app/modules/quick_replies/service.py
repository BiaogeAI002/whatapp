"""F07.02 quick reply domain service."""

import base64
import binascii
import hashlib
import json
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import (
    FORBIDDEN,
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
)
from app.modules.developer.models import IdempotencyRecord
from app.modules.identity.services.common import ServiceError, now
from app.modules.quick_replies.models import QuickReply

_NOT_FOUND = "话术不存在"
_IDEMPOTENCY_CONFLICT = "幂等键已用于不同请求"
_CURSOR_INVALID = "cursor 无效或已失效"
_CURSOR_VERSION = 1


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


def _cursor_fingerprint(
    tenant_id: str,
    organization_id: str | None,
    *,
    q: str | None,
    enabled: bool | None,
    requested_organization_id: str | None,
) -> str:
    payload = json.dumps(
        {
            "tenant_id": tenant_id,
            "visible_organization_id": organization_id,
            "q": q,
            "enabled": enabled,
            "requested_organization_id": requested_organization_id,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _encode_cursor(anchor_id: str, fingerprint: str) -> str:
    payload = json.dumps(
        {
            "v": _CURSOR_VERSION,
            "anchor": anchor_id,
            "filters": fingerprint,
        },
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
    normalized_q = q.strip() if q and q.strip() else None
    conditions = [_visible_conditions(organization_id)]
    if requested_organization_id is not None:
        conditions.append(QuickReply.organization_id == requested_organization_id)
    if enabled is not None:
        conditions.append(QuickReply.enabled == enabled)
    if normalized_q:
        # 话术搜索是标题/分类的字面子串；LIKE 元字符不能扩大命中范围。
        literal_q = (
            normalized_q.replace("!", "!!").replace("%", "!%").replace("_", "!_")
        )
        conditions.append(
            or_(
                QuickReply.title.like(f"%{literal_q}%", escape="!"),
                QuickReply.category.like(f"%{literal_q}%", escape="!"),
            )
        )
    fingerprint = _cursor_fingerprint(
        tenant_id,
        organization_id,
        q=normalized_q,
        enabled=enabled,
        requested_organization_id=requested_organization_id,
    )
    with db.session() as session:
        statement = select(QuickReply).where(
            QuickReply.tenant_id == tenant_id,
            *conditions,
        )
        if cursor is not None:
            anchor_id, cursor_filters = _decode_cursor(cursor)
            if cursor_filters != fingerprint:
                raise ServiceError(
                    INVALID_REQUEST,
                    _CURSOR_INVALID,
                    status_code=400,
                )
            anchor_created = session.execute(
                select(QuickReply.created_at).where(
                    QuickReply.tenant_id == tenant_id,
                    QuickReply.id == anchor_id,
                    *conditions,
                )
            ).scalar_one_or_none()
            if anchor_created is None:
                raise ServiceError(
                    INVALID_REQUEST,
                    _CURSOR_INVALID,
                    status_code=400,
                )
            statement = statement.where(
                or_(
                    QuickReply.created_at > anchor_created,
                    and_(
                        QuickReply.created_at == anchor_created,
                        QuickReply.id > anchor_id,
                    ),
                )
            )
        rows = list(
            session.execute(
                statement.order_by(QuickReply.created_at, QuickReply.id).limit(
                    limit + 1
                )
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
    current: bool = False,
) -> IdempotencyRecord | None:
    lookup = select(IdempotencyRecord).where(
        IdempotencyRecord.tenant_id == tenant_id,
        IdempotencyRecord.actor_type == "member",
        IdempotencyRecord.actor_id == member_id,
        IdempotencyRecord.operation == "quick_reply.create",
        IdempotencyRecord.key == key,
    )
    # 首次请求先做无锁预检，避免不存在唯一键上的间隙锁让并发首建死锁；
    # 已有记录再升级为行锁，唯一键竞争失败后用 current 直接锁定胜出记录。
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
                current=True,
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
        # 网络重试可能仍携带第一次 DELETE 的 If-Match；资源已经停用时重复请求
        # 不再改写数据，也不因第一次成功产生的新版本误报冲突。
        if not row.enabled:
            return
        if row.version != expected_version:
            raise ServiceError(STATE_CONFLICT, "话术版本冲突", status_code=409)
        row.enabled = False
        row.version += 1
        session.commit()
