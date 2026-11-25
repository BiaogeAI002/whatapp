"""API05 M-only route skeleton.

本阶段只注册真实路径并执行 M 会话、租户和权限门。provider 会话、二维码、
webhook Inbox 和生命周期业务尚未实现，因此通过门后统一返回 501，禁止返回
伪造成功。
"""

from typing import Annotated, Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from app.contracts.schemas import ErrorBody, ListEnvelope, PageMeta, SingleEnvelope
from app.core.request_id import get_request_id
from app.integrations.providers.registry import build_provider_adapter
from app.modules.connections import schemas as sch
from app.modules.connections import service
from app.modules.developer.auth import ReaderActor, resolve_connection_reader
from app.modules.identity.api import (
    AUTH_ERROR_RESPONSES,
    M_SESSION,
    _actor,
    _if_match_version,
    _require_permission,
    _tenant_id,
    check_csrf,
)
from app.modules.identity.schemas import JobView
from app.modules.identity.services.common import ServiceError

router = APIRouter(tags=["connections"])
ERROR_RESPONSES = {
    **AUTH_ERROR_RESPONSES,
}


def _guard(
    request: Request, permission: str, *, mutation: bool = False
) -> tuple[dict[str, object], str]:
    actor, session_id = _actor(request)
    _require_permission(actor, permission)
    if mutation:
        check_csrf(request, session_id)
    return actor, session_id


def _initiator_id(actor: dict[str, object]) -> str:
    member = actor.get("member")
    if not isinstance(member, dict):
        raise ServiceError("AUTH_REQUIRED", "会话缺少成员身份", status_code=401)
    member_id = member.get("id")
    if not isinstance(member_id, str) or not member_id:
        raise ServiceError("AUTH_REQUIRED", "会话缺少成员身份", status_code=401)
    return member_id


