"""F11.01-A campaign M-only API."""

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
from app.modules.campaigns import schemas as sch
from app.modules.campaigns import service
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

router = APIRouter(tags=["campaigns"])
# G10：默认错误集不含 428；需要 428 的 operation 显式用 PRECONDITION_RESPONSES。
ERROR_RESPONSES = {**AUTH_ERROR_RESPONSES}


def _member_context(
    request: Request,
    permission: str,
    *,
    mutation: bool = False,
    extra_permission: str | None = None,
) -> tuple[str, str]:
    actor, session_id = _actor(request)
    _require_permission(actor, permission)
    if extra_permission is not None:
        _require_permission(actor, extra_permission)
    if mutation:
        check_csrf(request, session_id)
    member = actor.get("member")
    if not isinstance(member, dict) or not isinstance(member.get("id"), str):
        raise ServiceError(AUTH_REQUIRED, "会话缺少成员身份", status_code=401)
    return _tenant_id(session_id), member["id"]


@router.get(
    "/campaigns",
    response_model=ListEnvelope[sch.CampaignView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_campaigns(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    tenant_id, _ = _member_context(request, "campaigns.read")
    rows, next_cursor = service.list_campaigns(
        tenant_id,
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.get(
    "/campaigns/{id}",
    response_model=SingleEnvelope[sch.CampaignView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_campaign(id: UUID, request: Request, response: Response):
    tenant_id, _ = _member_context(request, "campaigns.read")
    row = service.get_campaign(tenant_id, str(id))
    response.headers["ETag"] = f'"{row["version"]}"'
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/campaigns",
    status_code=201,
    response_model=SingleEnvelope[sch.CampaignView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(
        dict[int | str, dict[str, Any]],
        {200: {"model": SingleEnvelope[sch.CampaignView]}, **ERROR_RESPONSES},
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
def create_campaign(
    body: sch.CampaignWriteRequest,
    request: Request,
    response: Response,
):
    tenant_id, member_id = _member_context(
        request,
        "campaigns.edit",
        mutation=True,
    )
    row, created = service.create_campaign(
        tenant_id,
        member_id,
        name=body.name,
        connection_id=str(body.connection_id),
        template_id=str(body.message_template_id),
        locale=body.locale,
        bindings={
            key: binding.model_dump(mode="json")
            for key, binding in body.variable_bindings.items()
        },
        recipient_filter=body.recipient_filter.model_dump(mode="json"),
        content_preset_id=(
            str(body.content_preset_id) if body.content_preset_id is not None else None
        ),
        content_preset_version=body.content_preset_version,
        idempotency_key=_require_idempotency_key(request),
    )
    response.status_code = 201 if created else 200
    response.headers["ETag"] = f'"{row["version"]}"'
    response.headers["Location"] = f"/api/v1/campaigns/{row['id']}"
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.patch(
    "/campaigns/{id}",
    response_model=SingleEnvelope[sch.CampaignView],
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
def patch_campaign(
    id: UUID,
    body: sch.CampaignPatchRequest,
    request: Request,
    response: Response,
):
    tenant_id, _ = _member_context(
        request,
        "campaigns.edit",
        mutation=True,
    )
    row = service.patch_campaign(
        tenant_id,
        str(id),
        expected_version=_if_match_version(request),
        changes=body.model_dump(exclude_unset=True, mode="json"),
    )
    response.headers["ETag"] = f'"{row["version"]}"'
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/campaigns/{id}/validate",
    response_model=SingleEnvelope[JobView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(
        dict[int | str, dict[str, Any]],
        {
            200: {"model": SingleEnvelope[JobView]},
            202: {"model": SingleEnvelope[JobView]},
            **PRECONDITION_RESPONSES,
        },
    ),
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
def validate_campaign(id: UUID, request: Request, response: Response):
    tenant_id, member_id = _member_context(
        request,
        "campaigns.edit",
        mutation=True,
    )
    row, created = service.validate_campaign(
        tenant_id,
        member_id,
        str(id),
        expected_version=_if_match_version(request),
        idempotency_key=_require_idempotency_key(request),
    )
    response.status_code = 202 if created else 200
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.get(
    "/campaigns/{campaign_id}/validations/{validation_id}",
    response_model=SingleEnvelope[sch.CampaignValidationView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_validation(
    campaign_id: UUID,
    validation_id: UUID,
    request: Request,
    response: Response,
):
    tenant_id, _ = _member_context(request, "campaigns.read")
    row = service.get_validation(
        tenant_id,
        str(campaign_id),
        str(validation_id),
    )
    # validation token 是短期业务凭据，禁止浏览器或共享代理缓存结果。
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.get(
    "/campaigns/{campaign_id}/recipient-previews",
    response_model=ListEnvelope[sch.CampaignRecipientPreviewView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_recipient_previews(
    campaign_id: UUID,
    request: Request,
    response: Response,
    contact_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
):
    actor, session_id = _actor(request)
    for permission in ("campaigns.read", "contacts.read", "messages.read"):
        _require_permission(actor, permission)
    tenant_id = _tenant_id(session_id)
    rows, next_cursor = service.list_recipient_previews(
        tenant_id,
        str(campaign_id),
        contact_id=str(contact_id) if contact_id else None,
        limit=limit,
        cursor=cursor,
    )
    response.headers["Cache-Control"] = "private, no-store"
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.post(
    "/campaigns/{id}/pause",
    response_model=SingleEnvelope[sch.CampaignView],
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
def pause_campaign(id: UUID, request: Request, response: Response):
    """F11.02 pause：scheduled/running → paused；版本不符或状态不允许均为 409。"""

    tenant_id, _ = _member_context(request, "campaigns.edit", mutation=True)
    row = service.pause_campaign(
        tenant_id,
        str(id),
        expected_version=_if_match_version(request),
    )
    response.headers["ETag"] = f'"{row["version"]}"'
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/campaigns/{id}/resume",
    response_model=SingleEnvelope[sch.CampaignView],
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
def resume_campaign(
    body: sch.CampaignResumeRequest,
    id: UUID,
    request: Request,
    response: Response,
):
    """F11.02 resume：paused → scheduled（未来时间）或 running（立即）；版本不符 409。"""

    tenant_id, member_id = _member_context(
        request,
        "campaigns.edit",
        mutation=True,
        extra_permission="messages.send",
    )
    row = service.resume_campaign(
        tenant_id,
        str(id),
        expected_version=_if_match_version(request),
        scheduled_at=body.scheduled_at,
        authorized_by=member_id,
    )
    response.headers["ETag"] = f'"{row["version"]}"'
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/campaigns/{id}/cancel",
    response_model=SingleEnvelope[sch.CampaignView],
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
def cancel_campaign(id: UUID, request: Request, response: Response):
    """F11.02 cancel：非终态 → cancelled，已接受的收件人结果保留。"""

    tenant_id, member_id = _member_context(request, "campaigns.edit", mutation=True)
    row = service.cancel_campaign(
        tenant_id,
        str(id),
        expected_version=_if_match_version(request),
        authorized_by=member_id,
    )
    response.headers["ETag"] = f'"{row["version"]}"'
    return SingleEnvelope(data=row, trace_id=get_request_id())

@router.post(
    "/campaigns/{id}/schedule",
    response_model=SingleEnvelope[sch.CampaignView],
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
def schedule_campaign(
    id: UUID,
    body: sch.CampaignScheduleRequest,
    request: Request,
    response: Response,
):
    """F11.01-B：draft → scheduled，锁内创建/复用唯一 campaign_dispatch Job。"""

    tenant_id, member_id = _member_context(
        request,
        "campaigns.edit",
        mutation=True,
        extra_permission="messages.send",
    )
    row = service.schedule_campaign(
        tenant_id,
        member_id,
        str(id),
        expected_version=_if_match_version(request),
        validation_token=body.validation_token,
        scheduled_at=body.scheduled_at,
    )
    response.headers["ETag"] = f'"{row["version"]}"'
    return SingleEnvelope(data=row, trace_id=get_request_id())


# --- F11.03 活动报告：只读派生端点（M-only，campaigns.read，无 ETag/If-Match） ---


@router.get(
    "/campaigns/{id}/report",
    response_model=SingleEnvelope[sch.CampaignReportView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_campaign_report(id: UUID, request: Request, response: Response):
    tenant_id, _ = _member_context(request, "campaigns.read")
    data = service.campaign_report(tenant_id, str(id))
    response.headers["Cache-Control"] = "private, no-store"
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.get(
    "/campaigns/{id}/recipients",
    response_model=ListEnvelope[sch.CampaignRecipientReportView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_campaign_recipients(
    id: UUID,
    request: Request,
    response: Response,
    status: Annotated[sch.CampaignRecipientReportStatus | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
):
    tenant_id, _ = _member_context(request, "campaigns.read")
    rows, next_cursor = service.list_recipient_report(
        tenant_id,
        str(id),
        status=status,
        limit=limit,
        cursor=cursor,
    )
    response.headers["Cache-Control"] = "private, no-store"
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )
