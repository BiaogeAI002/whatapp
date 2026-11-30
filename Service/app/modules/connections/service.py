"""Tenant-scoped API05 provider and connection operations."""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.sql.elements import ColumnElement

from app import db
from app.core.config import Settings
from app.core.errors import (
    AUTH_REQUIRED,
    INVALID_REQUEST,
    RESOURCE_IN_USE,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VERSION_CONFLICT,
)
from app.integrations.providers.base import ProviderAdapter, ProviderError
from app.modules.connections.models import (
    BusinessConnection,
    ConnectionAssignment,
    ConnectionEvent,
    ConnectionEventInbox,
    OnboardingIntent,
    ProviderConfig,
)
from app.modules.conversations.receipts import ingest_message_receipt
from app.modules.conversations.service import ingest_inbound_message
from app.modules.identity import audit
from app.modules.identity import security as sec
from app.modules.identity.models import JobRun, Membership, Organization, Tenant
from app.modules.identity.repository import created_at_cursor_page, permissions
from app.modules.identity.services.common import ServiceError, iso

_PROVIDER_NOT_FOUND = "渠道配置不存在"
_CONNECTION_NOT_FOUND = "连接不存在"
_PROVIDER_UNAVAILABLE = "provider 服务不可用"
_ASSIGNMENT_ACTIONS = {"connections.read", "messages.read", "messages.send"}
API_TEST_READ_CONNECTION_KIND = "api_test_read_connection"
REMOTE_DELETE_KIND = "connection_remote_delete"
_CONNECTION_JOB_KINDS = (
    "connection_check",
    "connection_revoke",
    API_TEST_READ_CONNECTION_KIND,
    REMOTE_DELETE_KIND,
)
REMOTE_DELETE_ERROR_CODES = frozenset(
    {
        "EXTERNAL_RESULT_UNKNOWN",
        "PROVIDER_REJECTED",
        "PROVIDER_CAPABILITY_UNSUPPORTED",
        "INITIATOR_PERMISSION_REVOKED",
        "CONNECTION_VERSION_CHANGED",
        "CONNECTION_NOT_REVOKED",
        "CONNECTION_NOT_FOUND",
    }
)
_CONNECTION_JOB_LEASE_SECONDS = 60
_CONNECTION_CHECK_MAX_ATTEMPTS = 5


@dataclass(frozen=True)
class ConnectionJobClaim:
    tenant_id: str
    job_id: str
    connection_id: str
    generation: int
    kind: str
    instance: str
    expected_connection_version: int
    attempt: int
    capability: str = "unverified"


class _ConnectionJobRejected(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _secret_configured(settings: Settings) -> bool:
    return bool(settings.evolution_base_url and settings.evolution_api_key)


def _provider_view(row: ProviderConfig, settings: Settings) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "provider": row.provider,
        "enabled": row.enabled,
        "secret_configured": _secret_configured(settings),
        "capabilities": row.capabilities,
    }


def _remote_delete_capability(session, connection: BusinessConnection) -> str:
    provider = session.get(
        ProviderConfig,
        (connection.tenant_id, connection.provider_config_id),
    )
    if provider is None:
        return "unverified"
    capability = str(
        effective_capabilities(provider).get("remote_delete", "unverified")
    )
    if capability not in {"supported", "unsupported", "unverified"}:
        return "unverified"
    return capability


