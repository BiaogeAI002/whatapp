"""F19.01-A tenant branding candidate, validation and activation service."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import (
    IDEMPOTENCY_CONFLICT,
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VERSION_CONFLICT,
)
from app.modules.developer.models import IdempotencyRecord
from app.modules.identity import audit
from app.modules.identity.models import JobRun, Tenant
from app.modules.identity.services import jobs as jobs_service
from app.modules.identity.services.common import ServiceError, iso, now
from app.modules.settings.models import (
    ConfigurationHead,
    ConfigurationRevision,
    SettingEntry,
)
from app.modules.settings.registry import namespace_spec, validate_key

_NOT_FOUND = "配置不存在"
_REVISION_NOT_FOUND = "配置候选不存在"
_CURSOR_INVALID = "cursor 无效或已失效"
_CURSOR_VERSION = 1
_IDEMPOTENCY_TTL = timedelta(hours=24)


def _invalid(message: str, *, status_code: int = 422) -> ServiceError:
    code = INVALID_REQUEST if status_code == 400 else "VALIDATION_FAILED"
    return ServiceError(code, message, status_code=status_code)


def _conflict(message: str) -> ServiceError:
    return ServiceError(STATE_CONFLICT, message, status_code=409)


def _hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _head(
    session: Session,
    tenant_id: str,
    namespace: str,
    *,
    lock: bool = False,
) -> ConfigurationHead | None:
    statement = select(ConfigurationHead).where(
        ConfigurationHead.tenant_id == tenant_id,
        ConfigurationHead.namespace == namespace,
    )
    if lock:
        statement = statement.with_for_update()
    return session.execute(statement).scalar_one_or_none()


def _require_head(
    session: Session,
    tenant_id: str,
    namespace: str,
    *,
    lock: bool = False,
) -> ConfigurationHead:
    head = _head(session, tenant_id, namespace, lock=lock)
    if head is None:
        raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
    return head


def _revision(
    session: Session,
    tenant_id: str,
    namespace: str,
    candidate_version: int,
    *,
    lock: bool = False,
) -> ConfigurationRevision:
    statement = select(ConfigurationRevision).where(
        ConfigurationRevision.tenant_id == tenant_id,
        ConfigurationRevision.namespace == namespace,
        ConfigurationRevision.revision == candidate_version,
    )
    if lock:
        statement = statement.with_for_update()
    row = session.execute(statement).scalar_one_or_none()
    if row is None:
        raise ServiceError(
            RESOURCE_NOT_FOUND,
            _REVISION_NOT_FOUND,
            status_code=404,
        )
    return row


def _active_entries(session: Session, tenant_id: str, namespace: str) -> dict[str, str]:
    rows = session.execute(
        select(SettingEntry).where(
            SettingEntry.tenant_id == tenant_id,
            SettingEntry.namespace == namespace,
        )
    ).scalars()
    return {row.key: str(row.value) for row in rows}


def _namespace_view(
    session: Session,
    tenant_id: str,
    namespace: str,
) -> dict[str, Any]:
    spec = namespace_spec(namespace)
    head = _require_head(session, tenant_id, namespace)
    values = _active_entries(session, tenant_id, namespace)
    safe = spec.safe_view(values)
    return {
        "namespace": namespace,
        "active_revision": head.active_revision,
        "version": head.version,
        "entries": [{"key": key, "value": safe[key]} for key in spec.keys],
    }


def get_namespace(tenant_id: str, namespace: str) -> dict[str, Any]:
    namespace_spec(namespace)
    with db.session() as session:
        return _namespace_view(session, tenant_id, namespace)


def initialize_namespace_defaults(
    session: Session,
    tenant_id: str,
    tenant_name: str,
    tenant_description: str | None,
) -> None:
    spec = namespace_spec("branding")
    if _head(session, tenant_id, spec.namespace) is not None:
        return
    values = spec.defaults(tenant_name, tenant_description)
    revision = ConfigurationRevision(
        tenant_id=tenant_id,
        namespace=spec.namespace,
        revision=1,
        base_version=0,
        config_values=values,
        validation="passed",
        validation_errors=[],
        origin="initial",
        active=True,
        created_by=None,
        validated_at=now(),
    )
    session.add(revision)
    session.flush()
    session.add(
        ConfigurationHead(
            tenant_id=tenant_id,
            namespace=spec.namespace,
            active_revision=1,
            version=1,
        )
    )
    session.flush()
    session.add_all(
        [
            SettingEntry(
                tenant_id=tenant_id,
                namespace=spec.namespace,
                key=key,
                value=value,
            )
            for key, value in values.items()
        ]
    )


def _candidate_view(revision: ConfigurationRevision) -> dict[str, Any]:
    return {
        "candidate_version": revision.revision,
        "base_version": revision.base_version,
        "validation": revision.validation,
    }


def _revision_view(revision: ConfigurationRevision) -> dict[str, Any]:
    return {
        "candidate_version": revision.revision,
        "base_version": revision.base_version,
        "validation": revision.validation,
        "validation_errors": revision.validation_errors,
        "origin": revision.origin,
        "active": revision.active,
        "values": revision.config_values,
        "validation_job_id": revision.validation_job_id,
        "created_at": iso(revision.created_at),
        "version": revision.version,
    }


def _idempotency(
    session: Session,
    tenant_id: str,
    member_id: str,
    operation: str,
    key: str,
    request_hash: str,
    *,
    lock: bool = False,
) -> IdempotencyRecord | None:
    statement = select(IdempotencyRecord).where(
        IdempotencyRecord.tenant_id == tenant_id,
        IdempotencyRecord.actor_type == "member",
        IdempotencyRecord.actor_id == member_id,
        IdempotencyRecord.operation == operation,
        IdempotencyRecord.key == key,
    )
    if lock:
        statement = statement.with_for_update()
    row = session.execute(statement).scalar_one_or_none()
    if row is None:
        return None
    if row.expires_at <= now():
        session.delete(row)
        session.flush()
        return None
    if row.request_hash != request_hash:
        raise ServiceError(
            IDEMPOTENCY_CONFLICT,
            "幂等键已用于不同配置请求",
            status_code=409,
        )
    return row


def _record_idempotency(
    session: Session,
    *,
    tenant_id: str,
    member_id: str,
    operation: str,
    key: str,
    request_hash: str,
    revision_id: str,
    http_status: int = 201,
) -> None:
    session.add(
        IdempotencyRecord(
            tenant_id=tenant_id,
            actor_type="member",
            actor_id=member_id,
            operation=operation,
            key=key,
            request_hash=request_hash,
            resource_id=revision_id,
            http_status=http_status,
            expires_at=now() + _IDEMPOTENCY_TTL,
        )
    )


def _next_revision(session: Session, tenant_id: str, namespace: str) -> int:
    # Head 行锁只串行化配置写入；REPEATABLE READ 下普通 SELECT 仍可能读到
    # 事务开始时的旧最大版本。这里必须使用 current read，让后到事务看到前一个
    # 候选已提交的版本号，避免同 base 并发请求撞 revision 唯一键。
    current = session.execute(
        select(ConfigurationRevision.revision)
        .where(
            ConfigurationRevision.tenant_id == tenant_id,
            ConfigurationRevision.namespace == namespace,
        )
        .order_by(ConfigurationRevision.revision.desc())
        .limit(1)
        .with_for_update()
    ).scalar_one()
    return current + 1


def _new_revision(
    session: Session,
    *,
    tenant_id: str,
    namespace: str,
    member_id: str,
    base_version: int,
    values: dict[str, str],
    origin: str,
) -> ConfigurationRevision:
    revision = ConfigurationRevision(
        tenant_id=tenant_id,
        namespace=namespace,
        revision=_next_revision(session, tenant_id, namespace),
        base_version=base_version,
        config_values=values,
        validation="pending",
        validation_errors=[],
        origin=origin,
        active=False,
        created_by=member_id,
    )
    session.add(revision)
    session.flush()
    return revision


def create_candidate(
    tenant_id: str,
    member_id: str,
    namespace: str,
    key: str,
    value: str,
    *,
    expected_version: int,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    spec = namespace_spec(namespace)
    validate_key(spec, key)
    normalized = spec.normalize(key, value)
    request_hash = _hash(
        {
            "namespace": namespace,
            "key": key,
            "value": normalized,
            "expected_version": expected_version,
        }
    )
    with db.session() as session:
        head = _require_head(session, tenant_id, namespace, lock=True)
        existing = _idempotency(
            session,
            tenant_id,
            member_id,
            "settings.candidate_create",
            idempotency_key,
            request_hash,
            lock=True,
        )
        if existing is not None:
            row = session.get(ConfigurationRevision, (tenant_id, existing.resource_id))
            if row is None:
                raise _conflict("幂等候选结果已失效")
            return _candidate_view(row), False
        if head.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "版本不匹配，请重新读取", status_code=409)
        values = _active_entries(session, tenant_id, namespace)
        values[key] = normalized
        revision = _new_revision(
            session,
            tenant_id=tenant_id,
            namespace=namespace,
            member_id=member_id,
            base_version=head.version,
            values=spec.safe_view(values),
            origin="candidate",
        )
        _record_idempotency(
            session,
            tenant_id=tenant_id,
            member_id=member_id,
            operation="settings.candidate_create",
            key=idempotency_key,
            request_hash=request_hash,
            revision_id=revision.id,
        )
        audit.record_tenant_audit(
            session,
            tenant_id=tenant_id,
            actor_id=member_id,
            action="settings.candidate_create",
            resource_type="setting_revision",
            resource_id=revision.id,
            redacted_diff={
                "namespace": namespace,
                "changed_keys": [key],
                "base_version": head.version,
                "candidate_version": revision.revision,
            },
        )
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise _conflict("配置候选创建冲突") from exc
        return _candidate_view(revision), True


def validate_candidate(
    tenant_id: str,
    member_id: str,
    namespace: str,
    candidate_version: int,
    *,
    idempotency_key: str,
) -> dict[str, Any]:
    spec = namespace_spec(namespace)
    request_hash = _hash(
        {
            "namespace": namespace,
            "origin": "validate",
            "candidate_version": candidate_version,
        }
    )
    with db.session() as session:
        # 验证与候选创建共享 namespace head 锁：既避免验证幂等键并发穿透，
        # 也保证同租户配置写入按单一日志顺序提交。
        _require_head(session, tenant_id, namespace, lock=True)
        existing = _idempotency(
            session,
            tenant_id,
            member_id,
            "settings.validate",
            idempotency_key,
            request_hash,
            lock=True,
        )
        if existing is not None:
            existing_revision = session.get(
                ConfigurationRevision,
                (tenant_id, existing.resource_id),
            )
            if (
                existing_revision is None
                or existing_revision.validation_job_id is None
            ):
                raise _conflict("幂等验证结果已失效")
            existing_job = session.get(
                JobRun,
                (tenant_id, existing_revision.validation_job_id),
            )
            if existing_job is None:
                raise _conflict("验证作业引用已失效")
            return jobs_service._view(existing_job)
        revision = _revision(
            session,
            tenant_id,
            namespace,
            candidate_version,
            lock=True,
        )
        if revision.validation_job_id is not None:
            existing_job = session.get(
                JobRun,
                (tenant_id, revision.validation_job_id),
            )
            if existing_job is None:
                raise _conflict("验证作业引用已失效")
            _record_idempotency(
                session,
                tenant_id=tenant_id,
                member_id=member_id,
                operation="settings.validate",
                key=idempotency_key,
                request_hash=request_hash,
                revision_id=revision.id,
                http_status=202,
            )
            session.commit()
            return jobs_service._view(existing_job)
        if revision.validation != "pending":
            raise _conflict("初始或终态候选不能重新验证")
        errors = spec.validate(revision.config_values)
        revision.validation = "failed" if errors else "passed"
        revision.validation_errors = errors
        revision.validated_at = now()
        revision.version += 1
        completed_job = jobs_service.complete_job(
            session,
            tenant_id,
            member_id,
            kind="settings_validate",
            resource_type="setting_revision",
            resource_id=revision.id,
            expected_resource_version=revision.version - 1,
            result_resource_type="setting_revision",
            result_resource_id=revision.id,
        )
        revision.validation_job_id = completed_job["id"]
        _record_idempotency(
            session,
            tenant_id=tenant_id,
            member_id=member_id,
            operation="settings.validate",
            key=idempotency_key,
            request_hash=request_hash,
            revision_id=revision.id,
            http_status=202,
        )
        audit.record_tenant_audit(
            session,
            tenant_id=tenant_id,
            actor_id=member_id,
            action="settings.validate",
            resource_type="setting_revision",
            resource_id=revision.id,
            redacted_diff={
                "namespace": namespace,
                "candidate_version": revision.revision,
                "validation": revision.validation,
                "error_fields": sorted(
                    {error["field"] for error in revision.validation_errors}
                ),
            },
        )
        session.commit()
        return completed_job


def activate_candidate(
    tenant_id: str,
    member_id: str,
    namespace: str,
    candidate_version: int,
    *,
    expected_version: int,
) -> dict[str, Any]:
    spec = namespace_spec(namespace)
    with db.session() as session:
        head = _require_head(session, tenant_id, namespace, lock=True)
        if head.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "版本不匹配，请重新读取", status_code=409)
        revision = _revision(
            session,
            tenant_id,
            namespace,
            candidate_version,
            lock=True,
        )
        if (
            revision.validation != "passed"
            or revision.base_version != head.version
            or revision.origin == "initial"
        ):
            raise _conflict("候选未通过或已过期")
        session.execute(
            update(ConfigurationRevision)
            .where(
                ConfigurationRevision.tenant_id == tenant_id,
                ConfigurationRevision.namespace == namespace,
                ConfigurationRevision.active.is_(True),
            )
            .values(active=False, version=ConfigurationRevision.version + 1)
        )
        session.flush()
        revision.active = True
        revision.version += 1
        old_revision = head.active_revision
        head.active_revision = revision.revision
        head.version += 1
        values = spec.safe_view(revision.config_values)
        entries = {
            row.key: row
            for row in session.execute(
                select(SettingEntry)
                .where(
                    SettingEntry.tenant_id == tenant_id,
                    SettingEntry.namespace == namespace,
                )
                .with_for_update()
            ).scalars()
        }
        for key in spec.keys:
            row = entries[key]
            row.value = values[key]
            row.version += 1
        audit.record_tenant_audit(
            session,
            tenant_id=tenant_id,
            actor_id=member_id,
            action="settings.activate",
            resource_type="setting_revision",
            resource_id=revision.id,
            redacted_diff={
                "namespace": namespace,
                "old_active_revision": old_revision,
                "active_revision": revision.revision,
                "old_version": expected_version,
                "new_version": head.version,
            },
        )
        session.commit()
        return _namespace_view(session, tenant_id, namespace)


def restore_defaults(
    tenant_id: str,
    member_id: str,
    *,
    expected_version: int,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    spec = namespace_spec("branding")
    with db.session() as session:
        tenant = session.get(Tenant, tenant_id)
        if tenant is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "租户不存在", status_code=404)
        values = spec.defaults(tenant.name, tenant.description)
        request_hash = _hash(
            {
                "namespace": "branding",
                "origin": "defaults",
                "expected_version": expected_version,
                "tenant_name": tenant.name,
                "tenant_description": tenant.description,
            }
        )
        head = _require_head(session, tenant_id, "branding", lock=True)
        existing = _idempotency(
            session,
            tenant_id,
            member_id,
            "settings.defaults_create",
            idempotency_key,
            request_hash,
            lock=True,
        )
        if existing is not None:
            row = session.get(ConfigurationRevision, (tenant_id, existing.resource_id))
            if row is None:
                raise _conflict("幂等候选结果已失效")
            return _candidate_view(row), False
        if head.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "版本不匹配，请重新读取", status_code=409)
        revision = _new_revision(
            session,
            tenant_id=tenant_id,
            namespace="branding",
            member_id=member_id,
            base_version=head.version,
            values=values,
            origin="defaults",
        )
        _record_idempotency(
            session,
            tenant_id=tenant_id,
            member_id=member_id,
            operation="settings.defaults_create",
            key=idempotency_key,
            request_hash=request_hash,
            revision_id=revision.id,
        )
        audit.record_tenant_audit(
            session,
            tenant_id=tenant_id,
            actor_id=member_id,
            action="settings.defaults_create",
            resource_type="setting_namespace",
            resource_id=revision.id,
            redacted_diff={
                "namespace": "branding",
                "base_version": head.version,
                "candidate_version": revision.revision,
            },
        )
        session.commit()
        return _candidate_view(revision), True


def rollback_candidate(
    tenant_id: str,
    member_id: str,
    namespace: str,
    target_version: int,
    *,
    expected_version: int,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    spec = namespace_spec(namespace)
    request_hash = _hash(
        {
            "namespace": namespace,
            "origin": "rollback",
            "target_version": target_version,
            "expected_version": expected_version,
        }
    )
    with db.session() as session:
        head = _require_head(session, tenant_id, namespace, lock=True)
        existing = _idempotency(
            session,
            tenant_id,
            member_id,
            "settings.rollback_create",
            idempotency_key,
            request_hash,
            lock=True,
        )
        if existing is not None:
            row = session.get(ConfigurationRevision, (tenant_id, existing.resource_id))
            if row is None:
                raise _conflict("幂等候选结果已失效")
            return _candidate_view(row), False
        if head.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "版本不匹配，请重新读取", status_code=409)
        target = _revision(session, tenant_id, namespace, target_version)
        if target.validation != "passed" or target.revision == head.active_revision:
            raise _conflict("只能从非当前通过的修订创建回滚候选")
        revision = _new_revision(
            session,
            tenant_id=tenant_id,
            namespace=namespace,
            member_id=member_id,
            base_version=head.version,
            values=spec.safe_view(target.config_values),
            origin="rollback",
        )
        _record_idempotency(
            session,
            tenant_id=tenant_id,
            member_id=member_id,
            operation="settings.rollback_create",
            key=idempotency_key,
            request_hash=request_hash,
            revision_id=revision.id,
        )
        audit.record_tenant_audit(
            session,
            tenant_id=tenant_id,
            actor_id=member_id,
            action="settings.rollback_create",
            resource_type="setting_revision",
            resource_id=revision.id,
            redacted_diff={
                "namespace": namespace,
                "target_version": target_version,
                "base_version": head.version,
                "candidate_version": revision.revision,
            },
        )
        session.commit()
        return _candidate_view(revision), True


def get_revision(
    tenant_id: str,
    namespace: str,
    candidate_version: int,
) -> dict[str, Any]:
    namespace_spec(namespace)
    with db.session() as session:
        return _revision_view(
            _revision(session, tenant_id, namespace, candidate_version)
        )


def _cursor_fingerprint(tenant_id: str, namespace: str, limit: int) -> str:
    return _hash({"tenant_id": tenant_id, "namespace": namespace, "limit": limit})


def _encode_cursor(created_at: datetime, anchor_id: str, fingerprint: str) -> str:
    raw = json.dumps(
        {
            "v": _CURSOR_VERSION,
            "created_at": created_at.isoformat(),
            "anchor": anchor_id,
            "filters": fingerprint,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, str, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.b64decode(
            padded.encode("ascii"),
            altchars=b"-_",
            validate=True,
        )
        payload = json.loads(raw)
        created_at = datetime.fromisoformat(payload["created_at"])
        anchor = str(uuid.UUID(payload["anchor"]))
        fingerprint = payload["filters"]
        if payload.get("v") != _CURSOR_VERSION or not isinstance(fingerprint, str):
            raise ValueError
        return created_at, anchor, fingerprint
    except (
        binascii.Error,
        UnicodeDecodeError,
        ValueError,
        TypeError,
        KeyError,
        json.JSONDecodeError,
    ) as exc:
        raise _invalid(_CURSOR_INVALID, status_code=400) from exc


def list_revisions(
    tenant_id: str,
    namespace: str,
    *,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    namespace_spec(namespace)
    fingerprint = _cursor_fingerprint(tenant_id, namespace, limit)
    with db.session() as session:
        statement = select(ConfigurationRevision).where(
            ConfigurationRevision.tenant_id == tenant_id,
            ConfigurationRevision.namespace == namespace,
        )
        if cursor is not None:
            anchor_created, anchor_id, cursor_filters = _decode_cursor(cursor)
            if cursor_filters != fingerprint:
                raise _invalid(_CURSOR_INVALID, status_code=400)
            statement = statement.where(
                or_(
                    ConfigurationRevision.created_at < anchor_created,
                    and_(
                        ConfigurationRevision.created_at == anchor_created,
                        ConfigurationRevision.id < anchor_id,
                    ),
                )
            )
        rows = list(
            session.execute(
                statement.order_by(
                    ConfigurationRevision.created_at.desc(),
                    ConfigurationRevision.id.desc(),
                ).limit(limit + 1)
            ).scalars()
        )
        page = rows[:limit]
        next_cursor = (
            _encode_cursor(page[-1].created_at, page[-1].id, fingerprint)
            if len(rows) > limit and page
            else None
        )
        return (
            [
                {
                    "candidate_version": row.revision,
                    "base_version": row.base_version,
                    "validation": row.validation,
                    "origin": row.origin,
                    "active": row.active,
                    "error_count": len(row.validation_errors),
                    "created_at": iso(row.created_at),
                }
                for row in page
            ],
            next_cursor,
        )
