"""Sanitized platform audit events for unauthenticated authentication failures."""

from typing import Literal
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.request_id import get_request_id
from app.modules.identity import audit
from app.modules.identity.models import PlatformAuditLog


def _trace_id() -> str:
    value = get_request_id()
    return value if value and value != "-" else str(uuid4())


def record_auth_failure(
    session: Session,
    *,
    realm: Literal["tenant", "platform"],
    stage: Literal["password", "mfa"],
    reason: str,
    target_tenant_id: str | None,
    rate_limited: bool = False,
) -> PlatformAuditLog:
    """Persist only fixed realm/stage/reason; attempted identity is never accepted."""

    action = (
        "auth.rate_limited"
        if rate_limited
        else "auth.mfa_failed"
        if stage == "mfa"
        else "auth.login_failed"
    )
    return audit.record_platform_audit(
        session,
        actor_id=None,
        actor_type="system",
        action=action,
        target_tenant_id=target_tenant_id,
        resource_type="auth",
        resource_id=None,
        result="failure",
        redacted_metadata={
            "realm": realm,
            "stage": stage,
            "reason": reason,
        },
        trace_id=_trace_id(),
    )
