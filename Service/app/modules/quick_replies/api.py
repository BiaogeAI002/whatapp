"""F07.02 quick reply M-only API."""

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
    PRECONDITION_RESPONSES,
    _actor,
    _if_match_version,
    _require_idempotency_key,
    _require_permission,
    _tenant_id,
    check_csrf,
)
from app.modules.identity.services.common import ServiceError
from app.modules.quick_replies import schemas as sch
from app.modules.quick_replies import service

router = APIRouter(tags=["quick-replies"])
# G10：默认错误集不含 428；需要 428 的 operation 显式用 PRECONDITION_RESPONSES。
ERROR_RESPONSES = {
    **AUTH_ERROR_RESPONSES,
}


def _member_context(
    request: Request,
    permission: str,
    *,
    mutation: bool = False,
) -> tuple[str, str, str | None, str]:
    actor, session_id = _actor(request)
    _require_permission(actor, permission)
    if mutation:
        check_csrf(request, session_id)
    member = actor.get("member")
    if not isinstance(member, dict):
        raise ServiceError(AUTH_REQUIRED, "会话缺少成员身份", status_code=401)
    member_id = member.get("id")
    organization_id = member.get("organization_id")
    if not isinstance(member_id, str):
        raise ServiceError(AUTH_REQUIRED, "会话缺少成员身份", status_code=401)
    return (
        _tenant_id(session_id),
        member_id,
        organization_id if isinstance(organization_id, str) else None,
        session_id,
    )


def _etag(version: int) -> str:
    return f'"{version}"'


@router.get(
    "/quick-replies",
    response_model=ListEnvelope[sch.QuickReplyView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_quick_replies(
    request: Request,
    q: str | None = Query(default=None, max_length=100),
    enabled: bool | None = Query(default=None),
    organization_id: Annotated[UUID | None, Query()] = None,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    tenant_id, _, member_organization_id, _ = _member_context(
        request,
        "quick_replies.read",
    )
    rows, next_cursor = service.list_quick_replies(
        tenant_id,
        member_organization_id,
        q=q,
        enabled=enabled,
        requested_organization_id=str(organization_id) if organization_id else None,
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.get(
    "/quick-replies/{id}",
    response_model=SingleEnvelope[sch.QuickReplyView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_quick_reply(id: UUID, request: Request, response: Response):
    tenant_id, _, organization_id, _ = _member_context(
        request,
        "quick_replies.read",
    )
    row = service.get_quick_reply(tenant_id, organization_id, str(id))
    response.headers["ETag"] = _etag(row["version"])
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/quick-replies",
    status_code=201,
    response_model=SingleEnvelope[sch.QuickReplyView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(
        dict[int | str, dict[str, Any]],
        {
            200: {"model": SingleEnvelope[sch.QuickReplyView]},
            **ERROR_RESPONSES,
        },
    ),
    openapi_extra={
        "parameters": [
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
            }
        ]
    },
)
def create_quick_reply(
    body: sch.CreateQuickReplyRequest,
    request: Request,
    response: Response,
):
    tenant_id, member_id, member_organization_id, _ = _member_context(
        request,
        "quick_replies.write",
        mutation=True,
    )
    idempotency_key = _require_idempotency_key(request)
    row, created = service.create_quick_reply(
        tenant_id,
        member_id,
        member_organization_id,
        organization_id=str(body.organization_id) if body.organization_id else None,
        title=body.title,
        category=body.category,
        body=body.body,
        enabled=body.enabled,
        idempotency_key=idempotency_key,
    )
    response.status_code = 201 if created else 200
    response.headers["ETag"] = _etag(row["version"])
    response.headers["Location"] = f"/api/v1/quick-replies/{row['id']}"
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.patch(
    "/quick-replies/{id}",
    response_model=SingleEnvelope[sch.QuickReplyView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Quoted quick reply version",
                "schema": {"type": "string"},
            }
        ]
    },
)
def patch_quick_reply(
    id: UUID,
    body: sch.PatchQuickReplyRequest,
    request: Request,
    response: Response,
):
    tenant_id, _, organization_id, _ = _member_context(
        request,
        "quick_replies.write",
        mutation=True,
    )
    expected_version = _if_match_version(request)
    row = service.patch_quick_reply(
        tenant_id,
        organization_id,
        str(id),
        expected_version=expected_version,
        changes=body.model_dump(exclude_unset=True),
    )
    response.headers["ETag"] = _etag(row["version"])
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.delete(
    "/quick-replies/{id}",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Quoted quick reply version",
                "schema": {"type": "string"},
            }
        ]
    },
)
def disable_quick_reply(id: UUID, request: Request):
    tenant_id, _, organization_id, _ = _member_context(
        request,
        "quick_replies.write",
        mutation=True,
    )
    expected_version = _if_match_version(request)
    service.disable_quick_reply(
        tenant_id,
        organization_id,
        str(id),
        expected_version=expected_version,
    )
    return Response(status_code=204)
