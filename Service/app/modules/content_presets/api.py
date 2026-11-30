"""M-only local content preset API for F11.01."""

from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.contracts.schemas import ListEnvelope, PageMeta, SingleEnvelope
from app.core.errors import AUTH_REQUIRED
from app.core.request_id import get_request_id
from app.modules.content_presets import schemas as sch
from app.modules.content_presets import service
from app.modules.identity.api import (
    AUTH_ERROR_RESPONSES,
    M_SESSION,
    PRECONDITION_RESPONSES,
    _actor,
    _if_match_version,
    _require_permission,
    _tenant_id,
    check_csrf,
)
from app.modules.identity.services.common import ServiceError

router = APIRouter(tags=["content-presets"])
# G10：默认错误集不含 428；需要 428 的 operation 显式用 PRECONDITION_RESPONSES。
ERROR_RESPONSES = {**AUTH_ERROR_RESPONSES}


def _member_context(
    request: Request,
    *,
    mutation: bool = False,
) -> tuple[str, str]:
    actor, session_id = _actor(request)
    _require_permission(actor, "campaigns.edit")
    if mutation:
        check_csrf(request, session_id)
    member = actor.get("member")
    if not isinstance(member, dict) or not isinstance(member.get("id"), str):
        raise ServiceError(AUTH_REQUIRED, "会话缺少成员身份", status_code=401)
    return _tenant_id(session_id), member["id"]


@router.get(
    "/content-presets",
    response_model=ListEnvelope[sch.ContentPresetView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_presets(
    request: Request,
    response: Response,
    q: str | None = Query(default=None, max_length=80),
    enabled: bool | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    tenant_id, _ = _member_context(request)
    rows, next_cursor = service.list_presets(
        tenant_id,
        q=q,
        enabled=enabled,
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
    "/content-presets/{id}",
    response_model=SingleEnvelope[sch.ContentPresetView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_preset(id: UUID, request: Request, response: Response):
    tenant_id, _ = _member_context(request)
    row = service.get_preset(tenant_id, str(id))
    response.headers["ETag"] = f'"{row["version"]}"'
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/content-presets",
    status_code=201,
    response_model=SingleEnvelope[sch.ContentPresetView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def create_preset(
    body: sch.ContentPresetCreateRequest,
    request: Request,
    response: Response,
):
    tenant_id, member_id = _member_context(request, mutation=True)
    row = service.create_preset(
        tenant_id,
        member_id,
        name=body.name,
        body=body.body,
        locale=body.locale,
        variable_keys=body.variable_keys,
        media_file_id=(
            str(body.media_file_id) if body.media_file_id is not None else None
        ),
    )
    response.headers["ETag"] = '"1"'
    response.headers["Location"] = f"/api/v1/content-presets/{row['id']}"
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.patch(
    "/content-presets/{id}",
    response_model=SingleEnvelope[sch.ContentPresetView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "schema": {"type": "string"},
            }
        ]
    },
)
def patch_preset(
    id: UUID,
    body: sch.ContentPresetPatchRequest,
    request: Request,
    response: Response,
):
    tenant_id, _ = _member_context(request, mutation=True)
    row = service.patch_preset(
        tenant_id,
        str(id),
        expected_version=_if_match_version(request),
        changes=body.model_dump(exclude_unset=True, mode="json"),
    )
    response.headers["ETag"] = f'"{row["version"]}"'
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.delete(
    "/content-presets/{id}",
    status_code=204,
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def archive_preset(id: UUID, request: Request):
    tenant_id, _ = _member_context(request, mutation=True)
    service.archive_preset(tenant_id, str(id))
    return Response(status_code=204)
