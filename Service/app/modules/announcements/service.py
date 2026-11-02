"""F20.03-A tenant announcement lifecycle."""

import base64
import binascii
import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import INVALID_REQUEST, RESOURCE_NOT_FOUND, STATE_CONFLICT
from app.modules.announcements.models import Announcement, AnnouncementAudience
from app.modules.developer.models import IdempotencyRecord
from app.modules.identity.models import Organization
from app.modules.identity.services.common import ServiceError, iso, now

_NOT_FOUND = "公告不存在"
_CURSOR_INVALID = "cursor 无效或已失效"
_CURSOR_VERSION = 1


def _utc_naive(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def _invalid(message: str) -> ServiceError:
    return ServiceError(INVALID_REQUEST, message, status_code=422)


def _validate_organizations(
    session: Session,
    tenant_id: str,
    organization_ids: list[str],
) -> list[str]:
    if not organization_ids:
        raise _invalid("公告必须选择至少一个组织")
    if len(set(organization_ids)) != len(organization_ids):
        raise _invalid("公告组织范围不能重复")
    rows = list(
        session.execute(
            select(Organization).where(
                Organization.tenant_id == tenant_id,
                Organization.id.in_(organization_ids),
            )
        ).scalars()
    )
    if len(rows) != len(organization_ids):
        raise _invalid("公告组织不存在或不属于当前租户")
    if any(not row.enabled for row in rows):
        raise _invalid("公告组织已停用")
    return [row.id for row in rows]


def _organization_map(
    session: Session,
    tenant_id: str,
    organization_ids: set[str],
) -> dict[str, Organization]:
    if not organization_ids:
        return {}
    rows = session.execute(
        select(Organization).where(
            Organization.tenant_id == tenant_id,
            Organization.id.in_(organization_ids),
        )
    ).scalars()
    return {row.id: row for row in rows}


def _views(
    session: Session,
    tenant_id: str,
    rows: list[Announcement],
) -> list[dict[str, Any]]:
    if not rows:
        return []
    announcement_ids = [row.id for row in rows]
    audience_rows = list(
        session.execute(
            select(AnnouncementAudience).where(
                AnnouncementAudience.tenant_id == tenant_id,
                AnnouncementAudience.announcement_id.in_(announcement_ids),
            )
        ).scalars()
    )
    organization_map = _organization_map(
        session,
        tenant_id,
        {row.organization_id for row in audience_rows},
    )
    audiences_by_announcement: dict[str, list[dict[str, Any]]] = {}
    for audience in audience_rows:
        organization = organization_map.get(audience.organization_id)
        if organization is None:
            continue
        audiences_by_announcement.setdefault(audience.announcement_id, []).append(
            {
                "id": organization.id,
                "name": organization.name,
                "enabled": organization.enabled,
            }
        )
    return [
        {
            "id": row.id,
            "title": row.title,
            "body": row.body,
            "published": row.published,
            "expires_at": iso(row.expires_at) if row.expires_at else None,
            "organizations": sorted(
                audiences_by_announcement.get(row.id, []),
                key=lambda item: (item["name"], item["id"]),
            ),
            "version": row.version,
        }
        for row in rows
    ]


def _view(
    session: Session,
    tenant_id: str,
    row: Announcement,
) -> dict[str, Any]:
    return _views(session, tenant_id, [row])[0]


def list_organizations(tenant_id: str) -> list[dict[str, Any]]:
    with db.session() as session:
        rows = list(
            session.execute(
                select(Organization)
                .where(Organization.tenant_id == tenant_id)
                .order_by(Organization.name, Organization.id)
            ).scalars()
        )
        return [
            {"id": row.id, "name": row.name, "enabled": row.enabled}
            for row in rows
        ]


def _cursor_fingerprint(
    tenant_id: str,
    *,
    q: str | None,
    published: bool | None,
) -> str:
    payload = json.dumps(
        {
            "tenant_id": tenant_id,
            "q": q,
            "published": published,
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


def list_announcements(
    tenant_id: str,
    *,
    q: str | None,
    published: bool | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    normalized_q = q.strip() if q and q.strip() else None
    conditions = []
    if published is not None:
        conditions.append(Announcement.published == published)
    if normalized_q:
        literal_q = (
            normalized_q.replace("!", "!!").replace("%", "!%").replace("_", "!_")
        )
        conditions.append(
            or_(
                Announcement.title.like(f"%{literal_q}%", escape="!"),
                Announcement.body.like(f"%{literal_q}%", escape="!"),
            )
        )
    fingerprint = _cursor_fingerprint(
        tenant_id,
        q=normalized_q,
        published=published,
    )
    with db.session() as session:
        statement = select(Announcement).where(
            Announcement.tenant_id == tenant_id,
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
                select(Announcement.created_at).where(
                    Announcement.tenant_id == tenant_id,
                    Announcement.id == anchor_id,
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
                    Announcement.created_at > anchor_created,
                    and_(
                        Announcement.created_at == anchor_created,
                        Announcement.id > anchor_id,
                    ),
                )
            )
        rows = list(
            session.execute(
                statement.order_by(Announcement.created_at, Announcement.id).limit(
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
        return _views(session, tenant_id, page), next_cursor


def _locked_row(
    session: Session,
    tenant_id: str,
    announcement_id: str,
) -> Announcement:
    row = session.execute(
        select(Announcement)
        .where(
            Announcement.tenant_id == tenant_id,
            Announcement.id == announcement_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
    return row


def get_announcement(tenant_id: str, announcement_id: str) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(Announcement).where(
                Announcement.tenant_id == tenant_id,
                Announcement.id == announcement_id,
            )
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        return _view(session, tenant_id, row)


def _request_hash(
    *,
    title: str,
    body: str,
    organization_ids: list[str],
    expires_at: datetime | None,
) -> str:
    payload = json.dumps(
        {
            "title": title,
            "body": body,
            "organization_ids": sorted(organization_ids),
            "expires_at": iso(expires_at) if expires_at else None,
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
        IdempotencyRecord.operation == "announcement.create",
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
            "幂等键已用于不同公告",
            status_code=409,
        )
    return row


def _audience_ids(
    session: Session,
    tenant_id: str,
    announcement_id: str,
) -> list[str]:
    return list(
        session.execute(
            select(AnnouncementAudience.organization_id).where(
                AnnouncementAudience.tenant_id == tenant_id,
                AnnouncementAudience.announcement_id == announcement_id,
            )
        ).scalars()
    )


def _add_audiences(
    session: Session,
    tenant_id: str,
    announcement_id: str,
    organization_ids: list[str],
) -> None:
    session.add_all(
        [
            AnnouncementAudience(
                tenant_id=tenant_id,
                announcement_id=announcement_id,
                organization_id=organization_id,
            )
            for organization_id in organization_ids
        ]
    )


def create_announcement(
    tenant_id: str,
    member_id: str,
    *,
    title: str,
    body: str,
    organization_ids: list[str],
    expires_at: datetime | None,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    normalized_title = title.strip()
    normalized_body = body.strip()
    normalized_expiry = _utc_naive(expires_at)
    if not normalized_title or len(normalized_title) > 120:
        raise _invalid("公告标题无效")
    if not normalized_body or len(normalized_body) > 20_000:
        raise _invalid("公告正文无效")
    hash_value = _request_hash(
        title=normalized_title,
        body=normalized_body,
        organization_ids=organization_ids,
        expires_at=normalized_expiry,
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
            row = session.get(Announcement, (tenant_id, existing.resource_id))
            if row is None:
                raise ServiceError(
                    STATE_CONFLICT,
                    "幂等公告结果已失效",
                    status_code=409,
                )
            return _view(session, tenant_id, row), False

        validated_ids = _validate_organizations(
            session,
            tenant_id,
            organization_ids,
        )
        row = Announcement(
            tenant_id=tenant_id,
            title=normalized_title,
            body=normalized_body,
            published=False,
            expires_at=normalized_expiry,
            created_by=member_id,
        )
        session.add(row)
        session.flush()
        _add_audiences(session, tenant_id, row.id, validated_ids)
        session.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                actor_type="member",
                actor_id=member_id,
                operation="announcement.create",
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
                row = session.get(Announcement, (tenant_id, existing.resource_id))
                if row is not None:
                    return _view(session, tenant_id, row), False
            raise ServiceError(
                STATE_CONFLICT,
                "公告创建冲突",
                status_code=409,
            ) from exc
        return _view(session, tenant_id, row), True


def patch_announcement(
    tenant_id: str,
    announcement_id: str,
    *,
    expected_version: int,
    changes: dict[str, Any],
) -> dict[str, Any]:
    with db.session() as session:
        row = _locked_row(session, tenant_id, announcement_id)
        if row.version != expected_version:
            raise ServiceError(STATE_CONFLICT, "公告版本冲突", status_code=409)

        organization_ids = changes.get("organization_ids")
        validated_ids = None
        if organization_ids is not None:
            validated_ids = _validate_organizations(
                session,
                tenant_id,
                [str(value) for value in organization_ids],
            )
        else:
            # 发布或编辑也会使公告生效，既有受众在本次写入时仍须启用。
            _validate_organizations(
                session, tenant_id, _audience_ids(session, tenant_id, row.id)
            )

        expires_at = (
            _utc_naive(changes["expires_at"])
            if "expires_at" in changes
            else row.expires_at
        )
        published = changes.get("published", row.published)
        if published and expires_at is not None and expires_at <= now():
            raise _invalid("发布中的公告到期时间必须晚于当前时间")

        if "title" in changes:
            row.title = changes["title"].strip()
        if "body" in changes:
            row.body = changes["body"].strip()
        if "expires_at" in changes:
            row.expires_at = expires_at
        if "published" in changes:
            row.published = changes["published"]
        if validated_ids is not None:
            for audience in session.execute(
                select(AnnouncementAudience).where(
                    AnnouncementAudience.tenant_id == tenant_id,
                    AnnouncementAudience.announcement_id == row.id,
                )
            ).scalars():
                session.delete(audience)
            session.flush()
            _add_audiences(session, tenant_id, row.id, validated_ids)
        row.version += 1
        session.commit()
        return _view(session, tenant_id, row)


def stop_announcement(
    tenant_id: str,
    announcement_id: str,
    *,
    expected_version: int,
) -> None:
    with db.session() as session:
        row = _locked_row(session, tenant_id, announcement_id)
        if not row.published:
            return
        if row.version != expected_version:
            raise ServiceError(STATE_CONFLICT, "公告版本冲突", status_code=409)
        row.published = False
        row.version += 1
        session.commit()