def _remote_delete_view(session, connection: BusinessConnection) -> dict[str, Any]:
    """state 由能力 + 最近一条 connection_remote_delete Job 派生，不新增列。"""

    capability = _remote_delete_capability(session, connection)
    job = session.execute(
        select(JobRun)
        .where(
            JobRun.tenant_id == connection.tenant_id,
            JobRun.kind == REMOTE_DELETE_KIND,
            JobRun.resource_type == "connection",
            JobRun.resource_id == connection.id,
        )
        .order_by(JobRun.created_at.desc(), JobRun.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if capability != "supported":
        state = "unsupported"
    elif job is None:
        state = "not_requested"
    elif job.status in {"pending", "running"}:
        state = "pending"
    elif job.status == "succeeded":
        state = "reclaimed"
    elif job.error_code == "EXTERNAL_RESULT_UNKNOWN":
        state = "unknown"
    elif job.error_code == "PROVIDER_CAPABILITY_UNSUPPORTED":
        state = "unsupported"
    else:
        state = "rejected"
    terminal = job is not None and job.status in {"succeeded", "failed"}
    error_code = job.error_code if job is not None else None
    return {
        "state": state,
        "capability": capability,
        "job_id": job.id if job is not None else None,
        "attempted_at": iso(job.created_at) if job is not None else None,
        "finished_at": iso(job.updated_at) if terminal else None,
        "error_code": (
            error_code if error_code in REMOTE_DELETE_ERROR_CODES else None
        ),
    }


def _connection_view(
    session,
    row: BusinessConnection,
    organization_ids: list[str],
) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "provider": row.provider,
        "provider_config_id": row.provider_config_id,
        "organization_ids": organization_ids,
        "phone_e164": row.phone_e164,
        "status": row.status,
        "note": row.note,
        "authorized_at": iso(row.authorized_at) if row.authorized_at else None,
        "last_checked_at": iso(row.last_checked_at) if row.last_checked_at else None,
        "last_error_code": row.last_error_code,
        "version": row.version,
        "remote_delete": _remote_delete_view(session, row),
    }


def list_provider_configs(
    tenant_id: str, *, limit: int, cursor: str | None, settings: Settings
) -> tuple[list[dict[str, Any]], str | None]:
    with db.session() as session:
        rows, next_cursor = created_at_cursor_page(
            session, ProviderConfig, tenant_id, limit=limit, cursor=cursor
        )
        return [_provider_view(row, settings) for row in rows], next_cursor


def create_provider_config(
    tenant_id: str, *, name: str, provider: str, settings: Settings
) -> dict[str, Any]:
    with db.session() as session:
        duplicate = session.execute(
            select(ProviderConfig.id).where(
                ProviderConfig.tenant_id == tenant_id,
                ProviderConfig.name == name,
            )
        ).scalar_one_or_none()
        if duplicate is not None:
            raise ServiceError(STATE_CONFLICT, "渠道配置名称已存在", status_code=409)
        configured = _secret_configured(settings)
        row = ProviderConfig(
            tenant_id=tenant_id,
            provider=provider,
            name=name,
            secret_ref="env:EVOLUTION_API_KEY" if configured else None,
            capabilities={"messaging": "unverified"},
            enabled=configured,
        )
        session.add(row)
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise ServiceError(STATE_CONFLICT, "渠道配置名称已存在", status_code=409) from exc
        return _provider_view(row, settings)


def delete_provider_config(tenant_id: str, provider_id: str) -> None:
    with db.session() as session:
        row = session.execute(
            select(ProviderConfig).where(
                ProviderConfig.tenant_id == tenant_id, ProviderConfig.id == provider_id
            )
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _PROVIDER_NOT_FOUND, status_code=404)
        dependency = session.execute(
            select(BusinessConnection.id).where(
                BusinessConnection.tenant_id == tenant_id,
                BusinessConnection.provider_config_id == provider_id,
            ).limit(1)
        ).scalar_one_or_none()
        if dependency is not None:
            raise ServiceError(RESOURCE_IN_USE, "渠道配置仍被连接使用", status_code=409)
        session.delete(row)
        session.commit()


def _organization_ids(
    session, tenant_id: str, connection_ids: list[str]
) -> dict[str, list[str]]:
    if not connection_ids:
        return {}
    rows = session.execute(
        select(
            ConnectionAssignment.connection_id,
            ConnectionAssignment.organization_id,
        ).where(
            ConnectionAssignment.tenant_id == tenant_id,
            ConnectionAssignment.connection_id.in_(connection_ids),
        )
    ).all()
    result: dict[str, list[str]] = {}
    for connection_id, organization_id in rows:
        result.setdefault(connection_id, []).append(organization_id)
    return result


def list_connections(
    tenant_id: str,
    *,
    q: str | None,
    status: str | None,
    organization_id: str | None,
    allowed_connection_ids: tuple[str, ...] | None = None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    conditions: list[ColumnElement[bool]] = []
    if allowed_connection_ids is not None:
        conditions.append(BusinessConnection.id.in_(allowed_connection_ids))
    if q:
        conditions.append(BusinessConnection.name.like(f"%{q}%"))
    if status:
        conditions.append(BusinessConnection.status == status)
    with db.session() as session:
        if organization_id:
            conditions.append(
                BusinessConnection.id.in_(
                    select(ConnectionAssignment.connection_id).where(
                        ConnectionAssignment.tenant_id == tenant_id,
                        ConnectionAssignment.organization_id == organization_id,
                    )
                )
            )
        rows, next_cursor = created_at_cursor_page(
            session,
            BusinessConnection,
            tenant_id,
            limit=limit,
            cursor=cursor,
            extra_conditions=conditions,
        )
        ids = [row.id for row in rows]
        orgs = _organization_ids(session, tenant_id, ids)
        return [
            _connection_view(session, row, orgs.get(row.id, []))
            for row in rows
        ], next_cursor


def get_connection(
    tenant_id: str,
    connection_id: str,
    *,
    allowed_connection_ids: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    with db.session() as session:
        conditions = [
            BusinessConnection.tenant_id == tenant_id,
            BusinessConnection.id == connection_id,
        ]
        if allowed_connection_ids is not None:
            conditions.append(BusinessConnection.id.in_(allowed_connection_ids))
        row = session.execute(select(BusinessConnection).where(*conditions)).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _CONNECTION_NOT_FOUND, status_code=404)
        orgs = _organization_ids(session, tenant_id, [row.id])
        return _connection_view(session, row, orgs.get(row.id, []))


def create_connection(
    tenant_id: str,
    *,
    name: str,
    provider_config_id: str,
) -> dict[str, Any]:
    with db.session() as session:
        provider = session.execute(
            select(ProviderConfig).where(
                ProviderConfig.tenant_id == tenant_id,
                ProviderConfig.id == provider_config_id,
            )
        ).scalar_one_or_none()
        if provider is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _PROVIDER_NOT_FOUND, status_code=404)
        connection = BusinessConnection(
            tenant_id=tenant_id,
            provider_config_id=provider.id,
            provider=provider.provider,
            name=name,
            status="pending_authorization",
        )
        session.add(connection)
        session.flush()
        session.add(
            ConnectionEvent(
                tenant_id=tenant_id,
                connection_id=connection.id,
                occurred_at=_now(),
                from_state=None,
                to_state="pending_authorization",
                reason_code="created",
            )
        )
        session.commit()
        return _connection_view(session, connection, [])


def _assignment_view(row: ConnectionAssignment) -> dict[str, Any]:
    return {
        "id": row.id,
        "connection_id": row.connection_id,
        "organization_id": row.organization_id,
        "actions": row.permissions,
        "version": row.version,
    }


def assign_connection(
    tenant_id: str,
    connection_id: str,
    *,
    organization_id: str,
    actions: list[str],
) -> dict[str, Any]:
    invalid = set(actions) - _ASSIGNMENT_ACTIONS
    if invalid:
        raise ServiceError(
            INVALID_REQUEST, f"不支持的连接动作: {sorted(invalid)}", status_code=400
        )
    with db.session() as session:
        connection = session.execute(
            select(BusinessConnection).where(
                BusinessConnection.tenant_id == tenant_id,
                BusinessConnection.id == connection_id,
            )
        ).scalar_one_or_none()
        if connection is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _CONNECTION_NOT_FOUND, status_code=404)
        organization = session.execute(
            select(Organization).where(
                Organization.tenant_id == tenant_id,
                Organization.id == organization_id,
            )
        ).scalar_one_or_none()
        if organization is None:
            raise ServiceError(RESOURCE_NOT_FOUND, "组织不存在", status_code=404)
        row = session.execute(
            select(ConnectionAssignment).where(
                ConnectionAssignment.tenant_id == tenant_id,
                ConnectionAssignment.connection_id == connection_id,
                ConnectionAssignment.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if row is None:
            row = ConnectionAssignment(
                tenant_id=tenant_id,
                connection_id=connection_id,
                organization_id=organization_id,
                permissions=actions,
            )
            session.add(row)
        else:
            row.permissions = actions
            row.version += 1
        session.commit()
        return _assignment_view(row)


def effective_capabilities(provider: ProviderConfig) -> dict[str, str]:
    """读侧补 `send_media`/`send_template` 默认 `unverified`（fail-closed），不回写数据库。

    存量 `capabilities` JSON 可能没有这些键；发送门禁判 `!= "supported"`，
    所以缺键与 `unverified` 同义。这里补默认只为了视图与发送路径拿到显式值。
    """
    capabilities = dict(provider.capabilities or {})
    capabilities.setdefault("send_media", "unverified")
    capabilities.setdefault("send_template", "unverified")
    capabilities.setdefault("remote_delete", "unverified")
    return capabilities


def get_connection_capabilities(tenant_id: str, connection_id: str) -> dict[str, str]:
    with db.session() as session:
        connection = session.execute(
            select(BusinessConnection).where(
                BusinessConnection.tenant_id == tenant_id,
                BusinessConnection.id == connection_id,
            )
        ).scalar_one_or_none()
        if connection is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _CONNECTION_NOT_FOUND, status_code=404)
        provider = session.get(ProviderConfig, (tenant_id, connection.provider_config_id))
        if provider is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _PROVIDER_NOT_FOUND, status_code=404)
        return effective_capabilities(provider)


