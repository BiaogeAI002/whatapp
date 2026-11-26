"""F20.03-B M-only dictionary management API."""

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
from app.modules.dictionaries import schemas as sch
from app.modules.dictionaries import service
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

router = APIRouter(tags=["dictionaries"])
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
    "/dictionaries",
    response_model=ListEnvelope[sch.DictionaryValueView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_dictionary_values(
    request: Request,
    q: str | None = Query(default=None, max_length=100),
    category: Annotated[sch.DictionaryCategory | None, Query()] = None,
    enabled: bool | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    tenant_id, _ = _member_context(request, "dictionaries.read")
    rows, next_cursor = service.list_dictionary_values(
        tenant_id,
        q=q,
        category=category,
        enabled=enabled,
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.get(
    "/dictionaries/{id}",
    response_model=SingleEnvelope[sch.DictionaryValueView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_dictionary_value(id: UUID, request: Request, response: Response):
    tenant_id, _ = _member_context(request, "dictionaries.read")
    row = service.get_dictionary_value(tenant_id, str(id))
    response.headers["ETag"] = _etag(row["version"])
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/dictionaries",
    status_code=201,
    response_model=SingleEnvelope[sch.DictionaryValueView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(
        dict[int | str, dict[str, Any]],
        {
            200: {"model": SingleEnvelope[sch.DictionaryValueView]},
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
def create_dictionary_value(
    body: sch.CreateDictionaryValueRequest,
    request: Request,
    response: Response,
):
    tenant_id, member_id = _member_context(
        request,
        "dictionaries.write",
        mutation=True,
    )
    row, created = service.create_dictionary_value(
        tenant_id,
        member_id,
        category=body.category,
        code=body.code,
        label=body.label,
        enabled=body.enabled,
        idempotency_key=_require_idempotency_key(request),
    )
    response.status_code = 201 if created else 200
    response.headers["ETag"] = _etag(row["version"])
    response.headers["Location"] = f"/api/v1/dictionaries/{row['id']}"
    response.headers["Cache-Control"] = "no-store"
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.patch(
    "/dictionaries/{id}",
    response_model=SingleEnvelope[sch.DictionaryValueView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Quoted dictionary value version",
                "schema": {"type": "string"},
            }
        ]
    },
)
def patch_dictionary_value(
    id: UUID,
    body: sch.PatchDictionaryValueRequest,
    request: Request,
    response: Response,
):
    tenant_id, _ = _member_context(
        request,
        "dictionaries.write",
        mutation=True,
    )
    row = service.patch_dictionary_value(
        tenant_id,
        str(id),
        expected_version=_if_match_version(request),
        changes=body.model_dump(exclude_unset=True),
    )
    response.headers["ETag"] = _etag(row["version"])
    return SingleEnvelope(data=row, trace_id=get_request_id())
