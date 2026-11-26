"""F07.01-A M-only web-support management API."""

from typing import Annotated, Any, Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.contracts.schemas import ListEnvelope, PageMeta, SingleEnvelope
from app.core.errors import AUTH_REQUIRED
from app.core.request_id import get_request_id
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
from app.modules.web_support import schemas as sch
from app.modules.web_support import service

router = APIRouter(tags=["web-support"])
# G10：默认错误集不含 428；需要 428 的 operation 显式用 PRECONDITION_RESPONSES。
ERROR_RESPONSES = {
    **AUTH_ERROR_RESPONSES,
}


def _guard(
    request: Request,
    permission: str,
    *,
    mutation: bool = False,
) -> tuple[str, str, str]:
    actor, session_id = _actor(request)
    _require_permission(actor, permission)
    if mutation:
        check_csrf(request, session_id)
    member = actor.get("member")
    if not isinstance(member, dict):
        raise ServiceError(AUTH_REQUIRED, "会话缺少成员身份", status_code=401)
    member_id = member.get("id")
    if not isinstance(member_id, str):
        raise ServiceError(AUTH_REQUIRED, "会话缺少成员身份", status_code=401)
    return _tenant_id(session_id), member_id, session_id


def _etag(version: int) -> str:
    return f'"{version}"'


