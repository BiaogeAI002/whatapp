"""F10-A M-only contact and consent API."""

from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.contracts.schemas import ListEnvelope, PageMeta, SingleEnvelope
from app.core.request_id import get_request_id
from app.modules.contacts import schemas as sch
from app.modules.contacts import service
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

router = APIRouter(tags=["contacts"])
# G10：默认错误集不含 428；需要 428 的 operation 显式用 PRECONDITION_RESPONSES。
ERROR_RESPONSES = {**AUTH_ERROR_RESPONSES}


def _guard(
    request: Request,
    permission: str,
    *,
    mutation: bool = False,
) -> tuple[str, dict[str, Any]]:
    actor, session_id = _actor(request)
    _require_permission(actor, permission)
    if mutation:
        check_csrf(request, session_id)
    return _tenant_id(session_id), actor


def _full_phone(actor: dict[str, Any]) -> bool:
    try:
        _require_permission(actor, "contacts.pii.read")
    except ServiceError:
        return False
    return True


def _etag(version: int) -> str:
    return f'"{version}"'


@router.get(
    "/contacts",
    response_model=ListEnvelope[sch.ContactView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_contacts(
    request: Request,
    q: str | None = Query(default=None, max_length=100),
    tag: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    tenant_id, actor = _guard(request, "contacts.read")
    rows, next_cursor = service.list_contacts(
        tenant_id,
        q=q,
        tag=tag,
        full_phone=_full_phone(actor),
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.post(
    "/contacts",
    status_code=201,
    response_model=SingleEnvelope[sch.ContactView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(
        dict[int | str, dict[str, Any]],
        {
            200: {"model": SingleEnvelope[sch.ContactView]},
            **ERROR_RESPONSES,
        },
    ),
)
def create_contact(
    body: sch.CreateContactRequest,
    request: Request,
    response: Response,
):
    tenant_id, actor = _guard(request, "contacts.write", mutation=True)
    row, created = service.create_contact(
        tenant_id,
        phone=body.phone,
        default_region=body.default_region,
        display_name=body.display_name,
        source=body.source,
        tags=body.tags,
        full_phone=_full_phone(actor),
    )
    response.status_code = 201 if created else 200
    response.headers["ETag"] = _etag(row["version"])
    response.headers["Location"] = f"/api/v1/contacts/{row['id']}"
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.get(
    "/contacts/{id}",
    response_model=SingleEnvelope[sch.ContactView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_contact(id: UUID, request: Request, response: Response):
    tenant_id, actor = _guard(request, "contacts.read")
    row = service.get_contact(
        tenant_id,
        str(id),
        full_phone=_full_phone(actor),
    )
    response.headers["ETag"] = _etag(row["version"])
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.patch(
    "/contacts/{id}",
    response_model=SingleEnvelope[sch.ContactView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    openapi_extra={
        "parameters": [{
            "name": "If-Match",
            "in": "header",
            "required": True,
            "description": "Quoted contact version",
            "schema": {"type": "string"},
        }]
    },
)
def patch_contact(
    id: UUID,
    body: sch.PatchContactRequest,
    request: Request,
    response: Response,
):
    tenant_id, actor = _guard(request, "contacts.write", mutation=True)
    if not body.model_fields_set:
        raise ServiceError("INVALID_REQUEST", "至少需要一个修改字段", status_code=400)
    row = service.patch_contact(
        tenant_id,
        str(id),
        expected_version=_if_match_version(request),
        changes=body.model_dump(exclude_unset=True),
        full_phone=_full_phone(actor),
    )
    response.headers["ETag"] = _etag(row["version"])
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.get(
    "/contacts/{id}/consents",
    response_model=ListEnvelope[sch.ConsentEventView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_consents(
    id: UUID, request: Request,
    limit: int = Query(default=100, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    tenant_id, _ = _guard(request, "contacts.read")
    rows, next_cursor = service.list_consents(tenant_id, str(id), limit=limit, cursor=cursor)
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.post(
    "/contacts/{id}/consents",
    status_code=201,
    response_model=SingleEnvelope[sch.ConsentEventView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def create_consent(
    id: UUID,
    body: sch.ConsentEventRequest,
    request: Request,
):
    tenant_id, _ = _guard(request, "contacts.consent", mutation=True)
    row = service.create_consent(
        tenant_id,
        str(id),
        channel=body.channel,
        purpose=body.purpose,
        action=body.action,
        source=body.source,
        evidence_ref=body.evidence_ref,
        policy_version=body.policy_version,
        occurred_at=body.occurred_at,
    )
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/contacts/{id}/opt-out",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def opt_out_contact(
    id: UUID,
    body: sch.OptOutRequest,
    request: Request,
):
    tenant_id, _ = _guard(request, "contacts.consent", mutation=True)
    service.opt_out(
        tenant_id,
        str(id),
        channel=body.channel,
        reason=body.reason,
    )
    return Response(status_code=204)
