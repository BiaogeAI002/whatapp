"""F17.01-A M-only quota read snapshot API."""

from typing import Any, cast

from fastapi import APIRouter, Depends, Request, Response

from app import db
from app.contracts.schemas import SingleEnvelope
from app.core.request_id import get_request_id
from app.modules.identity.api import (
    AUTH_ERROR_RESPONSES,
    M_SESSION,
    _actor,
    _require_permission,
    _tenant_id,
)
from app.modules.quotas import service
from app.modules.quotas.schemas import QuotaView

router = APIRouter(tags=["quotas"])


@router.get(
    "/quota",
    response_model=SingleEnvelope[QuotaView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
)
def get_quota(request: Request, response: Response):
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "usage.read")
    with db.session() as session:
        data = service.current_quota_snapshot(
            session,
            tenant_id=_tenant_id(session_id),
            settings=request.app.state.settings,
        )
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(data=QuotaView(**data), trace_id=get_request_id())