@router.get(
    "/visitor-conversations",
    response_model=ListEnvelope[sch.VisitorConversationView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_visitor_conversations(
    request: Request,
    status: Annotated[
        Literal["open", "assigned", "waiting", "resolved", "closed"] | None,
        Query(),
    ] = None,
    assignee_id: Annotated[UUID | None, Query()] = None,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    tenant_id, member_id, _ = _guard(request, "visitor_conversations.read")
    rows, next_cursor = service.list_conversations(
        tenant_id,
        member_id,
        status=status,
        assignee_id=str(assignee_id) if assignee_id else None,
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.get(
    "/visitor-conversations/{id}",
    response_model=SingleEnvelope[sch.VisitorConversationView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_visitor_conversation(
    id: UUID,
    request: Request,
    response: Response,
):
    tenant_id, member_id, _ = _guard(request, "visitor_conversations.read")
    row = service.get_conversation(tenant_id, member_id, str(id))
    response.headers["ETag"] = _etag(row["version"])
    return SingleEnvelope(
        data=sch.VisitorConversationView.model_validate(row),
        trace_id=get_request_id(),
    )


def _transition(
    id: UUID,
    request: Request,
    response: Response,
    *,
    action: str,
    permission: str = "visitor_conversations.write",
) -> SingleEnvelope[sch.VisitorConversationView]:
    tenant_id, member_id, _ = _guard(request, permission, mutation=True)
    expected_version = _if_match_version(request)
    row = service.transition_conversation(
        tenant_id,
        member_id,
        str(id),
        action=action,
        expected_version=expected_version,
    )
    response.headers["ETag"] = _etag(row["version"])
    return SingleEnvelope(
        data=sch.VisitorConversationView.model_validate(row),
        trace_id=get_request_id(),
    )


IF_MATCH_PARAMETER = {
    "name": "If-Match",
    "in": "header",
    "required": True,
    "description": "Quoted visitor conversation version",
    "schema": {"type": "string"},
}


@router.post(
    "/visitor-conversations/{id}/claim",
    response_model=SingleEnvelope[sch.VisitorConversationView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    openapi_extra={"parameters": [IF_MATCH_PARAMETER]},
)
def claim_visitor_conversation(id: UUID, request: Request, response: Response):
    tenant_id, member_id, _ = _guard(
        request,
        "visitor_conversations.write",
        mutation=True,
    )
    row = service.claim_conversation(
        tenant_id,
        member_id,
        str(id),
        expected_version=_if_match_version(request),
    )
    response.headers["ETag"] = _etag(row["version"])
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/visitor-conversations/{id}/transfer",
    response_model=SingleEnvelope[sch.VisitorConversationView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    openapi_extra={"parameters": [IF_MATCH_PARAMETER]},
)
def transfer_visitor_conversation(
    id: UUID,
    body: sch.TransferConversationRequest,
    request: Request,
    response: Response,
):
    tenant_id, member_id, _ = _guard(
        request,
        "visitor_conversations.assign",
        mutation=True,
    )
    row = service.transfer_conversation(
        tenant_id,
        member_id,
        str(id),
        target_member_id=str(body.membership_id),
        expected_version=_if_match_version(request),
    )
    response.headers["ETag"] = _etag(row["version"])
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/visitor-conversations/{id}/wait",
    response_model=SingleEnvelope[sch.VisitorConversationView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    openapi_extra={"parameters": [IF_MATCH_PARAMETER]},
)
def wait_visitor_conversation(id: UUID, request: Request, response: Response):
    return _transition(id, request, response, action="wait")


@router.post(
    "/visitor-conversations/{id}/resolve",
    response_model=SingleEnvelope[sch.VisitorConversationView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    openapi_extra={"parameters": [IF_MATCH_PARAMETER]},
)
def resolve_visitor_conversation(id: UUID, request: Request, response: Response):
    return _transition(id, request, response, action="resolve")


@router.post(
    "/visitor-conversations/{id}/close",
    response_model=SingleEnvelope[sch.VisitorConversationView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    openapi_extra={"parameters": [IF_MATCH_PARAMETER]},
)
def close_visitor_conversation(id: UUID, request: Request, response: Response):
    return _transition(id, request, response, action="close")


@router.get(
    "/visitor-conversations/{id}/messages",
    response_model=ListEnvelope[sch.VisitorMessageView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_visitor_messages(
    id: UUID,
    request: Request,
    after_seq: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
):
    tenant_id, member_id, _ = _guard(request, "visitor_conversations.read")
    rows = service.list_messages(
        tenant_id,
        member_id,
        str(id),
        after_seq=after_seq,
        limit=limit,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=None),
        trace_id=get_request_id(),
    )


@router.post(
    "/visitor-conversations/{id}/messages",
    status_code=201,
    response_model=SingleEnvelope[sch.VisitorMessageView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(
        dict[int | str, dict[str, Any]],
        {
            200: {"model": SingleEnvelope[sch.VisitorMessageView]},
            **ERROR_RESPONSES,
        },
    ),
)
def create_visitor_message(
    id: UUID,
    body: sch.CreateMemberMessageRequest,
    request: Request,
    response: Response,
):
    tenant_id, member_id, _ = _guard(
        request,
        "visitor_conversations.write",
        mutation=True,
    )
    row, created = service.create_member_message(
        tenant_id,
        member_id,
        str(id),
        client_message_id=str(body.client_message_id),
        text=body.text,
    )
    response.status_code = 201 if created else 200
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/visitor-conversations/{id}/read",
    response_model=SingleEnvelope[sch.VisitorConversationView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def read_visitor_conversation(
    id: UUID,
    body: sch.MessageCursorRequest,
    request: Request,
    response: Response,
):
    tenant_id, member_id, _ = _guard(
        request,
        "visitor_conversations.read",
        mutation=True,
    )
    row = service.mark_read(
        tenant_id,
        member_id,
        str(id),
        message_id=str(body.message_id),
    )
    response.headers["ETag"] = _etag(row["version"])
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/visitor-conversations/{id}/hide-before",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def hide_visitor_messages(
    id: UUID,
    body: sch.MessageCursorRequest,
    request: Request,
):
    tenant_id, member_id, _ = _guard(
        request,
        "visitor_conversations.read",
        mutation=True,
    )
    service.hide_before(
        tenant_id,
        member_id,
        str(id),
        message_id=str(body.message_id),
    )
    return Response(status_code=204)
