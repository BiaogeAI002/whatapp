"""K identity authentication for explicitly enabled read routes."""

from dataclasses import dataclass
from typing import Literal

from fastapi import Request, Security
from fastapi.security import APIKeyHeader

from app.core.errors import AUTH_REQUIRED
from app.modules.developer import service
from app.modules.identity.api import (
    M_SESSION,
    _actor,
    _require_permission,
    _tenant_id,
)
from app.modules.identity.services.common import ServiceError

K_API_KEY = APIKeyHeader(name="X-API-Key", scheme_name="K", auto_error=False)
_SESSION_COOKIES = ("wa_session", "wa_platform_session", "wa_support_session")


@dataclass(frozen=True)
class ReaderActor:
    actor_type: Literal["member", "api_key"]
    tenant_id: str
    actor_id: str
    resource_connection_ids: tuple[str, ...] | None


def _resolve_reader(
    request: Request,
    m_session: str | None,
    api_key: str | None,
    required_permission: str,
) -> ReaderActor:
    del m_session
    if api_key is not None:
        if any(request.cookies.get(name) for name in _SESSION_COOKIES):
            raise ServiceError(
                AUTH_REQUIRED,
                "API key 请求不能同时携带会话身份",
                status_code=401,
            )
        authenticated = service.authenticate_api_key(
            api_key,
            required_scope=required_permission,
        )
        request.state.api_key_id = authenticated["api_key_id"]
        request.state.api_key_tenant_id = authenticated["tenant_id"]
        return ReaderActor(
            actor_type="api_key",
            tenant_id=authenticated["tenant_id"],
            actor_id=authenticated["api_key_id"],
            resource_connection_ids=authenticated["connection_ids"],
        )

    actor, session_id = _actor(request)
    _require_permission(actor, required_permission)
    member = actor.get("member")
    if not isinstance(member, dict) or not isinstance(member.get("id"), str):
        raise ServiceError(AUTH_REQUIRED, "会话缺少成员身份", status_code=401)
    return ReaderActor(
        actor_type="member",
        tenant_id=_tenant_id(session_id),
        actor_id=member["id"],
        resource_connection_ids=None,
    )


def resolve_connection_reader(
    request: Request,
    m_session: str | None = Security(M_SESSION),
    api_key: str | None = Security(K_API_KEY),
) -> ReaderActor:
    return _resolve_reader(
        request,
        m_session,
        api_key,
        "connections.read",
    )


def resolve_message_reader(
    request: Request,
    m_session: str | None = Security(M_SESSION),
    api_key: str | None = Security(K_API_KEY),
) -> ReaderActor:
    return _resolve_reader(
        request,
        m_session,
        api_key,
        "messages.read",
    )
