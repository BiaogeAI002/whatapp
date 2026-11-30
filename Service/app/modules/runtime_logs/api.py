"""P-only read-only runtime log view."""

from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends, Query, Request, Response

from app.contracts.schemas import SingleEnvelope
from app.core.request_id import get_request_id
from app.modules.identity.api import AUTH_ERROR_RESPONSES, _require_permission
from app.modules.identity.platform_api import P_SESSION, _actor
from app.modules.runtime_logs import service
from app.modules.runtime_logs.schemas import RuntimeLogView

router = APIRouter(prefix="/platform-runtime-logs", tags=["identity-platform"])


@router.get(
    "",
    response_model=SingleEnvelope[list[RuntimeLogView]],
    responses=cast(dict[int | str, dict[str, object]], AUTH_ERROR_RESPONSES),
    dependencies=[Depends(P_SESSION)],
)
def list_platform_runtime_logs(
    request: Request,
    response: Response,
    level: Annotated[Literal["info", "warning", "error"] | None, Query()] = None,
    component: Annotated[str | None, Query(max_length=100)] = None,
    event: Annotated[str | None, Query(max_length=100)] = None,
    request_id: Annotated[str | None, Query(max_length=64)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    actor, _ = _actor(request)
    _require_permission(actor, "platform.runtime_logs.read")
    settings = request.app.state.settings
    rows = service.read_runtime_logs(
        settings.log_dir,
        level=level,
        component=component,
        event=event,
        request_id=request_id,
        limit=limit,
        backup_count=settings.log_backup_count,
        enabled="file" in settings.log_output,
    )
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(data=rows, trace_id=get_request_id())
