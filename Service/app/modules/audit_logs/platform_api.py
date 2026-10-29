"""P-only read API for platform audit events."""

from datetime import datetime
from typing import Annotated, Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.contracts.schemas import ListEnvelope, PageMeta
from app.core.request_id import get_request_id
from app.modules.audit_logs import platform_service
from app.modules.audit_logs.schemas import PlatformAuditLogView
from app.modules.identity.api import AUTH_ERROR_RESPONSES, _require_permission
from app.modules.identity.platform_api import P_SESSION, _actor

router = APIRouter(prefix="/platform-audit-logs", tags=["identity-platform"])


@router.get(
    "",
    response_model=ListEnvelope[PlatformAuditLogView],
    responses=cast(dict[int | str, dict[str, object]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(P_SESSION)],
)
def list_platform_audit_logs(
    request: Request,
    response: Response,
    action: Annotated[str | None, Query(max_length=100)] = None,
    target_tenant_id: Annotated[UUID | None, Query()] = None,
    from_at: Annotated[datetime | None, Query(alias="from")] = None,
    to_at: Annotated[datetime | None, Query(alias="to")] = None,
    result: Annotated[
        Literal["success", "failure"] | None,
        Query(),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
):
    actor, _ = _actor(request)
    _require_permission(actor, "platform.audit.read")
    rows, next_cursor = platform_service.list_platform_audit_logs(
        action=action,
        target_tenant_id=(
            str(target_tenant_id) if target_tenant_id is not None else None
        ),
        from_at=from_at,
        to_at=to_at,
        result=result,
        limit=limit,
        cursor=cursor,
    )
    response.headers["Cache-Control"] = "private, no-store"
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )
