"""F11.01-A message template domain service."""

import hashlib
import json
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import db
from app.core.errors import RESOURCE_NOT_FOUND
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.developer.idempotency import (
    find_idempotency_record,
    is_idempotency_scope_conflict,
)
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

        # Evolution v2.3.7 实测 templates=unsupported；即使后续能力变为
        # supported，本切片也尚无供应商模板拉取器，只落明确失败作业，不伪造审批。
        error_code = (
            "PROVIDER_CAPABILITY_UNSUPPORTED"
            if _unsupported_capability(provider.capabilities)
            else "PROVIDER_TEMPLATE_SYNC_NOT_IMPLEMENTED"
        )
        expected_version = connection.version
        for attempt in range(2):
            existing = find_idempotency_record(
                session,
                tenant_id=tenant_id,
                member_id=member_id,
                operation="message_template.sync",
                key=idempotency_key,
                request_hash=request_hash,
                conflict_message="幂等键已用于不同请求",
            )
            if existing is not None:
                job = jobs_service.get_job(tenant_id, existing.resource_id or "")
                return job, False
            run = JobRun(
                tenant_id=tenant_id,
                kind="message_template_sync",
                resource_type="connection",
                resource_id=connection_id,
                initiator_type="member",
                initiator_id=member_id,
                expected_resource_version=expected_version,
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
                if not is_idempotency_scope_conflict(exc):
                    raise
                existing = find_idempotency_record(
                    session,
                    tenant_id=tenant_id,
                    member_id=member_id,
                    operation="message_template.sync",
                    key=idempotency_key,
                    request_hash=request_hash,
                    conflict_message="幂等键已用于不同请求",
                    current=True,
                )
                if existing is not None:
                    job = jobs_service.get_job(tenant_id, existing.resource_id or "")
                    return job, False
                # 回读命中过期记录时 helper 已把它删除（还在本事务里）：必须先提交
                # 这次删除，否则重试会再次撞同一唯一键。删除后仅重试一次创建。
                session.commit()
                if attempt == 0:
                    continue
                # 重试一次后仍没有可回放的赢家：内部不一致不能伪装成 409，
                # 交回既有 5xx 处理。
                raise
            return jobs_service.get_job(tenant_id, run.id), True
        # 两轮循环要么返回、要么在 except 里抛出；到这里说明内部状态不一致。
        raise RuntimeError("message_template.sync 幂等重试预算耗尽但仍无赢家")


def _unsupported_capability(capabilities: dict[str, Any]) -> bool:
    return capabilities.get("templates") != "supported"
