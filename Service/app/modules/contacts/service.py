"""F10-A tenant-scoped contact and append-only consent service."""

import base64
import binascii
import hashlib
import json
import uuid
from datetime import UTC, timedelta
from typing import Any

import phonenumbers
from sqlalchemy import func, or_, select

from app import db
from app.core.errors import (
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VERSION_CONFLICT,
)
from app.modules.contacts.models import ConsentEvent
from app.modules.conversations.models import Contact
from app.modules.identity.services.common import ServiceError, now

_NOT_FOUND = "联系人不存在"
_INVALID_CURSOR = "cursor 无效或已失效"
_CURSOR_VERSION = 1


def mask_phone(phone: str | None) -> str | None:
    if not phone or len(phone) < 4:
        return phone
    return f"{phone[:3]}****{phone[-4:]}"


def _canonical_tags(tags: list[str]) -> list[str]:
    normalized: list[str] = []
    for value in tags:
        tag = value.strip()
        if not 1 <= len(tag) <= 40:
            raise ServiceError(
                INVALID_REQUEST,
                "每个标签必须为 1-40 个字符",
                status_code=400,
            )
        if tag not in normalized:
            normalized.append(tag)
    return normalized


def normalize_phone(phone: str, default_region: str | None) -> str:
    region = default_region.upper() if default_region else None
    try:
        parsed = phonenumbers.parse(phone, region)
    except phonenumbers.NumberParseException as exc:
        raise ServiceError(INVALID_REQUEST, "电话号码格式无效", status_code=400) from exc
    if not phonenumbers.is_valid_number(parsed):
        raise ServiceError(INVALID_REQUEST, "电话号码格式无效", status_code=400)
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def _view(row: Contact, *, full_phone: bool) -> dict[str, Any]:
    return {
        "id": row.id,
        "phone": row.phone_e164 if full_phone else mask_phone(row.phone_e164),
        "phone_masked": mask_phone(row.phone_e164),
        "display_name": row.display_name,
        "tags": row.tags,
        "source": row.source,
        "suppressed": row.suppressed,
        "version": row.version,
    }


