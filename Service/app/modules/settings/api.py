"""F19.01-A M-only branding configuration API."""

from typing import Any, cast

from fastapi import APIRouter, Depends, Query, Request, Response

from app.contracts.schemas import (
    IDEMPOTENCY_KEY_PATTERN,
    ListEnvelope,
    PageMeta,
    SingleEnvelope,
)
from app.core.errors import AUTH_REQUIRED
from app.core.request_id import get_request_id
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
from app.modules.identity.security import ADMIN_PERMISSIONS
from app.modules.identity.services.common import ServiceError
from app.modules.identity.services.session_mfa import require_mfa_verified
from app.modules.settings import schemas as sch
from app.modules.settings import service
from app.modules.settings.registry import namespace_spec

router = APIRouter(tags=["settings"])
# G10：默认错误集不含 428；需要 428 的 operation 显式用 PRECONDITION_RESPONSES。
ERROR_RESPONSES = {
    **AUTH_ERROR_RESPONSES,
}
HEADER_EXTRA = {
    "parameters": [
        {
            "name": "If-Match",
            "in": "header",
            "required": True,
            "schema": {"type": "string"},
        }
    ]
}
IDEMPOTENCY_EXTRA = {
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
}


def _context(
    request: Request,
    permission: str,
    *,
    mutation: bool = False,
) -> tuple[str, str]:
    actor, session_id = _actor(request)
    tenant_id = _tenant_id(session_id)
    _require_permission(actor, permission)
    if mutation:
        check_csrf(request, session_id)
        if permission in ADMIN_PERMISSIONS:
            require_mfa_verified(tenant_id, session_id)
    member = actor.get("member")
    if not isinstance(member, dict) or not isinstance(member.get("id"), str):
        raise ServiceError(AUTH_REQUIRED, "会话缺少成员身份", status_code=401)
    return tenant_id, member["id"]


def _etag(version: int) -> str:
    return f'"{version}"'


