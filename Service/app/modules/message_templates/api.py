"""F11.01-A message template M-only API."""

from typing import Annotated, Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.contracts.schemas import (
    IDEMPOTENCY_KEY_PATTERN,
    ListEnvelope,
    PageMeta,
    SingleEnvelope,
)
from app.core.errors import AUTH_REQUIRED
from app.core.request_id import get_request_id
from app.modules.identity.api import (
    AUTH_ERROR_RESPONSES,
    M_SESSION,
    _actor,
    _require_idempotency_key,
    _require_permission,
    _tenant_id,
    check_csrf,
)
from app.modules.identity.schemas import JobView
from app.modules.identity.services.common import ServiceError
from app.modules.message_templates import schemas as sch
from app.modules.message_templates import service

router = APIRouter(tags=["message-templates"])
# G10：默认错误集不含 428；需要 428 的 operation 显式用 PRECONDITION_RESPONSES。
ERROR_RESPONSES = {**AUTH_ERROR_RESPONSES}


def _member_context(
    request: Request,
    permission: str,
    *,
    mutation: bool = False,
) -> tuple[str, str]:
    actor, session_id = _actor(request)
    _require_permission(actor, permission)
    if mutation:
        check_csrf(request, session_id)
    member = actor.get("member")
    if not isinstance(member, dict) or not isinstance(member.get("id"), str):
        raise ServiceError(AUTH_REQUIRED, "会话缺少成员身份", status_code=401)
    return _tenant_id(session_id), member["id"]


@router.get(
    "/message-templates",
    response_model=ListEnvelope[sch.MessageTemplateView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_templates(
    request: Request,
    connection_id: Annotated[UUID | None, Query()] = None,
    approval: Annotated[sch.TemplateApproval | None, Query(max_length=16)] = None,
    locale: str | None = Query(default=None, max_length=16),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    tenant_id, _ = _member_context(request, "message_templates.read")
    rows, next_cursor = service.list_templates(
        tenant_id,
        connection_id=str(connection_id) if connection_id else None,
        approval=approval,
        locale=locale,
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.get(
    "/message-templates/{id}",
    response_model=SingleEnvelope[sch.MessageTemplateView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_template(id: UUID, request: Request, response: Response):
    tenant_id, _ = _member_context(request, "message_templates.read")
    row = service.get_template(tenant_id, str(id))
    response.headers["ETag"] = f'"{row["version"]}"'
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/message-templates/sync",
    response_model=SingleEnvelope[JobView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(
        dict[int | str, dict[str, Any]],
        {
            200: {"model": SingleEnvelope[JobView]},
            202: {"model": SingleEnvelope[JobView]},
            **ERROR_RESPONSES,
        },
    ),
    openapi_extra={
        "parameters": [
            {
                "name": "Idempotency-Key",
                "in": "header",
                "required": True,
                "schema": {
                    "type": "string",
                    "minLength": 16,
                    "maxLength": 128,
                    "pattern": IDEMPOTENCY_KEY_PATTERN,
                },
            }
        ]
    },
)
def sync_templates(
    body: sch.SyncMessageTemplatesRequest,
    request: Request,
    response: Response,
):
    tenant_id, member_id = _member_context(
        request,
        "message_templates.sync",
        mutation=True,
    )
    row, created = service.sync_templates(
        tenant_id,
        member_id,
        str(body.connection_id),
        _require_idempotency_key(request),
    )
    response.status_code = 202 if created else 200
    return SingleEnvelope(data=row, trace_id=get_request_id())
