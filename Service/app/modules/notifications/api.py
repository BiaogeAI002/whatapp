"""Tenant-scoped notification observability and controlled retry."""

from datetime import datetime
from typing import Annotated, Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.contracts.schemas import (
    IDEMPOTENCY_KEY_PATTERN,
    ErrorBody,
    ListEnvelope,
    PageMeta,
    SingleEnvelope,
)
from app.core.request_id import get_request_id
from app.modules.identity.api import (
    AUTH_ERROR_RESPONSES,
    M_SESSION,
    _actor,
    _if_match_version,
    _require_idempotency_key,
    _require_permission,
    _tenant_id,
    check_csrf,
)
from app.modules.notifications import service
from app.modules.notifications.schemas import NotificationLogView

router = APIRouter(prefix="/notification-logs", tags=["identity"])


@router.get(
    "",
    response_model=ListEnvelope[NotificationLogView],
    responses=cast(dict[int | str, dict[str, object]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def list_notification_logs(
    request: Request,
    response: Response,
    kind: Annotated[
        Literal["member_invitation", "password_reset"] | None,
        Query(),
    ] = None,
    channel: Annotated[Literal["email"] | None, Query()] = None,
    status: Annotated[
        Literal[
            "pending",
            "processing",
            "retrying",
            "accepted",
            "failed",
            "unknown",
        ]
        | None,
        Query(),
    ] = None,
    from_at: Annotated[datetime | None, Query(alias="from")] = None,
    to_at: Annotated[datetime | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
):
    actor, session_id = _actor(request)
    _require_permission(actor, "notifications.read")
    rows, next_cursor = service.list_notifications(
        _tenant_id(session_id),
        kind=kind,
        channel=channel,
        status=status,
        from_at=from_at,
        to_at=to_at,
        limit=limit,
        cursor=cursor,
    )
    response.headers["Cache-Control"] = "private, no-store"
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.get(
    "/{notification_id}",
    response_model=SingleEnvelope[NotificationLogView],
    responses=cast(dict[int | str, dict[str, object]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_notification_log(
    notification_id: UUID,
    request: Request,
    response: Response,
):
    actor, session_id = _actor(request)
    _require_permission(actor, "notifications.read")
    data = service.get_notification(
        _tenant_id(session_id),
        str(notification_id),
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["ETag"] = f'"{data["version"]}"'
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.post(
    "/{notification_id}/retry",
    status_code=202,
    response_model=SingleEnvelope[NotificationLogView],
    responses=cast(
        dict[int | str, dict[str, object]],
        {**AUTH_ERROR_RESPONSES, 428: {"model": ErrorBody}},
    ),
    dependencies=[Depends(M_SESSION)],
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Current NotificationLogView.version as \"<version>\"",
                "schema": {"type": "string"},
            },
            {
                "name": "Idempotency-Key",
                "in": "header",
                "required": True,
                "description": "16-128 ASCII characters",
                "schema": {
                    "type": "string",
                    "minLength": 16,
                    "maxLength": 128,
                    "pattern": IDEMPOTENCY_KEY_PATTERN,
                },
            },
        ]
    },
)
def retry_notification_log(
    notification_id: UUID,
    request: Request,
    response: Response,
):
    actor, session_id = _actor(request)
    _require_permission(actor, "notifications.retry")
    check_csrf(request, session_id)
    expected_version = _if_match_version(request)
    idempotency_key = _require_idempotency_key(request)
    member = cast(dict[str, object], actor["member"])
    data = service.retry_notification(
        _tenant_id(session_id),
        str(notification_id),
        actor_id=str(member["id"]),
        expected_version=expected_version,
        idempotency_key=idempotency_key,
        settings=request.app.state.settings,
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["ETag"] = f'"{data["version"]}"'
    return SingleEnvelope(data=data, trace_id=get_request_id())