def list_connection_events(
    tenant_id: str,
    connection_id: str,
    *,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    with db.session() as session:
        connection = session.execute(
            select(BusinessConnection.id).where(
                BusinessConnection.tenant_id == tenant_id,
                BusinessConnection.id == connection_id,
            )
        ).scalar_one_or_none()
        if connection is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _CONNECTION_NOT_FOUND, status_code=404)
        rows, next_cursor = created_at_cursor_page(
            session,
            ConnectionEvent,
            tenant_id,
            limit=limit,
            cursor=cursor,
            extra_conditions=[ConnectionEvent.connection_id == connection_id],
        )
        return [
            {
                "id": row.id,
                "occurred_at": iso(row.occurred_at),
                "from_state": row.from_state,
                "to_state": row.to_state,
                "reason_code": row.reason_code,
            }
            for row in rows
        ], next_cursor


def _job_view(run: JobRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "kind": run.kind,
        "status": run.status,
        "processed": run.processed,
        "succeeded": run.succeeded,
        "failed": run.failed,
        "resource": {
            "type": run.resource_type,
            "id": run.resource_id,
            "url": f"/api/v1/connections/{run.resource_id}",
        },
        "result_resource": None,
        "error_code": run.error_code,
        "created_at": iso(run.created_at),
        "status_url": f"/api/v1/jobs/{run.id}",
        "version": run.version,
        "retry_of_job_id": run.retry_of_job_id,
    }


def _enqueue_job(
    session,
    connection: BusinessConnection,
    *,
    initiator_id: str,
    kind: str,
) -> JobRun:
    run = JobRun(
        tenant_id=connection.tenant_id,
        kind=kind,
        resource_type="connection",
        resource_id=connection.id,
        initiator_type="member",
        initiator_id=initiator_id,
        expected_resource_version=connection.version,
        processed=0,
        succeeded=0,
        failed=0,
        status="pending",
        attempt=0,
    )
    session.add(run)
    session.flush()
    return run


