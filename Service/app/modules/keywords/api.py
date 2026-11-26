"""F09 keyword M-only API."""

from datetime import datetime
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
from app.modules.keywords import schemas as sch
from app.modules.keywords import service

router = APIRouter(tags=["keywords"])
# G10：默认错误集不含 428；需要 428 的 operation 显式用 PRECONDITION_RESPONSES。
ERROR_RESPONSES = {
    **AUTH_ERROR_RESPONSES,
}


def _member_context(
    request: Request,
    permission: str,
    *,
    mutation: bool = False,
) -> tuple[str, str, dict[str, object]]:
    actor, session_id = _actor(request)
    _require_permission(actor, permission)
    if mutation:
        check_csrf(request, session_id)
    member = actor.get("member")
    if not isinstance(member, dict) or not isinstance(member.get("id"), str):
        raise ServiceError(AUTH_REQUIRED, "会话缺少成员身份", status_code=401)
    return _tenant_id(session_id), member["id"], actor


def _etag(version: int) -> str:
    return f'"{version}"'


@router.get(
    "/keyword-rules",
    response_model=ListEnvelope[sch.KeywordRuleView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_keyword_rules(
    request: Request,
    q: str | None = Query(default=None, max_length=200),
    enabled: bool | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
):
    tenant_id, _, _ = _member_context(request, "keyword_rules.read")
    rows, next_cursor = service.list_keyword_rules(
        tenant_id,
        q=q,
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
    "/keyword-rules/{id}",
    response_model=SingleEnvelope[sch.KeywordRuleView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_keyword_rule(id: UUID, request: Request, response: Response):
    tenant_id, _, _ = _member_context(request, "keyword_rules.read")
    row = service.get_keyword_rule(tenant_id, str(id))
    response.headers["ETag"] = _etag(row["version"])
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/keyword-rules",
    status_code=201,
    response_model=SingleEnvelope[sch.KeywordRuleView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(
        dict[int | str, dict[str, Any]],
        {
            200: {"model": SingleEnvelope[sch.KeywordRuleView]},
            **ERROR_RESPONSES,
        },
    ),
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
def create_keyword_rule(
    body: sch.CreateKeywordRuleRequest,
    request: Request,
    response: Response,
):
    tenant_id, member_id, _ = _member_context(
        request,
        "keyword_rules.write",
        mutation=True,
    )
    row, created = service.create_keyword_rule(
        tenant_id,
        member_id,
        phrase=body.phrase,
        mode=body.mode,
        enabled=body.enabled,
        idempotency_key=_require_idempotency_key(request),
    )
    response.status_code = 201 if created else 200
    response.headers["ETag"] = _etag(row["version"])
    response.headers["Location"] = f"/api/v1/keyword-rules/{row['id']}"
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.patch(
    "/keyword-rules/{id}",
    response_model=SingleEnvelope[sch.KeywordRuleView],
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
def patch_keyword_rule(
    id: UUID,
    body: sch.PatchKeywordRuleRequest,
    request: Request,
    response: Response,
):
    tenant_id, member_id, _ = _member_context(
        request,
        "keyword_rules.write",
        mutation=True,
    )
    row = service.patch_keyword_rule(
        tenant_id,
        member_id,
        str(id),
        expected_version=_if_match_version(request),
        changes=body.model_dump(exclude_unset=True),
    )
    response.headers["ETag"] = _etag(row["version"])
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.delete(
    "/keyword-rules/{id}",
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
                "schema": {"type": "string"},
            }
        ]
    },
)
def disable_keyword_rule(id: UUID, request: Request):
    tenant_id, _, _ = _member_context(
        request,
        "keyword_rules.write",
        mutation=True,
    )
    service.disable_keyword_rule(
        tenant_id,
        str(id),
        expected_version=_if_match_version(request),
    )
    return Response(status_code=204)


@router.get(
    "/keyword-monitor/summary",
    response_model=SingleEnvelope[sch.KeywordMonitorSummary],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_keyword_monitor_summary(request: Request):
    tenant_id, member_id, _ = _member_context(request, "keyword_hits.read")
    return SingleEnvelope(
        data=service.keyword_summary(tenant_id, member_id),
        trace_id=get_request_id(),
    )


@router.get(
    "/keyword-hits",
    response_model=ListEnvelope[sch.KeywordHitView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_keyword_hits(
    request: Request,
    rule_id: Annotated[UUID | None, Query()] = None,
    conversation_id: Annotated[UUID | None, Query()] = None,
    only_new: bool = Query(default=False),
    chat_id_query: str | None = Query(default=None, max_length=120),
    content_query: str | None = Query(default=None, max_length=120),
    from_at: Annotated[datetime | None, Query()] = None,
    to_at: Annotated[datetime | None, Query()] = None,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    tenant_id, member_id, actor = _member_context(request, "keyword_hits.read")
    include_body = "messages.read" in set(
        cast(list[str] | tuple[str, ...], actor.get("permissions", []))
    )
    if content_query and not include_body:
        raise ServiceError("FORBIDDEN", "缺少消息读取权限", status_code=403)
    rows, next_cursor = service.list_keyword_hits(
        tenant_id,
        member_id,
        rule_id=str(rule_id) if rule_id else None,
        conversation_id=str(conversation_id) if conversation_id else None,
        only_new=only_new,
        chat_id_query=chat_id_query,
        content_query=content_query,
        from_at=from_at,
        to_at=to_at,
        include_body=include_body,
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.post(
    "/keyword-view-baselines",
    response_model=SingleEnvelope[sch.KeywordBaselineView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def capture_keyword_baseline(request: Request):
    tenant_id, member_id, _ = _member_context(
        request,
        "keyword_hits.read",
        mutation=True,
    )
    return SingleEnvelope(
        data=service.capture_keyword_baseline(tenant_id, member_id),
        trace_id=get_request_id(),
    )


@router.post(
    "/keyword-scans",
    status_code=202,
    response_model=SingleEnvelope[sch.KeywordScanView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def create_keyword_scan(
    body: sch.KeywordScanRequest,
    request: Request,
    response: Response,
):
    tenant_id, member_id, _ = _member_context(
        request,
        "keyword_scan.run",
        mutation=True,
    )
    row = service.create_keyword_scan(
        tenant_id,
        member_id,
        mode=body.mode,
        from_at=body.from_at,
        to_at=body.to_at,
    )
    response.headers["Location"] = f"/api/v1/keyword-scans/{row['id']}"
    response.headers["Cache-Control"] = "no-store"
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.get(
    "/keyword-scans/{id}",
    response_model=SingleEnvelope[sch.KeywordScanView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_keyword_scan(id: UUID, request: Request):
    tenant_id, _, _ = _member_context(request, "keyword_scan.run")
    return SingleEnvelope(
        data=service.get_keyword_scan(tenant_id, str(id)),
        trace_id=get_request_id(),
    )
