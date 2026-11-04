"""F11.01-A message template domain service."""

import hashlib
import json
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import db
from app.core.errors import RESOURCE_NOT_FOUND, STATE_CONFLICT
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.developer.models import IdempotencyRecord
from app.modules.identity.models import JobRun
from app.modules.identity.repository import created_at_cursor_page
from app.modules.identity.services import jobs as jobs_service
from app.modules.identity.services.common import ServiceError, now
from app.modules.message_templates.models import MessageTemplate

_NOT_FOUND = "消息模板不存在"


def _view(row: MessageTemplate) -> dict[str, Any]:
    return {
        "id": row.id,
        "connection_id": row.connection_id,
        "name": row.name,
        "locale": row.locale,
        "template_version": row.template_version,
        "approval": row.approval,
        "body_schema": row.body_schema,
        "version": row.version,
    }


def list_templates(
    tenant_id: str,
    *,
    connection_id: str | None,
    approval: str | None,
    locale: str | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    conditions = [MessageTemplate.tenant_id == tenant_id]
    if connection_id:
        conditions.append(MessageTemplate.connection_id == connection_id)
    if approval:
        conditions.append(MessageTemplate.approval == approval)
    if locale:
        conditions.append(MessageTemplate.locale == locale)
    with db.session() as session:
        rows, next_cursor = created_at_cursor_page(
            session,
            MessageTemplate,
            tenant_id,
            limit=limit,
            cursor=cursor,
            extra_conditions=conditions[1:],
            cursor_conditions=conditions[1:],
        )
        page = rows
        return [_view(row) for row in page], next_cursor


def get_template(tenant_id: str, template_id: str) -> dict[str, Any]:
    with db.session() as session:
        row = session.get(MessageTemplate, (tenant_id, template_id))
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        return _view(row)


def _sync_hash(connection_id: str) -> str:
    return hashlib.sha256(
        json.dumps(
            {"connection_id": connection_id},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def sync_templates(
    tenant_id: str,
    member_id: str,
    connection_id: str,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    request_hash = _sync_hash(connection_id)
    with db.session() as session:
        connection = session.execute(
            select(BusinessConnection)
            .where(
                BusinessConnection.tenant_id == tenant_id,
                BusinessConnection.id == connection_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if connection is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "连接不存在", status_code=404)
        provider = session.get(
            ProviderConfig,
            (tenant_id, connection.provider_config_id),
        )
        if provider is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "渠道配置不存在", status_code=404)

        existing = session.execute(
            select(IdempotencyRecord).where(
                IdempotencyRecord.tenant_id == tenant_id,
                IdempotencyRecord.actor_type == "member",
                IdempotencyRecord.actor_id == member_id,
                IdempotencyRecord.operation == "message_template.sync",
                IdempotencyRecord.key == idempotency_key,
            )
        ).scalar_one_or_none()
        if existing:
            if existing.request_hash != request_hash:
                raise ServiceError(STATE_CONFLICT, "幂等键已用于不同请求", status_code=409)
            job = jobs_service.get_job(tenant_id, existing.resource_id or "")
            return job, False

        # Evolution v2.3.7 实测 templates=unsupported；即使后续能力变为
        # supported，本切片也尚无供应商模板拉取器，只落明确失败作业，不伪造审批。
        error_code = (
            "PROVIDER_CAPABILITY_UNSUPPORTED"
            if _unsupported_capability(provider.capabilities)
            else "PROVIDER_TEMPLATE_SYNC_NOT_IMPLEMENTED"
        )
        run = JobRun(
            tenant_id=tenant_id,
            kind="message_template_sync",
            resource_type="connection",
            resource_id=connection_id,
            initiator_type="member",
            initiator_id=member_id,
            expected_resource_version=connection.version,
            status="failed",
            processed=1,
            succeeded=0,
            failed=1,
            attempt=1,
            error_code=error_code,
        )
        session.add(run)
        session.flush()
        session.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                actor_type="member",
                actor_id=member_id,
                operation="message_template.sync",
                key=idempotency_key,
                request_hash=request_hash,
                resource_id=run.id,
                http_status=202,
                expires_at=now() + timedelta(hours=24),
            )
        )
        try:
            session.commit()
        except IntegrityError as exc:
            # 同一幂等键并发用于不同连接时，连接行锁不能串行化两次请求。
            # 唯一键裁决后回读已提交记录：同 hash 重放，不同连接稳定返回 409。
            session.rollback()
            existing = session.execute(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.tenant_id == tenant_id,
                    IdempotencyRecord.actor_type == "member",
                    IdempotencyRecord.actor_id == member_id,
                    IdempotencyRecord.operation == "message_template.sync",
                    IdempotencyRecord.key == idempotency_key,
                )
            ).scalar_one_or_none()
            if existing is None:
                raise ServiceError(
                    STATE_CONFLICT,
                    "模板同步请求冲突",
                    status_code=409,
                ) from exc
            if existing.request_hash != request_hash:
                raise ServiceError(
                    STATE_CONFLICT,
                    "幂等键已用于不同请求",
                    status_code=409,
                ) from exc
            return jobs_service.get_job(tenant_id, existing.resource_id or ""), False
        return jobs_service.get_job(tenant_id, run.id), True


def _unsupported_capability(capabilities: dict[str, Any]) -> bool:
    return capabilities.get("templates") != "supported"
