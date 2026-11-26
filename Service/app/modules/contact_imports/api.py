"""F10.01A M-only manual contact import routes."""

from typing import Any, cast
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
from app.modules.contact_imports import schemas as sch
from app.modules.contact_imports import service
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
from app.modules.identity.schemas import JobView
from app.modules.identity.services.common import ServiceError

router = APIRouter(tags=["contact-imports"])
# G10：默认错误集不含 428；需要 428 的 operation 显式用 PRECONDITION_RESPONSES。
ERROR_RESPONSES = {**AUTH_ERROR_RESPONSES}


def _guard(
    request: Request,
    *,
    mutation: bool = False,
) -> tuple[str, dict[str, Any]]:
    actor, session_id = _actor(request)
    _require_permission(actor, "contacts.import")
    if mutation:
        check_csrf(request, session_id)
    return _tenant_id(session_id), actor


def _file_guard(
    request: Request,
    *,
    mutation: bool = False,
) -> tuple[str, dict[str, Any]]:
    tenant_id, actor = _guard(request, mutation=mutation)
    _require_permission(actor, "files.read")
    return tenant_id, actor


def _full_phone(actor: dict[str, Any]) -> bool:
    try:
        _require_permission(actor, "contacts.pii.read")
    except ServiceError:
        return False
    return True


def _member_id(actor: dict[str, Any]) -> str:
    member = actor.get("member")
    if not isinstance(member, dict):
        raise ServiceError(AUTH_REQUIRED, "会话缺少成员身份", status_code=401)
    member_id = member.get("id")
    if not isinstance(member_id, str):
        raise ServiceError(AUTH_REQUIRED, "会话缺少成员身份", status_code=401)
    return member_id


@router.post(
    "/contact-imports/manual",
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
def create_manual_import(
    body: sch.CreateManualImportRequest,
    request: Request,
):
    tenant_id, actor = _guard(request, mutation=True)
    data, _ = service.create_manual_import(
        tenant_id,
        _member_id(actor),
        body,
        idempotency_key=_require_idempotency_key(request),
        settings=request.app.state.settings,
    )
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.post(
    "/contact-imports",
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
def create_file_contact_import(
    body: sch.CreateFileImportRequest,
    request: Request,
):
    tenant_id, actor = _file_guard(request, mutation=True)
    data, _ = service.create_file_import(
        tenant_id,
        _member_id(actor),
        body,
        idempotency_key=_require_idempotency_key(request),
        settings=request.app.state.settings,
    )
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.get(
    "/contact-imports/files/{file_id}/columns",
    response_model=SingleEnvelope[sch.ContactImportFileColumns],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def inspect_contact_import_file(file_id: UUID, request: Request):
    tenant_id, _ = _file_guard(request)
    data = service.inspect_ready_file_columns(
        tenant_id,
        str(file_id),
        settings=request.app.state.settings,
    )
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.get(
    "/contact-imports/{id}",
    response_model=SingleEnvelope[sch.ContactImportView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_contact_import(id: UUID, request: Request, response: Response):
    tenant_id, _ = _guard(request)
    data = service.get_import(tenant_id, str(id))
    response.headers["ETag"] = f'"{data["version"]}"'
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.get(
    "/contact-imports/{id}/rows",
    response_model=ListEnvelope[sch.ContactImportRowView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_contact_import_rows(
    id: UUID,
    request: Request,
    disposition: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    if disposition not in {None, "valid", "error", "duplicate", "conflict"}:
        raise ServiceError("INVALID_REQUEST", "disposition 无效", status_code=400)
    tenant_id, actor = _guard(request)
    rows, next_cursor = service.list_import_rows(
        tenant_id,
        str(id),
        disposition=disposition,
        full_phone=_full_phone(actor),
        limit=limit,
        cursor=cursor,
        settings=request.app.state.settings,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.patch(
    "/contact-imports/{id}/row-resolutions",
    status_code=202,
    response_model=SingleEnvelope[JobView],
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
def resolve_contact_import(
    id: UUID,
    body: sch.ResolveContactImportRequest,
    request: Request,
):
    tenant_id, _ = _guard(request, mutation=True)
    data = service.resolve_import(
        tenant_id,
        str(id),
        expected_version=_if_match_version(request),
        body=body,
    )
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.post(
    "/contact-imports/{id}/confirm",
    status_code=202,
    response_model=SingleEnvelope[JobView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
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
def confirm_contact_import(
    id: UUID,
    body: sch.ConfirmContactImportRequest,
    request: Request,
):
    tenant_id, actor = _guard(request, mutation=True)
    data, _ = service.confirm_import(
        tenant_id,
        _member_id(actor),
        str(id),
        expected_version=_if_match_version(request),
        body=body,
        idempotency_key=_require_idempotency_key(request),
    )
    return SingleEnvelope(data=data, trace_id=get_request_id())
