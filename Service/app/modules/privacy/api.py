"""M-only privacy request review and approval API."""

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
from app.modules.exports.schemas import DownloadTicketView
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
from app.modules.privacy import schemas as sch
from app.modules.privacy import service

router = APIRouter(tags=["privacy"])
# G10：默认错误集不含 428；需要 428 的 operation 显式用 PRECONDITION_RESPONSES。
ERROR_RESPONSES = {
    **AUTH_ERROR_RESPONSES,
}
CREATE_RESPONSES = {
    200: {"model": SingleEnvelope[sch.PrivacyRequestView]},
    **ERROR_RESPONSES,
}


def _member(actor_view: dict[str, object]) -> dict[str, Any]:
    return cast(dict[str, Any], actor_view["member"])


@router.post(
    "/privacy-requests",
    status_code=201,
    response_model=SingleEnvelope[sch.PrivacyRequestView],
    responses=cast(dict[int | str, dict[str, Any]], CREATE_RESPONSES),
    dependencies=[Depends(M_SESSION)],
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
def create_privacy_request(
    body: sch.CreatePrivacyRequest,
    request: Request,
    response: Response,
):
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "privacy.review")
    check_csrf(request, session_id)
    data, created = service.create_request(
        _tenant_id(session_id),
        str(_member(actor_view)["id"]),
        body,
        idempotency_key=_require_idempotency_key(request),
    )
    if not created:
        response.status_code = 200
    response.headers["ETag"] = f'"{data["version"]}"'
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(
        data=data,
        trace_id=get_request_id(),
    )


@router.get(
    "/privacy-requests",
    response_model=ListEnvelope[sch.PrivacyRequestView],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def list_privacy_requests(
    request: Request,
    response: Response,
    decision: Annotated[
        Literal["pending", "approved", "rejected"] | None,
        Query(),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
):
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "privacy.review")
    rows, next_cursor = service.list_requests(
        _tenant_id(session_id),
        decision=decision,
        limit=limit,
        cursor=cursor,
    )
    response.headers["Cache-Control"] = "private, no-store"
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.get(
    "/privacy-requests/{request_id}",
    response_model=SingleEnvelope[sch.PrivacyRequestView],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_privacy_request(
    request_id: UUID,
    request: Request,
    response: Response,
):
    actor_view, session_id = _actor(request)
    permissions = set(cast(list[str], actor_view.get("permissions", [])))
    data = service.get_request(
        _tenant_id(session_id),
        str(_member(actor_view)["id"]),
        str(request_id),
        can_review="privacy.review" in permissions,
    )
    response.headers["ETag"] = f'"{data["version"]}"'
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.post(
    "/privacy-requests/{request_id}/reject",
    response_model=SingleEnvelope[sch.PrivacyRequestView],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    dependencies=[Depends(M_SESSION)],
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Current PrivacyRequestView.version as \"<version>\"",
                "schema": {"type": "string"},
            }
        ]
    },
)
def reject_privacy_request(
    request_id: UUID,
    body: sch.RejectPrivacyRequest,
    request: Request,
    response: Response,
):
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "privacy.approve")
    check_csrf(request, session_id)
    data = service.reject_request(
        _tenant_id(session_id),
        str(_member(actor_view)["id"]),
        str(request_id),
        reason=body.reason,
        expected_version=_if_match_version(request),
    )
    response.headers["ETag"] = f'"{data["version"]}"'
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.post(
    "/privacy-requests/{request_id}/approve",
    status_code=202,
    response_model=SingleEnvelope[sch.PrivacyApprovalView],
    responses=cast(dict[int | str, dict[str, Any]], PRECONDITION_RESPONSES),
    dependencies=[Depends(M_SESSION)],
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Current PrivacyRequestView.version as \"<version>\"",
                "schema": {"type": "string"},
            }
        ]
    },
)
def approve_privacy_request(
    request_id: UUID,
    request: Request,
    response: Response,
):
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "privacy.approve")
    check_csrf(request, session_id)
    privacy_request, job = service.approve_request(
        _tenant_id(session_id),
        str(_member(actor_view)["id"]),
        str(request_id),
        expected_version=_if_match_version(request),
    )
    response.headers["ETag"] = f'"{privacy_request["version"]}"'
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(
        data={"request": privacy_request, "job": job},
        trace_id=get_request_id(),
    )


@router.get(
    "/privacy-requests/{request_id}/export",
    response_model=SingleEnvelope[sch.PrivacyExportView],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_privacy_export(
    request_id: UUID,
    request: Request,
    response: Response,
):
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "privacy.review")
    data = service.get_export_request(
        _tenant_id(session_id),
        str(request_id),
        member_id=str(_member(actor_view)["id"]),
        can_review=True,
    )
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.get(
    "/privacy-requests/{request_id}/erase",
    response_model=SingleEnvelope[sch.PrivacyEraseView],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def get_privacy_erase(
    request_id: UUID,
    request: Request,
    response: Response,
):
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "privacy.review")
    data = service.get_erase_request(
        _tenant_id(session_id),
        str(request_id),
    )
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.post(
    "/privacy-requests/{request_id}/download-tickets",
    response_model=SingleEnvelope[DownloadTicketView],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
    dependencies=[Depends(M_SESSION)],
)
def create_privacy_export_download_ticket(
    request_id: UUID,
    request: Request,
    response: Response,
):
    actor_view, session_id = _actor(request)
    _require_permission(actor_view, "privacy.review")
    check_csrf(request, session_id)
    data = service.issue_export_request_download_ticket(
        _tenant_id(session_id),
        str(request_id),
        member_id=str(_member(actor_view)["id"]),
        auth_session_id=session_id,
    )
    response.headers["Cache-Control"] = "no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())