@router.get(
    "/provider-configs",
    response_model=ListEnvelope[sch.ProviderConfigView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_provider_configs(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    _, session_id = _guard(request, "connections.read")
    rows, next_cursor = service.list_provider_configs(
        _tenant_id(session_id),
        limit=limit,
        cursor=cursor,
        settings=request.app.state.settings,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.post(
    "/provider-configs",
    status_code=201,
    response_model=SingleEnvelope[sch.ProviderConfigView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def create_provider_config(body: sch.CreateProviderConfigRequest, request: Request):
    _, session_id = _guard(request, "connections.create", mutation=True)
    row = service.create_provider_config(
        _tenant_id(session_id),
        name=body.name,
        provider=body.provider,
        settings=request.app.state.settings,
    )
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.delete(
    "/provider-configs/{id}",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def delete_provider_config(id: UUID, request: Request):
    _, session_id = _guard(request, "connections.update", mutation=True)
    service.delete_provider_config(_tenant_id(session_id), str(id))
    return Response(status_code=204)


@router.get(
    "/connections",
    response_model=ListEnvelope[sch.ConnectionView],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_connections(
    request: Request,
    actor: Annotated[ReaderActor, Depends(resolve_connection_reader)],
    q: str | None = Query(default=None, max_length=100),
    status: Annotated[sch.ConnectionStatus | None, Query()] = None,
    organization_id: Annotated[UUID | None, Query()] = None,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    del request
    rows, next_cursor = service.list_connections(
        actor.tenant_id,
        q=q,
        status=str(status) if status is not None else None,
        organization_id=str(organization_id) if organization_id else None,
        allowed_connection_ids=actor.resource_connection_ids,
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.post(
    "/connections",
    status_code=201,
    response_model=SingleEnvelope[sch.ConnectionView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def create_connection(body: sch.CreateConnectionRequest, request: Request):
    _, session_id = _guard(request, "connections.create", mutation=True)
    row = service.create_connection(
        _tenant_id(session_id),
        name=body.name,
        provider_config_id=str(body.provider_config_id),
    )
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.get(
    "/connections/{id}",
    response_model=SingleEnvelope[sch.ConnectionView],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_connection(
    id: UUID,
    request: Request,
    actor: Annotated[ReaderActor, Depends(resolve_connection_reader)],
):
    del request
    row = service.get_connection(
        actor.tenant_id,
        str(id),
        allowed_connection_ids=actor.resource_connection_ids,
    )
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.patch(
    "/connections/{id}",
    response_model=SingleEnvelope[sch.ConnectionView],
    dependencies=[Depends(M_SESSION)],
    responses={
        **cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
        428: {"model": ErrorBody},
    },
    openapi_extra={
        "parameters": [
            {
                "name": "If-Match",
                "in": "header",
                "required": True,
                "description": "Current Connection version as \"<version>\"",
                "schema": {"type": "string"},
            }
        ]
    },
)
def patch_connection(
    id: UUID, body: sch.PatchConnectionRequest, request: Request
):
    _, session_id = _guard(request, "connections.update", mutation=True)
    version = _if_match_version(request)
    row = service.update_connection(
        _tenant_id(session_id),
        str(id),
        expected_version=version,
        changes=body.model_dump(exclude_unset=True),
    )
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/connections/{id}/onboarding",
    status_code=201,
    response_model=SingleEnvelope[sch.OnboardingIntentView],
    dependencies=[Depends(M_SESSION)],
    responses={
        **cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
        200: {"model": SingleEnvelope[sch.OnboardingIntentView]},
    },
)
def start_onboarding(id: UUID, request: Request, response: Response):
    actor, session_id = _guard(request, "connections.create", mutation=True)
    member = actor.get("member")
    initiator_id = (
        str(cast(dict[str, Any], member).get("id"))
        if isinstance(member, dict)
        else ""
    )
    if not initiator_id:
        raise ServiceError("AUTH_REQUIRED", "会话缺少成员身份", status_code=401)
    factory = getattr(
        request.app.state, "provider_adapter_factory", build_provider_adapter
    )
    adapter = factory(request.app.state.settings)
    try:
        row, created = service.start_onboarding(
            _tenant_id(session_id),
            str(id),
            settings=request.app.state.settings,
            adapter=adapter,
            initiator_id=initiator_id,
        )
    finally:
        close = getattr(adapter, "close", None)
        if close is not None:
            close()
    response.status_code = 201 if created else 200
    response.headers["Cache-Control"] = "no-store"
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/connections/{id}/assignments",
    status_code=201,
    response_model=SingleEnvelope[sch.ConnectionAssignmentView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def assign_connection(
    id: UUID, body: sch.CreateConnectionAssignmentRequest, request: Request
):
    _, session_id = _guard(request, "connections.update", mutation=True)
    row = service.assign_connection(
        _tenant_id(session_id),
        str(id),
        organization_id=str(body.organization_id),
        actions=body.actions,
    )
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/connections/{id}/check",
    status_code=202,
    response_model=SingleEnvelope[JobView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def check_connection(id: UUID, request: Request):
    actor, session_id = _guard(request, "connections.update", mutation=True)
    row = service.check_connection(
        _tenant_id(session_id), str(id), initiator_id=_initiator_id(actor)
    )
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/connections/{id}/revoke",
    status_code=202,
    response_model=SingleEnvelope[JobView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def revoke_connection(id: UUID, request: Request):
    actor, session_id = _guard(request, "connections.revoke", mutation=True)
    row = service.revoke_connection(
        _tenant_id(session_id), str(id), initiator_id=_initiator_id(actor)
    )
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.post(
    "/connections/{id}/archive",
    response_model=SingleEnvelope[sch.ConnectionView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def archive_connection(id: UUID, request: Request):
    _, session_id = _guard(request, "connections.revoke", mutation=True)
    row = service.archive_connection(_tenant_id(session_id), str(id))
    return SingleEnvelope(data=row, trace_id=get_request_id())


@router.get(
    "/connections/{id}/capabilities",
    response_model=SingleEnvelope[sch.ConnectionCapabilities],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_connection_capabilities(id: UUID, request: Request):
    _, session_id = _guard(request, "connections.read")
    data = service.get_connection_capabilities(_tenant_id(session_id), str(id))
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.get(
    "/connections/{id}/events",
    response_model=ListEnvelope[sch.ConnectionEventView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_connection_events(
    id: UUID,
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    _, session_id = _guard(request, "connections.read")
    rows, next_cursor = service.list_connection_events(
        _tenant_id(session_id),
        str(id),
        limit=limit,
        cursor=cursor,
    )
    return ListEnvelope(
        data=rows,
        page=PageMeta(limit=limit, next_cursor=next_cursor),
        trace_id=get_request_id(),
    )


@router.post(
    "/webhooks/provider/{connection_id}",
    response_model=SingleEnvelope[sch.WebhookAck],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def provider_webhook(
    connection_id: UUID,
    payload: dict[str, Any],
    request: Request,
    webhook_token: str = Header(alias="X-WA-Webhook-Token"),
):
    del webhook_token
    factory = getattr(
        request.app.state, "provider_adapter_factory", build_provider_adapter
    )
    adapter = factory(request.app.state.settings)
    try:
        service.ingest_webhook(
            str(connection_id),
            headers=dict(request.headers),
            payload=payload,
            settings=request.app.state.settings,
            adapter=adapter,
        )
    finally:
        close = getattr(adapter, "close", None)
        if close is not None:
            close()
    return SingleEnvelope(data={"ok": True}, trace_id=get_request_id())
