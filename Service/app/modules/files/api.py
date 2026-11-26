"""F20.01-A private upload routes."""

from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import FileResponse

from app.contracts.schemas import (
    IDEMPOTENCY_KEY_PATTERN,
    ErrorBody,
    ListEnvelope,
    PageMeta,
    SingleEnvelope,
)
from app.core.errors import AUTH_REQUIRED, INVALID_REQUEST
from app.core.request_id import get_request_id
from app.modules.exports.schemas import DownloadTicketView
from app.modules.files import media_library, service
from app.modules.files import schemas as sch
from app.modules.files.downloads import (
    authorize_private_file_download,
    issue_private_file_download_ticket,
)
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
from app.modules.identity.schemas import JobView
from app.modules.identity.services.common import ServiceError

router = APIRouter(tags=["files"])
ERROR_RESPONSES = {**AUTH_ERROR_RESPONSES, 410: {"model": ErrorBody}, 413: {"model": ErrorBody}}


def _guard(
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


def _download_private_file(ticket: str, request: Request) -> FileResponse:
    actor, session_id = _actor(request)
    member = actor.get("member")
    if not isinstance(member, dict) or not isinstance(member.get("id"), str):
        raise ServiceError(AUTH_REQUIRED, "会话缺少成员身份", status_code=401)
    download = authorize_private_file_download(
        _tenant_id(session_id),
        member["id"],
        session_id,
        ticket,
        settings=request.app.state.settings,
    )
    return FileResponse(
        download.path,
        media_type=download.media_type,
        filename=download.filename,
        content_disposition_type=download.disposition,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/file-downloads/{ticket}",
    response_class=FileResponse,
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def download_private_file(ticket: str, request: Request):
    return _download_private_file(ticket, request)


@router.head(
    "/file-downloads/{ticket}",
    response_class=FileResponse,
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def inspect_private_download(ticket: str, request: Request):
    return _download_private_file(ticket, request)


@router.post(
    "/files/{id}/download-tickets",
    response_model=SingleEnvelope[DownloadTicketView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def create_private_file_download_ticket(
    id: UUID,
    request: Request,
    response: Response,
):
    tenant_id, member_id = _guard(request, "files.read", mutation=True)
    _, session_id = _actor(request)
    data = issue_private_file_download_ticket(
        tenant_id,
        member_id,
        session_id,
        str(id),
    )
    response.headers["Cache-Control"] = "no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.post(
    "/files/upload-intents",
    status_code=201,
    response_model=SingleEnvelope[sch.UploadIntentView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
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
def create_upload_intent(
    body: sch.UploadIntentRequest,
    request: Request,
    response: Response,
):
    tenant_id, member_id = _guard(request, "files.write", mutation=True)
    data, _ = service.create_upload_intent(
        tenant_id,
        member_id,
        body,
        idempotency_key=_require_idempotency_key(request),
        settings=request.app.state.settings,
    )
    response.status_code = 201
    response.headers["ETag"] = f'"{data["version"]}"'
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.put(
    "/file-uploads/{token}",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
async def upload_private_file(
    token: str,
    request: Request,
) -> Response:
    tenant_id, member_id = _guard(request, "files.write", mutation=True)
    raw_length = request.headers.get("content-length")
    try:
        content_length = int(raw_length) if raw_length is not None else None
    except ValueError:
        content_length = -1
    await service.store_upload(
        tenant_id,
        member_id,
        token,
        request.stream(),
        content_length=content_length,
        settings=request.app.state.settings,
    )
    return Response(status_code=204)


@router.post(
    "/files/{id}/complete",
    status_code=202,
    response_model=SingleEnvelope[JobView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def complete_private_file(
    id: UUID,
    body: sch.CompleteFileRequest,
    request: Request,
):
    tenant_id, member_id = _guard(request, "files.write", mutation=True)
    data = service.complete_file(
        tenant_id,
        member_id,
        str(id),
        body,
        settings=request.app.state.settings,
    )
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.delete(
    "/files/{id}",
    status_code=202,
    response_model=SingleEnvelope[JobView],
    dependencies=[Depends(M_SESSION)],
    responses={
        # files 模块有模块专属 410/413，不能直接换成 PRECONDITION_RESPONSES；
        # 用模块 ERROR_RESPONSES（无 428）+ 显式 428，保留 410/413。
        **cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
        428: {"model": ErrorBody},
    },
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Quoted File version",
                "schema": {"type": "string"},
            },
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
            },
        ]
    },
)
def delete_private_file(id: UUID, request: Request):
    tenant_id, member_id = _guard(request, "files.write", mutation=True)
    data = service.request_file_deletion(
        tenant_id,
        member_id,
        str(id),
        expected_version=_if_match_version(request),
        idempotency_key=_require_idempotency_key(request),
    )
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.get(
    "/files",
    response_model=ListEnvelope[sch.FileView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_private_files(
    request: Request,
    purpose: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=128),
):
    tenant_id, _ = _guard(request, "files.read")
    valid_statuses = {
        "pending_upload",
        "quarantined",
        "scanning",
        "ready",
        "rejected",
        "retrying",
        "failed",
        "deleted",
    }
    if purpose not in {None, "contact_import", "export"}:
        raise ServiceError(INVALID_REQUEST, "purpose 无效", status_code=400)
    if status not in {None, *valid_statuses}:
        raise ServiceError(INVALID_REQUEST, "status 无效", status_code=400)
    rows, next_cursor = service.list_files(
        tenant_id,
        purpose=purpose,
        status=status,
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


_LIBRARY_CURSOR_MAX_LENGTH = 512


@router.get(
    "/message-attachments",
    response_model=ListEnvelope[sch.MessageAttachmentLibraryView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(
        dict[int | str, dict[str, Any]],
        {
            **ERROR_RESPONSES,
            200: {
                "headers": {
                    "Cache-Control": {
                        "description": "private, no-store",
                        "schema": {"type": "string"},
                    }
                }
            },
        },
    ),
)
def list_message_attachments(
    request: Request,
    response: Response,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
):
    """D11：本人已就绪的外发附件历史；只读，不签票据，不复用 /files。

    权限：M 会话 + `messages.send`，不要求 `files.read`。
    `limit` 非法（越界/非整数）→ 422 VALIDATION_FAILED；游标畸形/篡改/越域
    → 400 INVALID_REQUEST。成功响应带 `Cache-Control: private, no-store`。

    不提供下载/预览/删除；“可选”不代表可发送，发送端仍实时校验会话、联系人、
    连接、能力、文件状态与额度。
    """
    tenant_id, member_id = _guard(request, "messages.send")
    # 框架级 max_length 会把超长游标判成 422；游标语义统一在鉴权后按 400 处理。
    if cursor is not None and len(cursor) > _LIBRARY_CURSOR_MAX_LENGTH:
        raise ServiceError(INVALID_REQUEST, "游标无效", status_code=400)
    settings = request.app.state.settings
    try:
        secret = settings.signing_secret
    except ValueError as exc:
        # 游标签名密钥缺失就拒绝服务，绝不降级到固定密钥。
        raise ServiceError(
            "SERVICE_UNAVAILABLE",
            "列表游标签名密钥未配置",
            status_code=503,
        ) from exc
    rows, next_cursor = media_library.list_own_ready_attachments(
        tenant_id=tenant_id,
        member_id=member_id,
        limit=limit,
        cursor=cursor,
        max_bytes=settings.file_upload_max_bytes,
        secret=secret,
    )
    response.headers["Cache-Control"] = "private, no-store"
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.get(
    "/files/{id}",
    response_model=SingleEnvelope[sch.FileView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_private_file(
    id: UUID,
    request: Request,
    response: Response,
):
    tenant_id, _ = _guard(request, "files.read")
    data = service.get_file(tenant_id, str(id))
    response.headers["ETag"] = f'"{data["version"]}"'
    return SingleEnvelope(data=data, trace_id=get_request_id())
