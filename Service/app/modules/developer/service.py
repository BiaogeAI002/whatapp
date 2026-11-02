"""T05-A API key lifecycle and authentication primitives."""

import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import (
    AUTH_REQUIRED,
    FORBIDDEN,
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VERSION_CONFLICT,
)
from app.modules.connections.models import BusinessConnection
from app.modules.developer.models import ApiKey, IdempotencyRecord
from app.modules.identity import security as sec
from app.modules.identity.models import AuthSession, Tenant
from app.modules.identity.repository import created_at_cursor_page
from app.modules.identity.services.common import ServiceError, iso

SUPPORTED_API_KEY_SCOPES = frozenset(
    {"connections.read", "messages.read"}
)
_KEY_NOT_FOUND = "API 密钥不存在"
_AUTH_FAILED = "API key 无效或已过期"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def require_mfa_verified(session_id: str) -> None:
    with db.session() as session:
        verified = session.execute(
            select(AuthSession.mfa_verified).where(
                AuthSession.id == session_id,
                AuthSession.status == "active",
                AuthSession.expires_at > _now(),
            )
        ).scalar_one_or_none()
    if verified is not True:
        raise ServiceError(
            sec.MFA_REQUIRED,
            "此操作需要先完成 MFA 验证",
            status_code=403,
        )


def _normalized_expiry(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is not None:
        value = value.astimezone(UTC).replace(tzinfo=None)
    return value


def _view(row: ApiKey) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "prefix": row.prefix,
        "scopes": list(row.scopes),
        "expires_at": iso(row.expires_at) if row.expires_at else None,
        "status": row.status,
        "version": row.version,
    }


def _issued(row: ApiKey, secret: str | None) -> dict[str, Any]:
    return {
        "key": _view(row),
        "secret": secret,
        "secret_available": secret is not None,
    }


def _request_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _idempotency(
    session: Session,
    *,
    tenant_id: str,
    member_id: str,
    operation: str,
    key: str,
    request_hash: str,
    current: bool = False,
) -> IdempotencyRecord | None:
    lookup = select(IdempotencyRecord).where(
        IdempotencyRecord.tenant_id == tenant_id,
        IdempotencyRecord.actor_type == "member",
        IdempotencyRecord.actor_id == member_id,
        IdempotencyRecord.operation == operation,
        IdempotencyRecord.key == key,
    )
    # 并发首次请求不能对尚不存在的唯一键加间隙锁。先无锁确认是否已有记录，
    # 只有已存在的记录才升级为行锁；真正的新请求由唯一键竞争后的重读收敛。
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
    if row.expires_at <= _now():
        session.delete(row)
        session.flush()
        return None
    if row.request_hash != request_hash:
        raise ServiceError(
            STATE_CONFLICT,
            "Idempotency-Key 已用于不同请求",
            status_code=409,
        )
    return row


def _generate() -> tuple[str, str]:
    prefix = secrets.token_urlsafe(6).replace("-", "").replace("_", "")[:8]
    secret = f"wak_{prefix}_{secrets.token_urlsafe(32)}"
    return prefix, secret


def _validate_scope(
    *,
    scopes: list[str],
    actor_permissions: set[str],
) -> None:
    requested = set(scopes)
    if not requested <= SUPPORTED_API_KEY_SCOPES:
        raise ServiceError(FORBIDDEN, "API key scope 不受支持", status_code=403)
    if not requested <= actor_permissions:
        raise ServiceError(FORBIDDEN, "不能授予当前身份没有的 scope", status_code=403)


def _validate_connections(
    session: Session,
    tenant_id: str,
    connection_ids: list[str],
) -> None:
    found = set(
        session.execute(
            select(BusinessConnection.id).where(
                BusinessConnection.tenant_id == tenant_id,
                BusinessConnection.id.in_(connection_ids),
            )
        ).scalars()
    )
    if found != set(connection_ids):
        raise ServiceError(
            RESOURCE_NOT_FOUND,
            "连接不存在",
            status_code=404,
        )


def list_api_keys(
    tenant_id: str,
    *,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    now = _now()
    with db.session() as session:
        expired = list(
            session.execute(
                select(ApiKey)
                .where(
                    ApiKey.tenant_id == tenant_id,
                    ApiKey.status == "active",
                    ApiKey.expires_at.is_not(None),
                    ApiKey.expires_at <= now,
                )
                .with_for_update()
            ).scalars()
        )
        for row in expired:
            row.status = "expired"
            row.version += 1
        if expired:
            session.commit()
        rows, next_cursor = created_at_cursor_page(
            session,
            ApiKey,
            tenant_id,
            limit=limit,
            cursor=cursor,
        )
        return [_view(row) for row in rows], next_cursor


def create_api_key(
    tenant_id: str,
    member_id: str,
    *,
    actor_permissions: set[str],
    name: str,
    scopes: list[str],
    connection_ids: list[str],
    expires_at: datetime | None,
    idempotency_key: str,
) -> dict[str, Any]:
    normalized_expiry = _normalized_expiry(expires_at)
    if normalized_expiry is not None and normalized_expiry <= _now():
        raise ServiceError(INVALID_REQUEST, "expires_at 必须晚于当前时间", status_code=400)
    _validate_scope(scopes=scopes, actor_permissions=actor_permissions)
    digest = _request_hash(
        {
            "name": name,
            "scopes": sorted(scopes),
            "connection_ids": sorted(connection_ids),
            "expires_at": iso(normalized_expiry) if normalized_expiry else None,
        }
    )
    with db.session() as session:
        existing = _idempotency(
            session,
            tenant_id=tenant_id,
            member_id=member_id,
            operation="api_key.create",
            key=idempotency_key,
            request_hash=digest,
        )
        if existing is not None:
            row = session.get(ApiKey, (tenant_id, existing.resource_id))
            if row is None:
                raise ServiceError(STATE_CONFLICT, "幂等结果已失效", status_code=409)
            return _issued(row, None)

        _validate_connections(session, tenant_id, connection_ids)
        prefix, secret = _generate()
        while session.execute(
            select(ApiKey.id).where(ApiKey.prefix == prefix)
        ).scalar_one_or_none() is not None:
            prefix, secret = _generate()
        row = ApiKey(
            tenant_id=tenant_id,
            name=name,
            prefix=prefix,
            secret_hash=sec.token_hash(secret),
            scopes=sorted(scopes),
            resource_scope={"connection_ids": sorted(connection_ids)},
            status="active",
            expires_at=normalized_expiry,
            created_by=member_id,
        )
        session.add(row)
        session.flush()
        session.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                actor_type="member",
                actor_id=member_id,
                operation="api_key.create",
                key=idempotency_key,
                request_hash=digest,
                resource_id=row.id,
                http_status=201,
                expires_at=_now() + timedelta(hours=24),
            )
        )
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            existing = _idempotency(
                session,
                tenant_id=tenant_id,
                member_id=member_id,
                operation="api_key.create",
                key=idempotency_key,
                request_hash=digest,
                current=True,
            )
            if existing is not None:
                row = session.get(ApiKey, (tenant_id, existing.resource_id))
                if row is not None:
                    return _issued(row, None)
            raise ServiceError(STATE_CONFLICT, "API key 状态冲突", status_code=409) from exc
        return _issued(row, secret)


