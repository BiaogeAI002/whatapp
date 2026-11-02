"""F21.01-A M-only tenant audit query API."""

from datetime import datetime
from typing import Annotated, Any, Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.contracts.schemas import ErrorBody, ListEnvelope, PageMeta
from app.core.request_id import get_request_id
from app.modules.audit_logs import schemas as sch
from app.modules.audit_logs import service
from app.modules.identity.api import (
    AUTH_ERROR_RESPONSES,
    M_SESSION,
    _actor,
    _require_permission,
    _tenant_id,
)

router = APIRouter(tags=["audit_logs"])
ERROR_RESPONSES = {
    **AUTH_ERROR_RESPONSES,
    422: {"model": ErrorBody},
}


@router.get(
    "/audit-logs",
    response_model=ListEnvelope[sch.AuditLogView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_audit_logs(
    request: Request,
    response: Response,
    actor: Annotated[UUID | None, Query()] = None,
    action: Annotated[str | None, Query(max_length=100)] = None,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: Annotated[datetime | None, Query()] = None,
    result: Annotated[
        Literal["success", "failure"] | None,
        Query(),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
):
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "audit.read")
    rows, next_cursor = service.list_audit_logs(
        _tenant_id(session_id),
        actor=str(actor) if actor is not None else None,
        action=action.strip() if action and action.strip() else None,
        from_at=from_,
        to_at=to,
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
