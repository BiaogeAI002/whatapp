"""F06.01 会话与消息读取 API，全部为租户 M 身份。"""

from typing import Annotated, Any, cast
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
from app.modules.conversations import manual_reconciliation, outbound, service
from app.modules.conversations import schemas as sch
from app.modules.developer.auth import ReaderActor, resolve_message_reader
from app.modules.exports.schemas import DownloadTicketView
from app.modules.files.downloads import issue_message_attachment_download_ticket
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

router = APIRouter(tags=["conversations"])
# G10：默认错误集不含 428；需要 428 的 operation 显式用 PRECONDITION_RESPONSES。
ERROR_RESPONSES = {
    **AUTH_ERROR_RESPONSES,
}
# 媒体发送把 409（能力/文件状态/额度）与 422（类型/大小）显式写进契约。
SEND_MESSAGE_RESPONSES = {
    **ERROR_RESPONSES,
    409: {"model": ErrorBody},
    422: {"model": ErrorBody},
}


def _guard(
    request: Request, permission: str, *, mutation: bool = False
) -> tuple[dict[str, object], str]:
    actor, session_id = _actor(request)
    _require_permission(actor, permission)
    if mutation:
        check_csrf(request, session_id)
    return actor, session_id


def _member_id(actor: dict[str, object]) -> str:
    member = actor.get("member")
    if not isinstance(member, dict):
        raise ServiceError("AUTH_REQUIRED", "会话缺少成员身份", status_code=401)
    member_id = member.get("id")
    if not isinstance(member_id, str) or not member_id:
        raise ServiceError("AUTH_REQUIRED", "会话缺少成员身份", status_code=401)
    return member_id


def _reader_context(
    actor: ReaderActor,
) -> tuple[str | None, tuple[str, ...] | None]:
    if actor.actor_type == "api_key":
        return None, actor.resource_connection_ids
    return actor.actor_id, None


@router.get(
    "/conversations",
    response_model=ListEnvelope[sch.ConversationView | sch.ApiConversationView],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_conversations(
    actor: Annotated[ReaderActor, Depends(resolve_message_reader)],
    connection_id: Annotated[UUID | None, Query()] = None,
    q: str | None = Query(
        default=None,
        max_length=100,
        description="M 按显示名、手机号或外部会话 ID 搜索；K 仅按联系人显示名搜索。",
    ),
    archived: bool | None = Query(default=None),
    starred: bool | None = Query(default=None),
    unread: bool | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    member_id, allowed_connection_ids = _reader_context(actor)
    rows, next_cursor = service.list_conversations(
        actor.tenant_id,
        member_id,
        allowed_connection_ids=allowed_connection_ids,
        connection_id=str(connection_id) if connection_id else None,
        q=q,
        archived=archived,
        starred=starred,
        unread=unread,
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.post(
    "/conversations",
    status_code=201,
    response_model=SingleEnvelope[sch.ConversationView],
    dependencies=[Depends(M_SESSION)],
    responses={
        # POST /conversations 不做 If-Match CAS，428 不可达；仅此 operation 剔除，
        # 其余会话写路由（PATCH/assign）继续保留 ERROR_RESPONSES 的 428。
        **cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
        200: {"model": SingleEnvelope[sch.ConversationView]},
    },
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
def ensure_conversation(body: sch.CreateConversationRequest, request: Request, response: Response):
    actor, session_id = _guard(request, "conversations.create", mutation=True)
    _require_idempotency_key(request)
    row, created = service.ensure_conversation(
        _tenant_id(session_id),
        _member_id(actor),
        connection_id=str(body.connection_id),
        contact_id=str(body.contact_id),
    )
    response.status_code = 201 if created else 200
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.get(
    "/conversations/{id}",
    response_model=SingleEnvelope[sch.ConversationView | sch.ApiConversationView],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_conversation(
    id: UUID,
    actor: Annotated[ReaderActor, Depends(resolve_message_reader)],
):
    member_id, allowed_connection_ids = _reader_context(actor)
    row = service.get_conversation(
        actor.tenant_id,
        member_id,
        str(id),
        allowed_connection_ids=allowed_connection_ids,
    )
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.patch(
    "/conversations/{id}",
    response_model=SingleEnvelope[sch.ConversationView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Current ConversationView.version as \"<version>\"",
                "schema": {"type": "string"},
            }
        ]
    },
)
def patch_conversation(id: UUID, body: sch.PatchConversationRequest, request: Request):
    actor, session_id = _guard(request, "conversations.update", mutation=True)
    version = _if_match_version(request)
    row = service.patch_conversation(
        _tenant_id(session_id),
        _member_id(actor),
        str(id),
        expected_version=version,
        changes=body.model_dump(exclude_unset=True),
    )
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/conversations/{id}/assign",
    response_model=SingleEnvelope[sch.ConversationView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Current ConversationView.version as \"<version>\"",
                "schema": {"type": "string"},
            }
        ]
    },
)
def assign_conversation(id: UUID, body: sch.AssignConversationRequest, request: Request):
    actor, session_id = _guard(request, "conversations.assign", mutation=True)
    version = _if_match_version(request)
    row = service.assign_conversation(
        _tenant_id(session_id),
        _member_id(actor),
        str(id),
        target_membership_id=str(body.membership_id),
        expected_version=version,
    )
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/conversations/{id}/read",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def read_conversation(id: UUID, body: sch.MarkConversationReadRequest, request: Request):
    actor, session_id = _guard(request, "messages.read", mutation=True)
    service.mark_read(
        _tenant_id(session_id),
        _member_id(actor),
        str(id),
        last_message_id=str(body.last_message_id),
    )
    return Response(status_code=204)