def rotate_api_key(
    tenant_id: str,
    member_id: str,
    key_id: str,
    *,
    expected_version: int,
    idempotency_key: str,
) -> dict[str, Any]:
    digest = _request_hash(
        {
            "key_id": key_id,
            "expected_version": expected_version,
            "operation": "rotate",
        }
    )
    with db.session() as session:
        existing = _idempotency(
            session,
            tenant_id=tenant_id,
            member_id=member_id,
            operation="api_key.rotate",
            key=idempotency_key,
            request_hash=digest,
        )
        if existing is not None:
            row = session.get(ApiKey, (tenant_id, existing.resource_id))
            if row is None:
                raise ServiceError(STATE_CONFLICT, "幂等结果已失效", status_code=409)
            return _issued(row, None)
        row = session.execute(
            select(ApiKey)
            .where(ApiKey.tenant_id == tenant_id, ApiKey.id == key_id)
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _KEY_NOT_FOUND, status_code=404)
        existing = _idempotency(
            session,
            tenant_id=tenant_id,
            member_id=member_id,
            operation="api_key.rotate",
            key=idempotency_key,
            request_hash=digest,
            current=True,
        )
        if existing is not None:
            return _issued(row, None)
        if row.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "版本冲突", status_code=409)
        if row.status != "active":
            raise ServiceError(STATE_CONFLICT, "API key 当前不可轮换", status_code=409)
        prefix, secret = _generate()
        while session.execute(
            select(ApiKey.id).where(ApiKey.prefix == prefix)
        ).scalar_one_or_none() is not None:
            prefix, secret = _generate()
        row.prefix = prefix
        row.secret_hash = sec.token_hash(secret)
        row.version += 1
        session.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                actor_type="member",
                actor_id=member_id,
                operation="api_key.rotate",
                key=idempotency_key,
                request_hash=digest,
                resource_id=row.id,
                http_status=200,
                expires_at=_now() + timedelta(hours=24),
            )
        )
        session.commit()
        return _issued(row, secret)


def revoke_api_key(tenant_id: str, key_id: str) -> None:
    with db.session() as session:
        row = session.execute(
            select(ApiKey)
            .where(ApiKey.tenant_id == tenant_id, ApiKey.id == key_id)
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _KEY_NOT_FOUND, status_code=404)
        if row.status == "active":
            row.status = "revoked"
            row.version += 1
            session.commit()


def authenticate_api_key(
    raw_key: str,
    *,
    required_scope: str,
) -> dict[str, Any]:
    parts = raw_key.split("_", 2)
    if len(parts) != 3 or parts[0] != "wak" or not parts[1]:
        raise ServiceError(AUTH_REQUIRED, _AUTH_FAILED, status_code=401)
    prefix = parts[1]
    with db.session() as session:
        row = session.execute(
            select(ApiKey).where(ApiKey.prefix == prefix).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(AUTH_REQUIRED, _AUTH_FAILED, status_code=401)
        if (
            row.status == "active"
            and row.expires_at is not None
            and row.expires_at <= _now()
        ):
            row.status = "expired"
            row.version += 1
            session.commit()
        if row.status != "active" or not hmac.compare_digest(
            row.secret_hash,
            sec.token_hash(raw_key),
        ):
            raise ServiceError(AUTH_REQUIRED, _AUTH_FAILED, status_code=401)
        tenant = session.get(Tenant, row.tenant_id)
        if tenant is None or tenant.status != "active":
            raise ServiceError(AUTH_REQUIRED, _AUTH_FAILED, status_code=401)
        if required_scope not in row.scopes:
            raise ServiceError(FORBIDDEN, "API key scope 不足", status_code=403)
        connection_ids = row.resource_scope.get("connection_ids")
        if not isinstance(connection_ids, list) or not all(
            isinstance(value, str) for value in connection_ids
        ):
            raise ServiceError(FORBIDDEN, "API key 资源范围无效", status_code=403)
        return {
            "tenant_id": row.tenant_id,
            "api_key_id": row.id,
            "connection_ids": tuple(connection_ids),
        }
