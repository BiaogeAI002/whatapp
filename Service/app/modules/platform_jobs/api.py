"""P-only read API for global Platform Jobs."""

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
    _if_match_version,
    _require_idempotency_key,
    _require_permission,
    check_csrf,
)
from app.modules.identity.platform_api import P_SESSION, _actor
from app.modules.platform_jobs import commands, service
from app.modules.platform_jobs.schemas import PlatformJobView

router = APIRouter(prefix="/platform-jobs", tags=["platform-jobs"])

PlatformJobStatus = Literal[
    "pending",
    "running",
    "retrying",
    "succeeded",
    "failed",
    "cancelled",
]
PLATFORM_CANCEL_RESPONSES: dict[int | str, dict[str, object]] = {
    **AUTH_ERROR_RESPONSES,
    200: {
        "model": SingleEnvelope[PlatformJobView],
        "description": "Platform Job cancelled immediately or replayed",
    },
    202: {
        "model": SingleEnvelope[PlatformJobView],
        "description": "Running Platform Job cancellation request accepted",
    },
    428: {
        "model": ErrorBody,
        "description": "If-Match is required",
    },
}
PLATFORM_RETRY_RESPONSES: dict[int | str, dict[str, object]] = {
    **AUTH_ERROR_RESPONSES,
    200: {
        "model": SingleEnvelope[PlatformJobView],
        "description": "Idempotent replay of the same Platform Job retry",
    },
    202: {
        "model": SingleEnvelope[PlatformJobView],
        "description": "A new Platform Job retry child was created",
    },
    428: {
        "model": ErrorBody,
        "description": "If-Match is required",
    },
}


@router.get(
    "",
    response_model=ListEnvelope[PlatformJobView],
    dependencies=[Depends(P_SESSION)],
    responses=cast(dict[int | str, dict[str, object]], AUTH_ERROR_RESPONSES),
)
def list_platform_jobs(
    request: Request,
    response: Response,
    status: Annotated[PlatformJobStatus | None, Query()] = None,
    kind: Annotated[str | None, Query(max_length=80)] = None,
    from_at: Annotated[datetime | None, Query(alias="from")] = None,
    to_at: Annotated[datetime | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
):
    actor, _ = _actor(request)
    _require_permission(actor, "platform.jobs.read")
    rows, next_cursor = service.list_platform_jobs(
        status=status,
        kind=kind,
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
    "/{id}",
    response_model=SingleEnvelope[PlatformJobView],
    dependencies=[Depends(P_SESSION)],
    responses=cast(dict[int | str, dict[str, object]], AUTH_ERROR_RESPONSES),
)
def get_platform_job(id: UUID, request: Request, response: Response):
    actor, _ = _actor(request)
    _require_permission(actor, "platform.jobs.read")
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(
        data=service.get_platform_job(str(id)),
        trace_id=get_request_id(),
    )


@router.post(
    "/{id}/cancel",
    response_model=SingleEnvelope[PlatformJobView],
    responses=cast(dict[int | str, dict[str, object]], PLATFORM_CANCEL_RESPONSES),
    dependencies=[Depends(P_SESSION)],
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": 'Current Platform Job version as "<version>"',
                "schema": {"type": "string"},
            }
        ]
    },
)
def cancel_platform_job(id: UUID, request: Request, response: Response):
    actor, session_id = _actor(request)
    _require_permission(actor, "platform.jobs.cancel")
    check_csrf(request, session_id)
    data, accepted = commands.cancel_platform_job(
        str(id),
        actor_id=str(actor["platform_member_id"]),
        expected_version=_if_match_version(request),
    )
    if accepted:
        response.status_code = 202
    response.headers["ETag"] = f'"{data["version"]}"'
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.post(
    "/{id}/retry",
    status_code=202,
    response_model=SingleEnvelope[PlatformJobView],
    responses=cast(dict[int | str, dict[str, object]], PLATFORM_RETRY_RESPONSES),
    dependencies=[Depends(P_SESSION)],
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": 'Current Platform Job version as "<version>"',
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
def retry_platform_job(id: UUID, request: Request, response: Response):
    actor, session_id = _actor(request)
    _require_permission(actor, "platform.jobs.retry")
    check_csrf(request, session_id)
    data, created = commands.create_retry_job(
        str(id),
        actor_id=str(actor["platform_member_id"]),
        expected_version=_if_match_version(request),
        idempotency_key=_require_idempotency_key(request),
    )
    if not created:
        response.status_code = 200
    response.headers["ETag"] = f'"{data["version"]}"'
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())
