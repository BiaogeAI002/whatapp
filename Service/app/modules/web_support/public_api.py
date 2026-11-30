"""F07.01-B 公开访客 6 条端点（Bearer V、无 Cookie、默认关闭 404）。"""

from typing import Any, cast

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.security import HTTPBearer

from app.contracts.schemas import ErrorBody, SingleEnvelope
from app.core.errors import RESOURCE_NOT_FOUND, VALIDATION_FAILED, _envelope
from app.core.request_id import get_request_id
from app.modules.identity.services.common import ServiceError
from app.modules.web_support import public_schemas as sch
from app.modules.web_support import public_service as service

router = APIRouter(tags=["public-web-support"])
_visitor_scheme = HTTPBearer(auto_error=False, scheme_name="V")
# 与全库一致：错误响应必须带 ErrorBody 封套，否则生成的客户端错误类型为空。
# 公开面没有 403（跨 session/不存在/未开启一律同形 404），故错误集只有这五种。
ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorBody},
    404: {"model": ErrorBody},
    409: {"model": ErrorBody},
    422: {"model": ErrorBody},
    429: {
        "model": ErrorBody,
        "headers": {
            "Retry-After": {
                "description": "Seconds to wait before retrying",
                "schema": {"type": "integer"},
            }
        },
    },
}


async def public_guard_middleware(request: Request, call_next):
    """关闭/配置缺失时 /public/* 固定 404，先于 body 读取与校验（零写入）。

    公开面统一带 `Cache-Control: private, no-store`：成功与异常（含开关关闭的
    404、业务错误 401/404/409/422/429）都必须带，避免代理或浏览器缓存访客内容
    与错误体。异常由 ExceptionMiddleware 在 call_next 内处理，因此错误响应也走
    同一出口。
    """

    if not request.url.path.startswith("/public"):
        return await call_next(request)
    settings = service._settings()
    if (
        not settings.web_support_public_enabled
        or not settings.web_support_public_tenant_id
        or not settings.web_support_public_site_slug
    ):
        response = _envelope(request, 404, RESOURCE_NOT_FOUND, "资源不存在")
    else:
        response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    return response


def _enabled() -> Any:
    return service.require_enabled()


def _single(data: dict[str, Any]) -> SingleEnvelope:
    return SingleEnvelope(data=data, trace_id=get_request_id())


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


async def _site_guard(request: Request) -> None:
    """站点判断先于 body 校验：body 先解析成原始 JSON 只比 site_slug。

    依赖在 FastAPI 求解请求体之前执行，因此「site 不等」仍先于字段校验收口为
    同形 404；真正的字段校验交给路由的 body 模型，OpenAPI 才能登记 requestBody。
    """

    settings = service.require_enabled()
    try:
        raw = await request.json()
    except ValueError as exc:
        raise ServiceError(
            VALIDATION_FAILED,
            "请求体必须是 JSON 对象",
            status_code=422,
        ) from exc
    if not isinstance(raw, dict):
        raise ServiceError(VALIDATION_FAILED, "请求体必须是 JSON 对象", status_code=422)
    if raw.get("site_slug") != settings.web_support_public_site_slug:
        raise ServiceError(RESOURCE_NOT_FOUND, "资源不存在", status_code=404)


@router.post(
    "/public/visitor-sessions",
    status_code=201,
    response_model=SingleEnvelope[sch.VisitorSessionView],
    dependencies=[Depends(_site_guard)],
    responses=ERROR_RESPONSES,
)
async def issue_visitor_session(
    body: sch.VisitorSessionCreate,
    request: Request,
    response: Response,
):
    _no_store(response)
    settings = service.require_enabled()
    data = service.issue_session(
        site_slug=body.site_slug,
        tab_id=str(body.tab_id),
        privacy_version=body.privacy_version,
        peer_ip=request.client.host if request.client else "unknown",
        settings=settings,
    )
    return _single(data)


@router.post(
    "/public/visitor-sessions/resume",
    response_model=SingleEnvelope[sch.VisitorSessionView],
    dependencies=[Depends(_enabled), Depends(_visitor_scheme)],
    responses=ERROR_RESPONSES,
)
def resume_visitor_session(request: Request, response: Response):
    _no_store(response)
    return _single(service.resume(request))


@router.post(
    "/public/inquiries",
    status_code=201,
    response_model=SingleEnvelope[sch.VisitorInquiryView],
    dependencies=[Depends(_enabled), Depends(_visitor_scheme)],
    responses=cast(
        dict[int | str, dict[str, Any]],
        {
            200: {"model": SingleEnvelope[sch.VisitorInquiryView]},
            **ERROR_RESPONSES,
        },
    ),
)
def create_public_inquiry(
    body: sch.VisitorMessageCreate,
    request: Request,
    response: Response,
):
    _no_store(response)
    data, created = service.create_inquiry(
        request,
        client_message_id=str(body.client_message_id),
        text=body.text,
    )
    response.status_code = 201 if created else 200
    return _single(data)


@router.get(
    "/public/conversations/{conversation_id}/messages",
    response_model=SingleEnvelope[sch.VisitorTimelineView],
    dependencies=[Depends(_enabled), Depends(_visitor_scheme)],
    responses=ERROR_RESPONSES,
)
def list_public_messages(
    conversation_id: str,
    request: Request,
    response: Response,
    after_seq: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=50),
):
    _no_store(response)
    return _single(
        service.list_messages(
            request,
            conversation_id,
            after_seq=after_seq,
            limit=limit,
        )
    )


@router.post(
    "/public/conversations/{conversation_id}/messages",
    status_code=201,
    response_model=SingleEnvelope[sch.PublicVisitorMessageView],
    dependencies=[Depends(_enabled), Depends(_visitor_scheme)],
    responses=cast(
        dict[int | str, dict[str, Any]],
        {
            200: {"model": SingleEnvelope[sch.PublicVisitorMessageView]},
            **ERROR_RESPONSES,
        },
    ),
)
def post_public_message(
    conversation_id: str,
    body: sch.VisitorMessageCreate,
    request: Request,
    response: Response,
):
    _no_store(response)
    data, created = service.post_message(
        request,
        conversation_id,
        client_message_id=str(body.client_message_id),
        text=body.text,
    )
    response.status_code = 201 if created else 200
    return _single(data)


@router.post(
    "/public/conversations/{conversation_id}/read",
    response_model=SingleEnvelope[sch.VisitorReadView],
    dependencies=[Depends(_enabled), Depends(_visitor_scheme)],
    responses=ERROR_RESPONSES,
)
def mark_public_read(
    conversation_id: str,
    body: sch.VisitorReadRequest,
    request: Request,
    response: Response,
):
    _no_store(response)
    return _single(
        service.mark_read(
            request,
            conversation_id,
            through_seq=body.through_seq,
        )
    )