def _claim_next_connection_job(
    tenant_id: str,
    connection_id: str,
    *,
    now: datetime | None = None,
) -> ConnectionJobClaim | bool:
    """Commit one due check/revoke claim and return its provider-call token."""

    current = now or _now()
    with db.session() as session:
        run = session.execute(
            select(JobRun)
            .where(
                JobRun.tenant_id == tenant_id,
                JobRun.resource_type == "connection",
                JobRun.resource_id == connection_id,
                JobRun.kind.in_(_CONNECTION_JOB_KINDS),
                or_(
                    JobRun.status == "pending",
                    and_(
                        JobRun.status == "retrying",
                        or_(
                            JobRun.next_retry_at.is_(None),
                            JobRun.next_retry_at <= current,
                        ),
                    ),
                    and_(
                        JobRun.status == "running",
                        JobRun.lease_until.is_not(None),
                        JobRun.lease_until <= current,
                    ),
                ),
            )
            .order_by(JobRun.created_at, JobRun.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        ).scalar_one_or_none()
        if run is None:
            return False

        connection = session.execute(
            select(BusinessConnection)
            .where(
                BusinessConnection.tenant_id == tenant_id,
                BusinessConnection.id == connection_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if connection is None:
            _fail_connection_job(
                run,
                current=current,
                error_code="CONNECTION_NOT_FOUND",
            )
            session.commit()
            return True

        active_job_id = session.execute(
            select(JobRun.id)
            .where(
                JobRun.tenant_id == tenant_id,
                JobRun.resource_type == "connection",
                JobRun.resource_id == connection_id,
                JobRun.status == "running",
                JobRun.id != run.id,
                JobRun.lease_until.is_not(None),
                JobRun.lease_until > current,
            )
            .limit(1)
        ).scalar_one_or_none()
        if active_job_id is not None:
            return False

        if run.status == "running" and run.kind in {
            "connection_revoke",
            REMOTE_DELETE_KIND,
        }:
            # 过期 running / worker 死亡：绝不再调一次 provider；远端回收结果不可验证。
            if run.kind == REMOTE_DELETE_KIND:
                # 已领取且可能已调用 provider：收束为 unknown 前同一事务记审计。
                _record_remote_delete_audit(
                    session,
                    run,
                    outcome="unknown",
                    capability=_remote_delete_capability(session, connection),
                )
            _fail_connection_job(
                run,
                current=current,
                error_code="EXTERNAL_RESULT_UNKNOWN",
                connection=None if run.kind == REMOTE_DELETE_KIND else connection,
            )
            run.lease_generation += 1
            session.commit()
            return True

        run.lease_generation += 1
        try:
            _require_connection_job_actor(session, run, connection)
            _require_connection_job_state(
                run,
                connection,
            )
        except _ConnectionJobRejected as exc:
            _fail_connection_job(
                run,
                current=current,
                error_code=exc.code,
                connection=(
                    None if run.kind == API_TEST_READ_CONNECTION_KIND else connection
                ),
            )
            session.commit()
            return True

        if (
            run.kind == REMOTE_DELETE_KIND
            and _remote_delete_capability(session, connection) != "supported"
        ):
            _fail_connection_job(
                run,
                current=current,
                error_code="PROVIDER_CAPABILITY_UNSUPPORTED",
            )
            session.commit()
            return True

        if run.kind == "connection_revoke" and connection.status == "revoked":
            _succeed_connection_job_without_provider(run, connection, current)
            session.commit()
            return True

        if run.attempt >= _CONNECTION_CHECK_MAX_ATTEMPTS:
            _fail_connection_job(
                run,
                current=current,
                error_code="PROVIDER_RETRY_EXHAUSTED",
                connection=(
                    None if run.kind == API_TEST_READ_CONNECTION_KIND else connection
                ),
            )
            run.lease_generation += 1
            session.commit()
            return True

        run.status = "running"
        run.attempt += 1
        run.lease_until = current + timedelta(seconds=_CONNECTION_JOB_LEASE_SECONDS)
        run.next_retry_at = None
        run.error_code = None
        run.updated_at = current
        run.version += 1
        session.commit()
        return ConnectionJobClaim(
            tenant_id=tenant_id,
            job_id=run.id,
            connection_id=connection_id,
            generation=run.lease_generation,
            kind=run.kind,
            instance=connection.external_business_id or "",
            expected_connection_version=run.expected_resource_version,
            attempt=run.attempt,
            capability=(
                _remote_delete_capability(session, connection)
                if run.kind == REMOTE_DELETE_KIND
                else "unverified"
            ),
        )


def _require_connection_job_actor(
    session,
    run: JobRun,
    connection: BusinessConnection,
) -> None:
    tenant = session.get(Tenant, run.tenant_id)
    # API 入队时的授权不延续到后台执行；停用或到期租户不能继续调用 provider。
    if (
        tenant is None
        or tenant.status != "active"
        or (tenant.expires_at is not None and tenant.expires_at <= _now())
        or run.initiator_type != "member"
    ):
        raise _ConnectionJobRejected("INITIATOR_PERMISSION_REVOKED")
    member = session.get(Membership, (run.tenant_id, run.initiator_id))
    if run.kind == API_TEST_READ_CONNECTION_KIND:
        tenant = session.get(Tenant, run.tenant_id)
        required_permissions = {"api_keys.read", "connections.read"}
        current_permissions = permissions(session, run.tenant_id, run.initiator_id)
        if (
            tenant is None
            or tenant.status != "active"
            or member is None
            or member.status != "active"
            or not required_permissions.issubset(current_permissions)
        ):
            raise _ConnectionJobRejected("INITIATOR_PERMISSION_REVOKED")
        return
    required_permission = (
        "connections.update"
        if run.kind == "connection_check"
        else "connections.revoke"
    )
    if (
        member is None
        or member.status != "active"
        or required_permission not in permissions(
            session, run.tenant_id, run.initiator_id
        )
    ):
        raise _ConnectionJobRejected("INITIATOR_PERMISSION_REVOKED")


def _require_connection_job_state(
    run: JobRun,
    connection: BusinessConnection,
) -> None:
    if run.kind in {"connection_check", API_TEST_READ_CONNECTION_KIND}:
        if connection.version != run.expected_resource_version:
            raise _ConnectionJobRejected("CONNECTION_VERSION_CHANGED")
        if run.kind == API_TEST_READ_CONNECTION_KIND:
            if connection.status != "active" or not connection.external_business_id:
                raise _ConnectionJobRejected("CONNECTION_STATE_INVALID")
            return
        if connection.status not in {
            "pending_authorization",
            "verifying",
            "active",
            "degraded",
        }:
            raise _ConnectionJobRejected("CONNECTION_STATE_INVALID")
        return
    if run.kind == REMOTE_DELETE_KIND:
        if connection.status != "revoked":
            raise _ConnectionJobRejected("CONNECTION_NOT_REVOKED")
        if connection.version != run.expected_resource_version:
            raise _ConnectionJobRejected("CONNECTION_VERSION_CHANGED")
        return
    if connection.status not in {"disabled", "revoked"}:
        raise _ConnectionJobRejected("CONNECTION_STATE_INVALID")


def _succeed_connection_job_without_provider(
    run: JobRun,
    connection: BusinessConnection,
    current: datetime,
) -> None:
    run.status = "succeeded"
    run.processed = 1
    run.succeeded = 1
    run.lease_until = None
    run.next_retry_at = None
    run.error_code = None
    run.updated_at = current
    run.version += 1
    connection.last_error_code = None
    connection.updated_at = current
    connection.version += 1


def _fail_connection_job(
    run: JobRun,
    *,
    current: datetime,
    error_code: str,
    connection: BusinessConnection | None = None,
) -> None:
    run.status = "failed"
    run.processed = 1
    run.failed += 1
    run.lease_until = None
    run.next_retry_at = None
    run.error_code = error_code
    run.updated_at = current
    run.version += 1
    if connection is not None:
        connection.last_error_code = error_code
        connection.updated_at = current
        connection.version += 1


def _record_remote_delete_audit(
    session,
    run: JobRun,
    *,
    outcome: str,
    capability: str,
) -> None:
    """只在实际调用 provider 删除的终态写审计；守卫失败不写。"""

    # 发起成员已删除时审计 actor 外键无法满足：明确跳过，不伪造 system actor。
    if session.get(Membership, (run.tenant_id, run.initiator_id)) is None:
        return
    audit.record_tenant_audit(
        session,
        tenant_id=run.tenant_id,
        actor_id=run.initiator_id,
        action="connection.remote_delete",
        resource_type="connection",
        resource_id=run.resource_id,
        result="success" if outcome == "reclaimed" else "failure",
        redacted_diff={"outcome": outcome, "capability": capability},
        trace_id=f"connection-remote-delete:{run.id}",
    )


def _finish_connection_claim(
    claim: ConnectionJobClaim,
    *,
    outcome: str,
    provider_state: str | None = None,
    error_code: str | None = None,
) -> bool:
    """Commit a provider result only when the claim generation is still current."""

    current = _now()
    with db.session() as session:
        run = session.execute(
            select(JobRun)
            .where(
                JobRun.tenant_id == claim.tenant_id,
                JobRun.id == claim.job_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if (
            run is None
            or run.status != "running"
            or run.lease_generation != claim.generation
        ):
            return False
        connection = session.execute(
            select(BusinessConnection)
            .where(
                BusinessConnection.tenant_id == claim.tenant_id,
                BusinessConnection.id == claim.connection_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if connection is None:
            _fail_connection_job(
                run,
                current=current,
                error_code="CONNECTION_NOT_FOUND",
            )
            session.commit()
            return True

        if (
            claim.kind in {"connection_check", API_TEST_READ_CONNECTION_KIND}
            and connection.version != claim.expected_connection_version
        ):
            _fail_connection_job(
                run,
                current=current,
                error_code="CONNECTION_VERSION_CHANGED",
            )
            session.commit()
            return True

        if outcome == "succeeded":
            if claim.kind == "connection_check":
                _apply_provider_check(
                    session,
                    connection,
                    provider_state or "",
                    current,
                )
            elif claim.kind == "connection_revoke":
                if connection.status != "revoked":
                    _transition(session, connection, "revoked", "provider_logout")
                    connection.version += 1
                connection.last_error_code = None
                connection.updated_at = current
                # 只有 logout 明确成功且连接已 revoked 后，才可能入队远端删除。
                if _remote_delete_capability(session, connection) == "supported":
                    _enqueue_job(
                        session,
                        connection,
                        initiator_id=run.initiator_id,
                        kind=REMOTE_DELETE_KIND,
                    )
            elif claim.kind == REMOTE_DELETE_KIND:
                _record_remote_delete_audit(
                    session,
                    run,
                    outcome="reclaimed",
                    capability=claim.capability,
                )
            else:
                # 开发者只读测试只证明 provider 可读；连接事实和健康时间保持原样。
                run.result_resource_type = "connection"
                run.result_resource_id = connection.id
            run.status = "succeeded"
            run.processed = 1
            run.succeeded = 1
            run.error_code = None
            run.lease_until = None
            run.next_retry_at = None
            run.updated_at = current
            run.version += 1
        elif claim.kind == REMOTE_DELETE_KIND:
            code = error_code or "EXTERNAL_RESULT_UNKNOWN"
            _record_remote_delete_audit(
                session,
                run,
                outcome="rejected" if code == "PROVIDER_REJECTED" else "unknown",
                capability=claim.capability,
            )
            # 删除结果不改变连接状态、不复活 active、不回退 revoked。
            _fail_connection_job(run, current=current, error_code=code)
        else:
            _fail_connection_job(
                run,
                current=current,
                error_code=error_code or "EXTERNAL_RESULT_UNKNOWN",
                connection=connection,
            )
        session.commit()
        return True


def _apply_provider_check(
    session,
    connection: BusinessConnection,
    provider_state: str,
    current: datetime,
) -> None:
    if provider_state not in {"open", "active", "connecting", "close"}:
        raise ProviderError("provider_invalid_status")
    if provider_state in {"open", "active"}:
        if connection.status in {"pending_authorization", "verifying"}:
            _transition(session, connection, "verifying", "provider_check")
        if connection.status in {"verifying", "degraded"}:
            _transition(session, connection, "active", "provider_check_ok")
    elif provider_state in {"connecting", "close"}:
        if connection.status in {"active", "degraded"}:
            _transition(
                session,
                connection,
                "degraded",
                "provider_check_degraded",
            )
        elif connection.status in {"pending_authorization", "verifying"}:
            _transition(
                session,
                connection,
                "verifying",
                "provider_check_pending",
            )
    connection.last_checked_at = current
    connection.last_error_code = None
    connection.updated_at = current
    connection.version += 1


def check_connection(
    tenant_id: str, connection_id: str, *, initiator_id: str
) -> dict[str, Any]:
    with db.session() as session:
        connection = session.execute(
            select(BusinessConnection).where(
                BusinessConnection.tenant_id == tenant_id,
                BusinessConnection.id == connection_id,
            )
        ).scalar_one_or_none()
        if connection is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _CONNECTION_NOT_FOUND, status_code=404)
        run = _enqueue_job(
            session, connection, initiator_id=initiator_id, kind="connection_check"
        )
        session.commit()
        return _job_view(run)


def create_read_connection_api_test(
    tenant_id: str, connection_id: str, *, initiator_id: str
) -> dict[str, Any]:
    with db.session() as session:
        connection = session.execute(
            select(BusinessConnection).where(
                BusinessConnection.tenant_id == tenant_id,
                BusinessConnection.id == connection_id,
            )
        ).scalar_one_or_none()
        if connection is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _CONNECTION_NOT_FOUND, status_code=404)
        if connection.status != "active" or not connection.external_business_id:
            raise ServiceError(STATE_CONFLICT, "连接当前不可执行只读测试", status_code=409)
        run = _enqueue_job(
            session,
            connection,
            initiator_id=initiator_id,
            kind=API_TEST_READ_CONNECTION_KIND,
        )
        session.commit()
        return _job_view(run)


def revoke_connection(
    tenant_id: str, connection_id: str, *, initiator_id: str
) -> dict[str, Any]:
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
            raise ServiceError(RESOURCE_NOT_FOUND, _CONNECTION_NOT_FOUND, status_code=404)
        if connection.status in {"revoked", "archived"}:
            raise ServiceError(STATE_CONFLICT, "连接已撤销或归档", status_code=409)
        _transition(session, connection, "disabled", "admin_revoke")
        connection.version += 1
        run = _enqueue_job(
            session, connection, initiator_id=initiator_id, kind="connection_revoke"
        )
        session.commit()
        return _job_view(run)


def archive_connection(tenant_id: str, connection_id: str) -> dict[str, Any]:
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
            raise ServiceError(RESOURCE_NOT_FOUND, _CONNECTION_NOT_FOUND, status_code=404)
        if connection.status not in {"disabled", "revoked", "error"}:
            raise ServiceError(STATE_CONFLICT, "连接当前不可归档", status_code=409)
        _transition(session, connection, "archived", "admin_archive")
        connection.version += 1
        session.commit()
        orgs = _organization_ids(session, tenant_id, [connection.id])
        return _connection_view(session, connection, orgs.get(connection.id, []))


def process_next_connection_job(
    tenant_id: str,
    connection_id: str,
    *,
    settings: Settings,
    adapter: ProviderAdapter,
) -> bool:
    """Claim one connection Job, call the provider, then commit by generation."""

    del settings
    claim = _claim_next_connection_job(tenant_id, connection_id)
    if not isinstance(claim, ConnectionJobClaim):
        return claim
    try:
        if claim.kind in {"connection_check", API_TEST_READ_CONNECTION_KIND}:
            provider_state = adapter.fetch_status(claim.instance)
            if provider_state not in {"open", "active", "connecting", "close"}:
                raise ProviderError("provider_invalid_status")
            return _finish_connection_claim(
                claim,
                outcome="succeeded",
                provider_state=provider_state,
            )
        if claim.kind == REMOTE_DELETE_KIND:
            confirmed = adapter.delete_instance(claim.instance)
            return _finish_connection_claim(
                claim,
                outcome="succeeded" if confirmed else "failed",
                error_code=None if confirmed else "EXTERNAL_RESULT_UNKNOWN",
            )
        adapter.revoke_session(claim.instance)
        return _finish_connection_claim(claim, outcome="succeeded")
    except ProviderError as exc:
        return _finish_provider_failure(claim, exc)


def _finish_provider_failure(
    claim: ConnectionJobClaim,
    exc: ProviderError,
) -> bool:
    current = _now()
    with db.session() as session:
        run = session.execute(
            select(JobRun)
            .where(
                JobRun.tenant_id == claim.tenant_id,
                JobRun.id == claim.job_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if (
            run is None
            or run.status != "running"
            or run.lease_generation != claim.generation
        ):
            return False
        connection = session.execute(
            select(BusinessConnection)
            .where(
                BusinessConnection.tenant_id == claim.tenant_id,
                BusinessConnection.id == claim.connection_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if connection is None:
            _fail_connection_job(
                run,
                current=current,
                error_code="CONNECTION_NOT_FOUND",
            )
            session.commit()
            return True
        if claim.kind == REMOTE_DELETE_KIND:
            if _provider_failure_is_definite_rejection(exc):
                code, outcome = "PROVIDER_REJECTED", "rejected"
            else:
                code, outcome = "EXTERNAL_RESULT_UNKNOWN", "unknown"
            _record_remote_delete_audit(
                session,
                run,
                outcome=outcome,
                capability=claim.capability,
            )
            _fail_connection_job(run, current=current, error_code=code)
            session.commit()
            return True

        definite_rejection = _provider_failure_is_definite_rejection(exc)
        if (
            claim.kind in {"connection_check", API_TEST_READ_CONNECTION_KIND}
            and not definite_rejection
        ):
            if claim.attempt >= _CONNECTION_CHECK_MAX_ATTEMPTS:
                _fail_connection_job(
                    run,
                    current=current,
                    error_code="PROVIDER_RETRY_EXHAUSTED",
                    connection=(
                        None
                        if claim.kind == API_TEST_READ_CONNECTION_KIND
                        else connection
                    ),
                )
            else:
                run.status = "retrying"
                run.failed += 1
                run.lease_until = None
                run.next_retry_at = current + timedelta(minutes=1)
                run.error_code = "PROVIDER_RETRY_PENDING"
                run.updated_at = current
                run.version += 1
        elif definite_rejection:
            _fail_connection_job(
                run,
                current=current,
                error_code="PROVIDER_REJECTED",
                connection=(
                    None if claim.kind == API_TEST_READ_CONNECTION_KIND else connection
                ),
            )
        else:
            _fail_connection_job(
                run,
                current=current,
                error_code="EXTERNAL_RESULT_UNKNOWN",
                connection=(
                    None if claim.kind == API_TEST_READ_CONNECTION_KIND else connection
                ),
            )
        session.commit()
        return True


def _provider_failure_is_definite_rejection(exc: ProviderError) -> bool:
    return bool(
        exc.http_status
        and 400 <= exc.http_status < 500
        and exc.http_status not in {408, 429}
    )


def update_connection(
    tenant_id: str,
    connection_id: str,
    *,
    expected_version: int,
    changes: dict[str, Any],
) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(BusinessConnection).where(
                BusinessConnection.tenant_id == tenant_id,
                BusinessConnection.id == connection_id,
            )
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _CONNECTION_NOT_FOUND, status_code=404)
        if row.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "版本冲突", status_code=409)
        if not changes:
            orgs = _organization_ids(session, tenant_id, [row.id])
            return _connection_view(session, row, orgs.get(row.id, []))
        if "name" in changes:
            row.name = changes["name"]
        if "note" in changes:
            row.note = changes["note"]
        row.version += 1
        session.commit()
        orgs = _organization_ids(session, tenant_id, [row.id])
        return _connection_view(session, row, orgs.get(row.id, []))


def _onboarding_view(
    row: OnboardingIntent,
    qr_code: str | None,
    status: str = "pending_authorization",
) -> dict[str, Any]:
    return {
        "intent_id": row.id,
        "connection_id": row.connection_id,
        "status": status,
        "qr_code": qr_code,
        "expires_at": iso(row.expires_at),
    }


def _provider_failure(exc: ProviderError) -> ServiceError:
    return ServiceError(sec.SERVICE_UNAVAILABLE, _PROVIDER_UNAVAILABLE, status_code=503)


def start_onboarding(
    tenant_id: str,
    connection_id: str,
    *,
    settings: Settings,
    adapter: ProviderAdapter,
    initiator_id: str,
) -> tuple[dict[str, Any], bool]:
    """Create or reuse one intent and return the provider's current QR."""

    if not settings.evolution_webhook_token:
        raise ServiceError(sec.SERVICE_UNAVAILABLE, _PROVIDER_UNAVAILABLE, status_code=503)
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
            raise ServiceError(RESOURCE_NOT_FOUND, _CONNECTION_NOT_FOUND, status_code=404)
        intent = session.execute(
            select(OnboardingIntent).where(
                OnboardingIntent.tenant_id == tenant_id,
                OnboardingIntent.connection_id == connection.id,
            )
        ).scalar_one_or_none()
        if connection.status == "active":
            if intent is None:
                raise ServiceError(STATE_CONFLICT, "连接缺少接入意图记录", status_code=409)
            return _onboarding_view(intent, None, "active"), False
        provider = session.execute(
            select(ProviderConfig).where(
                ProviderConfig.tenant_id == tenant_id,
                ProviderConfig.id == connection.provider_config_id,
            )
        ).scalar_one_or_none()
        if provider is None or not provider.enabled:
            raise ServiceError(sec.SERVICE_UNAVAILABLE, _PROVIDER_UNAVAILABLE, status_code=503)

        external_id = connection.external_business_id or f"wa-{connection.id}"
        intent = session.execute(
            select(OnboardingIntent)
            .where(
                OnboardingIntent.tenant_id == tenant_id,
                OnboardingIntent.connection_id == connection.id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        created = intent is None
        now = _now()
        try:
            if created:
                adapter.create_session(external_id)
                webhook_url = (
                    f"{settings.public_service_base_url.rstrip('/')}"
                    f"/api/v1/webhooks/provider/{connection.id}"
                )
                adapter.configure_webhook(
                    external_id, webhook_url, settings.evolution_webhook_token
                )
                connection.external_business_id = external_id
                intent = OnboardingIntent(
                    tenant_id=tenant_id,
                    connection_id=connection.id,
                    provider_config_id=provider.id,
                    initiator_id=initiator_id,
                    qr_generation=1,
                    last_qr_at=now,
                    expires_at=now + timedelta(minutes=5),
                )
                session.add(intent)
            else:
                assert intent is not None
                intent.qr_generation += 1
                intent.last_qr_at = now
                intent.expires_at = now + timedelta(minutes=5)
                intent.consumed_at = None
            qr_code = adapter.fetch_qr(external_id)
            if qr_code is None:
                raise ProviderError("provider_qr_not_ready")
        except ProviderError as exc:
            session.rollback()
            raise _provider_failure(exc) from exc

        session.commit()
        assert intent is not None
        return _onboarding_view(intent, qr_code), created


def _transition(
    session,
    connection: BusinessConnection,
    target: str,
    reason_code: str,
) -> None:
    if connection.status == target:
        return
    previous = connection.status
    connection.status = target
    session.add(
        ConnectionEvent(
            tenant_id=connection.tenant_id,
            connection_id=connection.id,
            occurred_at=_now(),
            from_state=previous,
            to_state=target,
            reason_code=reason_code,
        )
    )


def ingest_webhook(
    connection_id: str,
    *,
    headers: dict[str, str],
    payload: dict[str, Any],
    settings: Settings,
    adapter: ProviderAdapter,
) -> None:
    """Durably accept, deduplicate and apply one provider event."""

    if not settings.evolution_webhook_token:
        raise ServiceError(sec.SERVICE_UNAVAILABLE, _PROVIDER_UNAVAILABLE, status_code=503)
    with db.session() as session:
        connection = session.execute(
            select(BusinessConnection)
            .where(BusinessConnection.id == connection_id)
            .with_for_update()
        ).scalar_one_or_none()
        if connection is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _CONNECTION_NOT_FOUND, status_code=404)
        try:
            event = adapter.verify_webhook(
                headers=headers,
                payload=payload,
                expected_token=settings.evolution_webhook_token,
            )
        except ProviderError as exc:
            if exc.code == "invalid webhook token":
                raise ServiceError(
                    AUTH_REQUIRED,
                    "webhook 认证失败",
                    status_code=401,
                ) from exc
            raise ServiceError(INVALID_REQUEST, "webhook 事件无效", status_code=400) from exc

        if (
            connection.external_business_id
            and event.instance != connection.external_business_id
        ):
            raise ServiceError(INVALID_REQUEST, "webhook 实例不匹配", status_code=400)

        message_id = ""
        data = event.payload.get("data")
        if isinstance(data, dict):
            key = data.get("key")
            if isinstance(key, dict) and isinstance(key.get("id"), str):
                message_id = key["id"]
        dedupe_source = (
            f"{event.event}|{event.instance}|"
            f"{event.provider_event_at.isoformat()}|{message_id}"
        )
        canonical = json.dumps(
            event.payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        now = _now()
        inbox = ConnectionEventInbox(
            tenant_id=connection.tenant_id,
            connection_id=connection.id,
            provider_event=event.event,
            provider_event_at=event.provider_event_at,
            dedupe_key=hashlib.sha256(dedupe_source.encode()).hexdigest(),
            payload_hash=hashlib.sha256(canonical).hexdigest(),
            payload=event.payload,
            status="processed",
            attempt=1,
            processed_at=now,
        )
        session.add(inbox)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            return

        business_before = (
            connection.status,
            connection.external_number_id,
            connection.phone_e164,
            connection.authorized_at,
            connection.last_checked_at,
            connection.last_error_code,
        )
        if event.event == "connection.update":
            event_data = event.payload.get("data")
            # revoked/archived 只有显式重新授权才能离开终态；迟到的 provider
            # open/connecting/close 仍落 Inbox 供审计，但不得复活或降级连接。
            if (
                connection.status not in {"revoked", "archived"}
                and isinstance(event_data, dict)
            ):
                provider_state = event_data.get("state")
                if provider_state == "connecting":
                    _transition(
                        session, connection, "verifying", "provider_connecting"
                    )
                elif provider_state == "open":
                    _transition(
                        session, connection, "verifying", "provider_connected"
                    )
                    wuid = event_data.get("wuid")
                    if isinstance(wuid, str):
                        connection.external_number_id = wuid
                        number = wuid.split("@", 1)[0]
                        if number.isdigit():
                            connection.phone_e164 = f"+{number}"
                    connection.authorized_at = now
                    _transition(session, connection, "active", "provider_open")
                elif provider_state == "close":
                    if connection.status == "disabled":
                        _transition(
                            session, connection, "revoked", "provider_logout"
                        )
                    else:
                        _transition(
                            session, connection, "degraded", "provider_closed"
                        )
        ingest_inbound_message(session, connection.tenant_id, connection, event)
        ingest_message_receipt(session, connection.tenant_id, connection, event)
        if business_before != (
            connection.status,
            connection.external_number_id,
            connection.phone_e164,
            connection.authorized_at,
            connection.last_checked_at,
            connection.last_error_code,
        ):
            connection.version += 1
            connection.updated_at = now
        session.commit()
