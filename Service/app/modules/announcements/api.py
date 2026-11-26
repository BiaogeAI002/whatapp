"""F20.03-A M-only announcement management API."""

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
from app.modules.announcements import schemas as sch
from app.modules.announcements import service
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

router = APIRouter(tags=["announcements"])
# G10：默认错误集不含 428；需要 428 的 operation 显式用 PRECONDITION_RESPONSES。
ERROR_RESPONSES = {
    **AUTH_ERROR_RESPONSES,
}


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


def _etag(version: int) -> str:
    return f'"{version}"'


@router.get(
    "/announcements/organizations",
    response_model=ListEnvelope[sch.AnnouncementOrganizationView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_announcement_organizations(request: Request):
    tenant_id, _ = _member_context(request, "announcements.read")
    rows = service.list_organizations(tenant_id)
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=len(rows), next_cursor=None),
        trace_id=get_request_id(),
    )


@router.get(
    "/announcements",
    response_model=ListEnvelope[sch.AnnouncementView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_announcements(
    request: Request,
    q: str | None = Query(default=None, max_length=100),
    published: bool | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    tenant_id, _ = _member_context(request, "announcements.read")
    rows, next_cursor = service.list_announcements(
        tenant_id,
        q=q,
        published=published,
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.get(
    "/announcements/{id}",
    response_model=SingleEnvelope[sch.AnnouncementView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_announcement(id: UUID, request: Request, response: Response):
    tenant_id, _ = _member_context(request, "announcements.read")
    row = service.get_announcement(tenant_id, str(id))
    response.headers["ETag"] = _etag(row["version"])
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/announcements",
    status_code=201,
    response_model=SingleEnvelope[sch.AnnouncementView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(
        dict[int | str, dict[str, Any]],
        {
            200: {"model": SingleEnvelope[sch.AnnouncementView]},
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
def create_announcement(
    body: sch.CreateAnnouncementRequest,
    request: Request,
    response: Response,
):
    tenant_id, member_id = _member_context(
        request,
        "announcements.write",
        mutation=True,
    )
    row, created = service.create_announcement(
        tenant_id,
        member_id,
        title=body.title,
        body=body.body,
        organization_ids=[str(value) for value in body.organization_ids],
        expires_at=body.expires_at,
        idempotency_key=_require_idempotency_key(request),
    )
    response.status_code = 201 if created else 200
    response.headers["ETag"] = _etag(row["version"])
    response.headers["Location"] = f"/api/v1/announcements/{row['id']}"
    response.headers["Cache-Control"] = "no-store"
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.patch(
    "/announcements/{id}",
    response_model=SingleEnvelope[sch.AnnouncementView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Quoted announcement version",
                "schema": {"type": "string"},
            }
        ]
    },
)
def patch_announcement(
    id: UUID,
    body: sch.PatchAnnouncementRequest,
    request: Request,
    response: Response,
):
    tenant_id, _ = _member_context(
        request,
        "announcements.write",
        mutation=True,
    )
    row = service.patch_announcement(
        tenant_id,
        str(id),
        expected_version=_if_match_version(request),
        changes=body.model_dump(exclude_unset=True),
    )
    response.headers["ETag"] = _etag(row["version"])
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.delete(
    "/announcements/{id}",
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
                "description": "Quoted announcement version",
                "schema": {"type": "string"},
            }
        ]
    },
)
def stop_announcement(id: UUID, request: Request):
    tenant_id, _ = _member_context(
        request,
        "announcements.write",
        mutation=True,
    )
    service.stop_announcement(
        tenant_id,
        str(id),
        expected_version=_if_match_version(request),
    )
    return Response(status_code=204)