@router.get(
    "/settings/{namespace}",
    response_model=SingleEnvelope[sch.SettingNamespaceView],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_settings(namespace: str, request: Request, response: Response):
    tenant_id, _ = _context(request, namespace_spec(namespace).read_permission)
    data = service.get_namespace(tenant_id, namespace)
    response.headers["ETag"] = _etag(data["version"])
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.put(
    "/settings/{namespace}/{key}",
    status_code=201,
    response_model=SingleEnvelope[sch.SettingCandidateView],
    responses=cast(
        dict[int | str, dict[str, Any]],
        {
            200: {"model": SingleEnvelope[sch.SettingCandidateView]},
            **PRECONDITION_RESPONSES,
        },
    ),
    dependencies=[Depends(M_SESSION)],
    openapi_extra={
        "parameters": HEADER_EXTRA["parameters"] + IDEMPOTENCY_EXTRA["parameters"]
    },
)
def create_setting_candidate(
    namespace: str,
    key: str,
    body: sch.SettingValueRequest,
    request: Request,
    response: Response,
):
    spec = namespace_spec(namespace)
    tenant_id, member_id = _context(
        request,
        spec.write_permission,
        mutation=True,
    )
    data, created = service.create_candidate(
        tenant_id,
        member_id,
        namespace,
        key,
        body.value,
        expected_version=_if_match_version(request),
        idempotency_key=_require_idempotency_key(request),
    )
    response.status_code = 201 if created else 200
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.get(
    "/settings/{namespace}/revisions",
    response_model=ListEnvelope[sch.SettingRevisionSummaryView],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def list_setting_revisions(
    namespace: str,
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    tenant_id, _ = _context(request, namespace_spec(namespace).read_permission)
    rows, next_cursor = service.list_revisions(
        tenant_id,
        namespace,
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.get(
    "/settings/{namespace}/revisions/{candidate_version}",
    response_model=SingleEnvelope[sch.SettingRevisionView],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_setting_revision(
    namespace: str,
    candidate_version: int,
    request: Request,
):
    tenant_id, _ = _context(request, namespace_spec(namespace).read_permission)
    return SingleEnvelope(
        data=service.get_revision(tenant_id, namespace, candidate_version),
        trace_id=get_request_id(),
    )


@router.post(
    "/settings/{namespace}/validate",
    status_code=202,
    response_model=SingleEnvelope[JobView],
    responses=cast(
        dict[int | str, dict[str, Any]],
        {202: {"model": SingleEnvelope[JobView]}, **ERROR_RESPONSES},
    ),
    dependencies=[Depends(M_SESSION)],
    openapi_extra=IDEMPOTENCY_EXTRA,
)
def validate_setting_candidate(
    namespace: str,
    body: sch.SettingValidateRequest,
    request: Request,
):
    spec = namespace_spec(namespace)
    tenant_id, member_id = _context(
        request,
        spec.write_permission,
        mutation=True,
    )
    idempotency_key = _require_idempotency_key(request)
    data = service.validate_candidate(
        tenant_id,
        member_id,
        namespace,
        body.candidate_version,
        idempotency_key=idempotency_key,
    )
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.post(
    "/settings/{namespace}/activate",
    response_model=SingleEnvelope[sch.SettingNamespaceView],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    dependencies=[Depends(M_SESSION)],
    openapi_extra=HEADER_EXTRA,
)
def activate_setting_candidate(
    namespace: str,
    body: sch.SettingActivateRequest,
    request: Request,
    response: Response,
):
    spec = namespace_spec(namespace)
    tenant_id, member_id = _context(
        request,
        spec.write_permission,
        mutation=True,
    )
    data = service.activate_candidate(
        tenant_id,
        member_id,
        namespace,
        body.candidate_version,
        expected_version=_if_match_version(request),
    )
    response.headers["ETag"] = _etag(data["version"])
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.post(
    "/settings/branding/defaults",
    status_code=201,
    response_model=SingleEnvelope[sch.SettingCandidateView],
    responses=cast(
        dict[int | str, dict[str, Any]],
        {
            200: {"model": SingleEnvelope[sch.SettingCandidateView]},
            **PRECONDITION_RESPONSES,
        },
    ),
    dependencies=[Depends(M_SESSION)],
    openapi_extra={
        "parameters": HEADER_EXTRA["parameters"] + IDEMPOTENCY_EXTRA["parameters"]
    },
)
def restore_branding_defaults(request: Request, response: Response):
    tenant_id, member_id = _context(
        request,
        "settings.write",
        mutation=True,
    )
    data, created = service.restore_defaults(
        tenant_id,
        member_id,
        expected_version=_if_match_version(request),
        idempotency_key=_require_idempotency_key(request),
    )
    response.status_code = 201 if created else 200
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.post(
    "/settings/{namespace}/rollback",
    status_code=201,
    response_model=SingleEnvelope[sch.SettingCandidateView],
    responses=cast(
        dict[int | str, dict[str, Any]],
        {
            200: {"model": SingleEnvelope[sch.SettingCandidateView]},
            **PRECONDITION_RESPONSES,
        },
    ),
    dependencies=[Depends(M_SESSION)],
    openapi_extra={
        "parameters": HEADER_EXTRA["parameters"] + IDEMPOTENCY_EXTRA["parameters"]
    },
)
def rollback_setting_revision(
    namespace: str,
    body: sch.SettingRollbackRequest,
    request: Request,
    response: Response,
):
    spec = namespace_spec(namespace)
    tenant_id, member_id = _context(
        request,
        spec.write_permission,
        mutation=True,
    )
    data, created = service.rollback_candidate(
        tenant_id,
        member_id,
        namespace,
        body.target_version,
        expected_version=_if_match_version(request),
        idempotency_key=_require_idempotency_key(request),
    )
    response.status_code = 201 if created else 200
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())
