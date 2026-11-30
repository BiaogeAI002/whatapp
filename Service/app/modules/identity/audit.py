"""Session-bound append-only audit writers for LOG02."""

import math
from collections.abc import Mapping
from typing import Any, Literal

from sqlalchemy.orm import Session

from app.core.request_id import get_request_id
from app.modules.identity.models import AuditLog, PlatformAuditLog
from app.modules.identity.services.common import ServiceError

SUPPORTED_ACTIONS = frozenset(
    {
        "support_access.approve",
        "job.cancel",
        "job.cancel_request",
        "job.retry",
        "platform.job.cancel",
        "platform.job.cancel_request",
        "platform.job.retry",
        "role.create",
        "role.update",
        "member.roles_changed",
        "member.status_changed",
        "auth.login_failed",
        "auth.mfa_failed",
        "auth.rate_limited",
        "privacy_request.create",
        "privacy_request.approve",
        "privacy_request.reject",
        "privacy_export.complete",
        "privacy_export.fail",
        "privacy_erase.complete",
        "privacy_erase.fail",
        "notification.retry",
        "message.reconcile",
        "connection.remote_delete",
        "settings.candidate_create",
        "settings.defaults_create",
        "settings.rollback_create",
        "settings.validate",
        "settings.activate",
    }
)
SUPPORTED_RESOURCE_TYPES = frozenset(
    {
        "support_access_request",
        "job",
        "platform_job",
        "role",
        "member",
        "auth",
        "privacy_request",
        "notification",
        "message",
        "connection",
        "setting_revision",
        "setting_namespace",
    }
)
_FORBIDDEN_KEYS = frozenset(
    {
        "password", "token", "secret", "cookie", "authorization", "mfa",
        "otp", "uri", "body", "query", "sql",
    }
)
_MAX_DEPTH = 20
_MAX_STRING = 512


def _invalid(message: str) -> ServiceError:
    return ServiceError("INVALID_REQUEST", message, status_code=400)


def _validate_json(value: Any, *, depth: int = 0) -> Any:
    if depth > _MAX_DEPTH:
        raise _invalid("审计差异嵌套层级过深")
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise _invalid("审计差异包含非法数值")
        return value
    if isinstance(value, str):
        if len(value) > _MAX_STRING:
            raise _invalid("审计差异字段过长")
        return value
    if isinstance(value, Mapping):
        normalized: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str) or key.lower() in _FORBIDDEN_KEYS:
                raise _invalid("forbidden audit field")
            normalized[key] = _validate_json(item, depth=depth + 1)
        return normalized
    if isinstance(value, list):
        if len(value) > 100:
            raise _invalid("审计差异数组过长")
        return [_validate_json(item, depth=depth + 1) for item in value]
    raise _invalid("审计差异包含不支持的值")


def _trace_id(explicit: str | None) -> str:
    value = explicit or get_request_id()
    if not value or value == "-" or len(value) > 64:
        raise _invalid("审计 trace_id 必须明确提供")
    return value


def _common(action: str, resource_type: str, result: str) -> None:
    if action not in SUPPORTED_ACTIONS:
        raise _invalid("unsupported audit action")
    if resource_type not in SUPPORTED_RESOURCE_TYPES:
        raise _invalid("unsupported audit resource")
    if result not in {"success", "failure"}:
        raise _invalid("unsupported audit result")


def record_tenant_audit(
    session: Session,
    *,
    tenant_id: str,
    actor_id: str,
    action: str,
    resource_type: str,
    resource_id: str | None,
    result: Literal["success", "failure"] = "success",
    redacted_diff: Mapping[str, object] | None = None,
    trace_id: str | None = None,
) -> AuditLog:
    _common(action, resource_type, result)
    row = AuditLog(
        tenant_id=tenant_id,
        actor_id=actor_id,
        actor_type="member",
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        result=result,
        trace_id=_trace_id(trace_id),
        redacted_diff=_validate_json(redacted_diff) if redacted_diff is not None else None,
    )
    session.add(row)
    session.flush()
    return row


def record_platform_audit(
    session: Session,
    *,
    actor_id: str | None,
    actor_type: Literal["platform_member", "system"],
    action: str,
    target_tenant_id: str | None,
    resource_type: str,
    resource_id: str | None,
    result: Literal["success", "failure"] = "success",
    redacted_metadata: Mapping[str, object] | None = None,
    trace_id: str | None = None,
) -> PlatformAuditLog:
    _common(action, resource_type, result)
    if actor_type not in {"platform_member", "system"}:
        raise _invalid("unsupported platform audit actor")
    metadata = _validate_json(redacted_metadata or {})
    row = PlatformAuditLog(
        actor_id=actor_id,
        actor_type=actor_type,
        action=action,
        target_tenant_id=target_tenant_id,
        resource_type=resource_type,
        resource_id=resource_id,
        result=result,
        trace_id=_trace_id(trace_id),
        redacted_metadata=metadata,
    )
    session.add(row)
    session.flush()
    return row
