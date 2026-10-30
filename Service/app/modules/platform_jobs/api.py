"""P-only read API for global Platform Jobs."""

from datetime import datetime
from typing import Annotated, Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.contracts.schemas import ListEnvelope, PageMeta, SingleEnvelope
from app.core.request_id import get_request_id
from app.modules.identity.api import AUTH_ERROR_RESPONSES, _require_permission
from app.modules.identity.platform_api import P_SESSION, _actor
from app.modules.platform_jobs import service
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
