"""F20.01-A private upload routes."""

from typing import Any, cast

from fastapi import APIRouter, Depends, Request, Response

from app.contracts.schemas import ErrorBody, SingleEnvelope
from app.core.errors import AUTH_REQUIRED
from app.core.request_id import get_request_id
from app.modules.files import schemas as sch
from app.modules.files import service
from app.modules.identity.api import (
    AUTH_ERROR_RESPONSES,
    M_SESSION,
    _actor,
    _require_idempotency_key,
    _require_permission,
    _tenant_id,
    check_csrf,
)
from app.modules.identity.services.common import ServiceError

router = APIRouter(tags=["files"])
ERROR_RESPONSES = {**AUTH_ERROR_RESPONSES, 410: {"model": ErrorBody}, 413: {"model": ErrorBody}}


def _guard(request: Request) -> tuple[str, str]:
    actor, session_id = _actor(request)
    _require_permission(actor, "files.write")
    check_csrf(request, session_id)
    member = actor.get("member")
    if not isinstance(member, dict) or not isinstance(member.get("id"), str):
        raise ServiceError(AUTH_REQUIRED, "会话缺少成员身份", status_code=401)
    return _tenant_id(session_id), member["id"]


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
                "schema": {"type": "string", "minLength": 16, "maxLength": 128},
            }
        ]
    },
)
def create_upload_intent(
    body: sch.UploadIntentRequest,
    request: Request,
    response: Response,
):
    tenant_id, member_id = _guard(request)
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
    tenant_id, member_id = _guard(request)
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