def _fingerprint(*, tenant_id: str, q: str | None, tag: str | None) -> str:
    payload = json.dumps(
        {"tenant_id": tenant_id, "q": q, "tag": tag},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def _encode_cursor(anchor: str, fingerprint: str) -> str:
    payload = json.dumps(
        {"v": _CURSOR_VERSION, "anchor": anchor, "filters": fingerprint},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[str, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded))
        if payload.get("v") != _CURSOR_VERSION:
            raise ValueError
        return str(uuid.UUID(payload["anchor"])), str(payload["filters"])
    except (
        KeyError,
        TypeError,
        ValueError,
        binascii.Error,
        json.JSONDecodeError,
    ) as exc:
        raise ServiceError(INVALID_REQUEST, _INVALID_CURSOR, status_code=400) from exc


def list_contacts(
    tenant_id: str,
    *,
    q: str | None,
    tag: str | None,
    full_phone: bool,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    normalized_q = q.strip() if q and q.strip() else None
    conditions = [Contact.tenant_id == tenant_id, Contact.erased_at.is_(None)]
    if normalized_q:
        term = (
            normalized_q.replace("!", "!!")
            .replace("%", "!%")
            .replace("_", "!_")
        )
        search = [
            Contact.display_name.like(f"%{term}%", escape="!"),
            Contact.source.like(f"%{term}%", escape="!"),
        ]
        if full_phone:
            search.append(Contact.phone_e164.like(f"%{term}%", escape="!"))
        conditions.append(or_(*search))
    if tag:
        conditions.append(
            func.json_contains(Contact.tags, json.dumps(tag)) == 1
        )
    fingerprint = _fingerprint(tenant_id=tenant_id, q=normalized_q, tag=tag)

    with db.session() as session:
        statement = select(Contact).where(*conditions)
        if cursor is not None:
            anchor_id, filters = _decode_cursor(cursor)
            if filters != fingerprint:
                raise ServiceError(INVALID_REQUEST, _INVALID_CURSOR, status_code=400)
            anchor = session.execute(
                select(Contact.created_at).where(
                    Contact.tenant_id == tenant_id,
                    Contact.id == anchor_id,
                    *conditions,
                )
            ).scalar_one_or_none()
            if anchor is None:
                raise ServiceError(INVALID_REQUEST, _INVALID_CURSOR, status_code=400)
            statement = statement.where(
                or_(
                    Contact.created_at > anchor,
                    (Contact.created_at == anchor) & (Contact.id > anchor_id),
                )
            )
        rows = list(
            session.execute(
                statement.order_by(Contact.created_at, Contact.id).limit(limit + 1)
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
        return [_view(row, full_phone=full_phone) for row in page], next_cursor


def get_contact(
    tenant_id: str,
    contact_id: str,
    *,
    full_phone: bool,
) -> dict[str, Any]:
    with db.session() as session:
        row = _row(session, tenant_id, contact_id)
        return _view(row, full_phone=full_phone)


def create_contact(
    tenant_id: str,
    *,
    phone: str,
    default_region: str | None,
    display_name: str | None,
    source: str,
    tags: list[str],
    full_phone: bool,
) -> tuple[dict[str, Any], bool]:
    normalized = normalize_phone(phone, default_region)
    canonical_tags = _canonical_tags(tags)
    with db.session() as session:
        existing = session.execute(
            select(Contact).where(
                Contact.tenant_id == tenant_id,
                Contact.phone_e164 == normalized,
            )
        ).scalar_one_or_none()
        if existing is not None:
            if existing.erased_at is not None:
                raise ServiceError(STATE_CONFLICT, "该号码已进入擦除流程", status_code=409)
            return _view(existing, full_phone=full_phone), False
        timestamp = now()
        row = Contact(
            tenant_id=tenant_id,
            phone_e164=normalized,
            display_name=display_name,
            tags=canonical_tags,
            source=source,
            suppressed=False,
            created_at=timestamp,
            updated_at=timestamp,
            version=1,
        )
        session.add(row)
        session.commit()
        return _view(row, full_phone=full_phone), True


def patch_contact(
    tenant_id: str,
    contact_id: str,
    *,
    expected_version: int,
    changes: dict[str, Any],
    full_phone: bool,
) -> dict[str, Any]:
    with db.session() as session:
        row = _row(session, tenant_id, contact_id, lock=True)
        if row.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "版本冲突", status_code=409)
        if "display_name" in changes:
            row.display_name = changes["display_name"]
        if "tags" in changes:
            row.tags = _canonical_tags(changes["tags"] or [])
        row.version += 1
        row.updated_at = now()
        session.commit()
        return _view(row, full_phone=full_phone)


def list_consents(tenant_id: str, contact_id: str) -> list[dict[str, Any]]:
    with db.session() as session:
        _row(session, tenant_id, contact_id)
        rows = session.execute(
            select(ConsentEvent)
            .where(
                ConsentEvent.tenant_id == tenant_id,
                ConsentEvent.contact_id == contact_id,
            )
            .order_by(ConsentEvent.occurred_at.desc(), ConsentEvent.id.desc())
        ).scalars()
        return [_consent_view(row) for row in rows]


def create_consent(
    tenant_id: str,
    contact_id: str,
    *,
    channel: str,
    purpose: str,
    action: str,
    source: str,
    evidence_ref: str,
    policy_version: str,
    occurred_at,
) -> dict[str, Any]:
    current = now()
    if occurred_at.tzinfo is not None:
        occurred_at = occurred_at.astimezone(UTC).replace(tzinfo=None)
    if occurred_at > current + timedelta(minutes=5):
        raise ServiceError(
            INVALID_REQUEST,
            "同意事件时间不能晚于服务器时间 5 分钟",
            status_code=400,
        )
    with db.session() as session:
        contact = _row(session, tenant_id, contact_id, lock=True)
        row = ConsentEvent(
            tenant_id=tenant_id,
            contact_id=contact_id,
            channel=channel,
            purpose=purpose,
            action=action,
            source=source,
            evidence_ref=evidence_ref,
            policy_version=policy_version,
            occurred_at=occurred_at,
            created_at=current,
            updated_at=current,
            version=1,
        )
        session.add(row)
        session.flush()

        # 同意事件可能乱序到达；营销发送资格只看该用途按事件时间排序后的最终决定。
        latest_marketing_action = session.execute(
            select(ConsentEvent.action)
            .where(
                ConsentEvent.tenant_id == tenant_id,
                ConsentEvent.contact_id == contact_id,
                ConsentEvent.purpose == "marketing",
            )
            .order_by(ConsentEvent.occurred_at.desc(), ConsentEvent.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        suppressed = latest_marketing_action == "withdraw"
        if contact.suppressed != suppressed:
            contact.suppressed = suppressed
            contact.version += 1
            contact.updated_at = current
        session.commit()
        return _consent_view(row)


def opt_out(
    tenant_id: str,
    contact_id: str,
    *,
    channel: str,
    reason: str,
) -> None:
    create_consent(
        tenant_id,
        contact_id,
        channel=channel,
        purpose="marketing",
        action="withdraw",
        source="member_request",
        evidence_ref=reason,
        policy_version="manual-opt-out-v1",
        occurred_at=now(),
    )


def _consent_view(row: ConsentEvent) -> dict[str, Any]:
    return {
        "id": row.id,
        "contact_id": row.contact_id,
        "channel": row.channel,
        "purpose": row.purpose,
        "action": row.action,
        "source": row.source,
        "evidence_ref": row.evidence_ref,
        "policy_version": row.policy_version,
        "occurred_at": row.occurred_at,
    }


def _row(
    session,
    tenant_id: str,
    contact_id: str,
    *,
    lock: bool = False,
) -> Contact:
    statement = select(Contact).where(
        Contact.tenant_id == tenant_id,
        Contact.id == contact_id,
        Contact.erased_at.is_(None),
    )
    if lock:
        statement = statement.with_for_update()
    row = session.execute(statement).scalar_one_or_none()
    if row is None:
        raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
    return row
