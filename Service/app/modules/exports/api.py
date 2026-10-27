"""F10.01-C M-only import-error export routes."""

from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.contracts.schemas import ErrorBody, SingleEnvelope
from app.core.errors import AUTH_REQUIRED
from app.core.request_id import get_request_id
from app.modules.exports import schemas as sch
from app.modules.exports import service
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

router = APIRouter(tags=["exports"])
ERROR_RESPONSES = {**AUTH_ERROR_RESPONSES, 428: {"model": ErrorBody}}


def _guard(
    request: Request,
    *,
    mutation: bool = False,
) -> tuple[str, str]:
    actor, session_id = _actor(request)
    _require_permission(actor, "contacts.import")
    if mutation:
        check_csrf(request, session_id)
    member = actor.get("member")
    if not isinstance(member, dict) or not isinstance(member.get("id"), str):
        raise ServiceError(AUTH_REQUIRED, "会话缺少成员身份", status_code=401)
    return _tenant_id(session_id), member["id"]


@router.post(
    "/exports",
    status_code=202,
    response_model=SingleEnvelope[JobView],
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
def create_export(body: sch.CreateExportRequest, request: Request):
    tenant_id, member_id = _guard(request, mutation=True)
    if not isinstance(body, sch.ImportErrorsExportRequest):
        raise ServiceError(
            "EXPORT_DATASET_UNSUPPORTED",
            "联系人导出尚未接入",
            status_code=422,
        )
    data, _ = service.create_import_error_export(
        tenant_id,
        member_id,
        body,
        idempotency_key=_require_idempotency_key(request),
    )
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.get(
    "/exports/{id}",
    response_model=SingleEnvelope[sch.ExportView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_export(id: UUID, request: Request):
    tenant_id, _ = _guard(request)
    return SingleEnvelope(
        data=service.get_export(tenant_id, str(id)),
        trace_id=get_request_id(),
    )


@router.post(
    "/exports/{id}/download-tickets",
    response_model=SingleEnvelope[sch.DownloadTicketView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def create_export_download_ticket(
    id: UUID,
    request: Request,
    response: Response,
):
    tenant_id, member_id = _guard(request, mutation=True)
    _, session_id = _actor(request)
    data = service.issue_export_download_ticket(
        tenant_id,
        member_id,
        session_id,
        str(id),
    )
    response.headers["Cache-Control"] = "no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())