@router.get(
    "/conversations/{id}/messages",
    response_model=ListEnvelope[sch.MessageView | sch.ApiMessageView],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_conversation_messages(
    id: UUID,
    actor: Annotated[ReaderActor, Depends(resolve_message_reader)],
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    _, allowed_connection_ids = _reader_context(actor)
    rows, next_cursor = service.list_messages(
        actor.tenant_id,
        str(id),
        allowed_connection_ids=allowed_connection_ids,
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.get(
    "/conversations/{id}/reply-bases",
    response_model=SingleEnvelope[sch.ReplyBasesView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_reply_bases(
    id: UUID,
    request: Request,
    limit: int = Query(default=20, ge=1, le=50),
):
    actor, session_id = _guard(request, "messages.read")
    row = outbound.list_reply_bases(
        _tenant_id(session_id),
        str(id),
        limit=limit,
        member_id=_member_id(actor),
        settings=request.app.state.settings,
    )
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/conversations/{id}/messages",
    status_code=202,
    response_model=SingleEnvelope[sch.MessageView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], SEND_MESSAGE_RESPONSES),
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
def send_conversation_message(
    id: UUID,
    body: sch.SendMessageRequest,
    request: Request,
):
    actor, session_id = _guard(request, "messages.send", mutation=True)
    _require_idempotency_key(request)
    if body.kind == "media":
        row, _ = outbound.enqueue_media_message(
            _tenant_id(session_id),
            _member_id(actor),
            str(id),
            settings=request.app.state.settings,
            client_message_id=str(body.client_message_id),
            file_id=str(body.file_id),
            caption=body.caption,
            business_basis_id=str(body.business_basis.id),
        )
    elif body.kind == "template":
        row, _ = outbound.enqueue_template_message(
            _tenant_id(session_id),
            _member_id(actor),
            str(id),
            settings=request.app.state.settings,
            client_message_id=str(body.client_message_id),
            message_template_id=str(body.message_template_id),
            locale=body.locale,
            variables=body.variables,
            purpose=body.purpose,
            business_basis_type=body.business_basis.type,
            business_basis_id=str(body.business_basis.id),
        )
    else:
        row, _ = outbound.enqueue_text_message(
            _tenant_id(session_id),
            _member_id(actor),
            str(id),
            settings=request.app.state.settings,
            client_message_id=str(body.client_message_id),
            text=body.text,
            business_basis_id=str(body.business_basis.id),
        )
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/messages/{id}/attachment-tickets",
    response_model=SingleEnvelope[DownloadTicketView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def create_message_attachment_ticket(
    id: UUID,
    request: Request,
    response: Response,
):
    actor, session_id = _guard(request, "messages.read", mutation=True)
    data = issue_message_attachment_download_ticket(
        _tenant_id(session_id),
        _member_id(actor),
        session_id,
        str(id),
    )
    response.headers["Cache-Control"] = "no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.get(
    "/messages/{id}",
    response_model=SingleEnvelope[sch.MessageView | sch.ApiMessageView],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_message(
    id: UUID,
    actor: Annotated[ReaderActor, Depends(resolve_message_reader)],
):
    _, allowed_connection_ids = _reader_context(actor)
    row = service.get_message(
        actor.tenant_id,
        str(id),
        allowed_connection_ids=allowed_connection_ids,
    )
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/messages/{id}/reconciliation",
    response_model=SingleEnvelope[sch.MessageReconciliationResult],
    dependencies=[Depends(M_SESSION)],
    # 补账成功后会返回当前消息版本和禁用缓存标记，OpenAPI 必须与客户端可依赖的响应头一致。
    responses=cast(
        dict[int | str, dict[str, Any]],
        {
            200: {
                "headers": {
                    "ETag": {
                        "description": "Current message version",
                        "schema": {"type": "string"},
                    },
                    "Cache-Control": {
                        "description": "private, no-store",
                        "schema": {"type": "string"},
                    },
                }
            },
            **PRECONDITION_RESPONSES,
        },
    ),
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": 'Current message version as "<version>"',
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
def reconcile_message(
    id: UUID,
    body: sch.ManualMessageReconciliationRequest,
    request: Request,
    response: Response,
):
    actor, session_id = _guard(request, "messages.reconcile", mutation=True)
    version = _if_match_version(request)
    idempotency_key = _require_idempotency_key(request)
    result = manual_reconciliation.reconcile_unknown_message(
        _tenant_id(session_id),
        _member_id(actor),
        str(id),
        expected_version=version,
        idempotency_key=idempotency_key,
        target_status=body.target_status,
        evidence_kind=body.evidence_kind,
        evidence_ref=body.evidence_ref,
        observed_at=body.observed_at,
        trace_id=get_request_id(),
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["ETag"] = f'"{result["message"]["version"]}"'
    return SingleEnvelope(data=result, trace_id=get_request_id())
