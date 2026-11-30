"""F07.03 M-only translation API（DEC07 mock-only slice）。"""

from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.contracts.schemas import SingleEnvelope
from app.core.errors import AUTH_REQUIRED
from app.core.request_id import get_request_id
from app.modules.identity.api import (
    AUTH_ERROR_RESPONSES,
    M_SESSION,
    _actor,
    _require_permission,
    _tenant_id,
    check_csrf,
)
from app.modules.identity.services.common import ServiceError
from app.modules.translations import schemas as sch
from app.modules.translations import service

router = APIRouter(tags=["translations"])
ERROR_RESPONSES = {**AUTH_ERROR_RESPONSES, 404: {}, 409: {}}


def _guard(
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


@router.post(
    "/messages/{message_id}/translations",
    status_code=202,
    response_model=SingleEnvelope[sch.TranslationView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def create_translation(
    message_id: UUID,
    body: sch.CreateTranslationRequest,
    request: Request,
) -> SingleEnvelope[sch.TranslationView]:
    tenant_id, member_id = _guard(request, "translations.write", mutation=True)
    data = service.create_translation(
        tenant_id,
        member_id,
        str(message_id),
        body.target_locale,
        source_channel=body.source_channel,
    )
    return SingleEnvelope(data=sch.TranslationView(**data), trace_id=get_request_id())


@router.get(
    "/translations/{job_id}",
    response_model=SingleEnvelope[sch.TranslationView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def get_translation(
    job_id: UUID,
    request: Request,
    response: Response,
) -> SingleEnvelope[sch.TranslationView]:
    tenant_id, _ = _guard(request, "translations.read")
    response.headers["Cache-Control"] = "private, no-store"
    data = service.get_translation(tenant_id, str(job_id))
    return SingleEnvelope(data=sch.TranslationView(**data), trace_id=get_request_id())


@router.post(
    "/translations/{job_id}/confirm",
    response_model=SingleEnvelope[sch.TranslationView],
    dependencies=[Depends(M_SESSION)],
    responses=cast(dict[int | str, dict[str, Any]], ERROR_RESPONSES),
)
def confirm_translation(
    job_id: UUID,
    request: Request,
) -> SingleEnvelope[sch.TranslationView]:
    tenant_id, member_id = _guard(request, "translations.write", mutation=True)
    data = service.confirm_translation(tenant_id, member_id, str(job_id))
    return SingleEnvelope(data=sch.TranslationView(**data), trace_id=get_request_id())
