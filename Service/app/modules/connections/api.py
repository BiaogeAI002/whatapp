"""API05 M-only route skeleton.

本阶段只注册真实路径并执行 M 会话、租户和权限门。provider 会话、二维码、
webhook Inbox 和生命周期业务尚未实现，因此通过门后统一返回 501，禁止返回
伪造成功。
"""

from typing import Annotated, Any, NoReturn, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from app.contracts.schemas import ErrorBody, ListEnvelope, SingleEnvelope
from app.modules.connections import schemas as sch
from app.modules.identity.api import (
    AUTH_ERROR_RESPONSES,
    M_SESSION,
    _actor,
    _if_match_version,
    _require_permission,
    check_csrf,
)
from app.modules.identity.schemas import JobView
from app.modules.identity.services.common import ServiceError

router = APIRouter(tags=["connections"])
FEATURE_NOT_READY = "FEATURE_NOT_READY"
ERROR_RESPONSES = {
    **AUTH_ERROR_RESPONSES,
    501: {"model": ErrorBody},
}


def _guard(request: Request, permission: str, *, mutation: bool = False) -> None:
    actor, session_id = _actor(request)
    _require_permission(actor, permission)
    if mutation:
        check_csrf(request, session_id)


def _not_ready() -> NoReturn:
    raise ServiceError(
        FEATURE_NOT_READY,
        "接口已注册，业务能力尚未实现",
        status_code=501,
    )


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
    del limit, cursor
    _guard(request, "connections.read")
    _not_ready()


@router.post(
    "/provider-configs",
    status_code=201,
    response_model=SingleEnvelope[sch.ProviderConfigView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def create_provider_config(body: sch.CreateProviderConfigRequest, request: Request):
    del body
    _guard(request, "connections.create", mutation=True)
    _not_ready()


@router.delete(
    "/provider-configs/{id}",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def delete_provider_config(id: UUID, request: Request):
    del id
    _guard(request, "connections.update", mutation=True)
    _not_ready()


@router.get(
    "/connections",
    response_model=ListEnvelope[sch.ConnectionView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def list_connections(
    request: Request,
    q: str | None = Query(default=None, max_length=100),
    status: Annotated[sch.ConnectionStatus | None, Query()] = None,
    organization_id: Annotated[UUID | None, Query()] = None,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=1024),
):
    del q, status, organization_id, limit, cursor
    _guard(request, "connections.read")
    _not_ready()


@router.post(
    "/connections",
    status_code=201,
    response_model=SingleEnvelope[sch.ConnectionView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def create_connection(body: sch.CreateConnectionRequest, request: Request):
    del body
    _guard(request, "connections.create", mutation=True)
    _not_ready()


@router.get(
    "/connections/{id}",
    response_model=SingleEnvelope[sch.ConnectionView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_connection(id: UUID, request: Request):
    del id
    _guard(request, "connections.read")
    _not_ready()


@router.patch(
    "/connections/{id}",
    response_model=SingleEnvelope[sch.ConnectionView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def patch_connection(
    id: UUID, body: sch.PatchConnectionRequest, request: Request
):
    del id, body
    _guard(request, "connections.update", mutation=True)
    _if_match_version(request)
    _not_ready()


@router.post(
    "/connections/{id}/onboarding",
    status_code=201,
    response_model=SingleEnvelope[sch.OnboardingIntentView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def start_onboarding(id: UUID, request: Request, response: Response):
    del id
    _guard(request, "connections.create", mutation=True)
    response.headers["Cache-Control"] = "no-store"
    _not_ready()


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
    del id, body
    _guard(request, "connections.update", mutation=True)
    _not_ready()


@router.post(
    "/connections/{id}/check",
    status_code=202,
    response_model=SingleEnvelope[JobView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def check_connection(id: UUID, request: Request):
    del id
    _guard(request, "connections.update", mutation=True)
    _not_ready()


@router.post(
    "/connections/{id}/revoke",
    status_code=202,
    response_model=SingleEnvelope[JobView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def revoke_connection(id: UUID, request: Request):
    del id
    _guard(request, "connections.revoke", mutation=True)
    _not_ready()


@router.post(
    "/connections/{id}/archive",
    response_model=SingleEnvelope[sch.ConnectionView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def archive_connection(id: UUID, request: Request):
    del id
    _guard(request, "connections.revoke", mutation=True)
    _not_ready()


@router.get(
    "/connections/{id}/capabilities",
    response_model=SingleEnvelope[sch.ConnectionCapabilities],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_connection_capabilities(id: UUID, request: Request):
    del id
    _guard(request, "connections.read")
    _not_ready()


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
    del id, limit, cursor
    _guard(request, "connections.read")
    _not_ready()


@router.post(
    "/webhooks/provider/{connection_id}",
    response_model=SingleEnvelope[sch.WebhookAck],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def provider_webhook(
    connection_id: UUID,
    payload: dict[str, Any],
    webhook_token: str = Header(alias="X-WA-Webhook-Token"),
):
    del connection_id, payload, webhook_token
    _not_ready()
