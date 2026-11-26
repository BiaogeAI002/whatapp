"""M-only API key lifecycle and request observability routes."""

from datetime import datetime
from typing import Annotated, Any, Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.contracts.schemas import (
    IDEMPOTENCY_KEY_PATTERN,
    ListEnvelope,
    PageMeta,
    SingleEnvelope,
)
from app.core.request_id import get_request_id
from app.modules.connections import service as connection_service
from app.modules.developer import artifacts, observability, service
from app.modules.developer import observability_schemas as obs_sch
from app.modules.developer import schemas as sch
from app.modules.identity.api import (
    AUTH_ERROR_RESPONSES,
    M_SESSION,
    PRECONDITION_RESPONSES,
    _actor,
    _effective_permissions,
    _if_match_version,
    _require_idempotency_key,
    _require_permission,
    _tenant_id,
    check_csrf,
)
from app.modules.identity.schemas import JobView
from app.modules.identity.services.common import ServiceError

router = APIRouter(tags=["developer"])
# G10：默认错误集不含 428；需要 428 的 operation 显式用 PRECONDITION_RESPONSES。
ERROR_RESPONSES = {
    **AUTH_ERROR_RESPONSES,
}


def _guard(
    request: Request,
    permission: str,
    *,
    mutation: bool = False,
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
    value = member.get("id")
    if not isinstance(value, str) or not value:
        raise ServiceError("AUTH_REQUIRED", "会话缺少成员身份", status_code=401)
    return value


def _artifact_response(artifact: artifacts.DeveloperArtifact) -> Response:
    return Response(
        content=artifact.content,
        media_type="application/json",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'attachment; filename="{artifact.filename}"',
            "ETag": artifact.etag,
            "X-Content-SHA256": artifact.sha256,
        },
    )


@router.get(
    "/developer/specification",
    response_class=Response,
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
)
def download_developer_specification(request: Request) -> Response:
    _guard(request, "api_keys.read")
    return _artifact_response(artifacts.load_specification())


@router.get(
    "/developer/demo",
    response_class=Response,
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
)
def download_developer_demo(request: Request) -> Response:
    _guard(request, "api_keys.read")
    return _artifact_response(artifacts.load_demo())


@router.post(
    "/api-tests",
    status_code=202,
    response_model=SingleEnvelope[JobView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
)
def create_api_test(body: sch.CreateApiTestRequest, request: Request):
    actor, session_id = _guard(request, "api_keys.read", mutation=True)
    _require_permission(actor, "connections.read")
    service.require_mfa_verified(session_id)
    row = connection_service.create_read_connection_api_test(
        _tenant_id(session_id),
        str(body.connection_id),
        initiator_id=_member_id(actor),
    )
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.get(
    "/api-keys",
    response_model=ListEnvelope[sch.ApiKeyView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_api_keys(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    _, session_id = _guard(request, "api_keys.read")
    rows, next_cursor = service.list_api_keys(
        _tenant_id(session_id),
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.post(
    "/api-keys",
    status_code=201,
    response_model=SingleEnvelope[sch.ApiKeyIssueView],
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
def create_api_key(
    body: sch.CreateApiKeyRequest,
    request: Request,
    response: Response,
):
    actor, session_id = _guard(request, "api_keys.create", mutation=True)
    idempotency_key = _require_idempotency_key(request)
    data = service.create_api_key(
        _tenant_id(session_id),
        _member_id(actor),
        actor_permissions=_effective_permissions(actor),
        name=body.name,
        scopes=body.scopes,
        connection_ids=[str(value) for value in body.resource_scope.connection_ids],
        expires_at=body.expires_at,
        idempotency_key=idempotency_key,
    )
    response.headers["Cache-Control"] = "no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.post(
    "/api-keys/{id}/rotate",
    response_model=SingleEnvelope[sch.ApiKeyIssueView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": 'Current API key version as "<version>"',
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
def rotate_api_key(id: UUID, request: Request, response: Response):
    actor, session_id = _guard(request, "api_keys.rotate", mutation=True)
    version = _if_match_version(request)
    idempotency_key = _require_idempotency_key(request)
    data = service.rotate_api_key(
        _tenant_id(session_id),
        _member_id(actor),
        str(id),
        expected_version=version,
        idempotency_key=idempotency_key,
    )
    response.headers["Cache-Control"] = "no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.delete(
    "/api-keys/{id}",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def revoke_api_key(id: UUID, request: Request):
    _, session_id = _guard(request, "api_keys.revoke", mutation=True)
    service.revoke_api_key(_tenant_id(session_id), str(id))
    return Response(status_code=204)


@router.get(
    "/api-requests",
    response_model=ListEnvelope[obs_sch.ApiRequestView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_api_requests(
    request: Request,
    created_from: Annotated[datetime | None, Query(alias="from")] = None,
    created_to: Annotated[datetime | None, Query(alias="to")] = None,
    key_id: Annotated[UUID | None, Query()] = None,
    actor_id: Annotated[UUID | None, Query()] = None,
    route: Annotated[str | None, Query(max_length=255)] = None,
    method: Annotated[str | None, Query(max_length=8)] = None,
    status_code: Annotated[int | None, Query(ge=100, le=599)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
):
    _, session_id = _guard(request, "api_requests.read")
    rows, next_cursor = observability.list_api_requests(
        _tenant_id(session_id),
        created_from=created_from,
        created_to=created_to,
        key_id=str(key_id) if key_id else None,
        actor_id=str(actor_id) if actor_id else None,
        route=route,
        method=method,
        status_code=status_code,
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.get(
    "/api-usage",
    response_model=SingleEnvelope[obs_sch.ApiUsageView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_api_usage(
    request: Request,
    created_from: Annotated[datetime | None, Query(alias="from")] = None,
    created_to: Annotated[datetime | None, Query(alias="to")] = None,
    key_id: Annotated[UUID | None, Query()] = None,
    actor_id: Annotated[UUID | None, Query()] = None,
    group_by: Annotated[Literal["actor", "route"], Query()] = "route",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    actor, session_id = _guard(request, "api_usage.read")
    # Actor/key dimensions expose stable internal identifiers. Route totals remain independently
    # useful, while identity dimensions require the same detail permission as the request list.
    if group_by == "actor" or key_id is not None or actor_id is not None:
        _require_permission(actor, "api_requests.read")
    data = observability.get_api_usage(
        _tenant_id(session_id),
        created_from=created_from,
        created_to=created_to,
        key_id=str(key_id) if key_id else None,
        actor_id=str(actor_id) if actor_id else None,
        group_by=group_by,
        limit=limit,
    )
    return SingleEnvelope(data=data, trace_id=get_request_id())
