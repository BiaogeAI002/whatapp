"""工作台与产品目录（F04 API04）：M 会话 + tenant.read 权限门。

dashboard 在 T10 数据模型就绪前显式返回 partial 与 SOURCE_NOT_READY 明细，
零分母/空数据不补零（AC04.01/AC04.03）。products 为固定容量目录，不分页。
"""

from typing import Any, cast

from fastapi import APIRouter, Request

from app.contracts.schemas import SingleEnvelope
from app.core.errors import AUTH_REQUIRED, FORBIDDEN
from app.core.request_id import get_request_id
from app.modules.identity import service as identity_service
from app.modules.identity.api import AUTH_ERROR_RESPONSES, SESSION_COOKIE
from app.modules.identity.services.common import ServiceError
from app.modules.workspace.catalog import PRODUCT_CATALOG
from app.modules.workspace.schemas import DashboardSourceError, DashboardView, ProductCatalogItem

router = APIRouter(tags=["workspace"])


def _actor(request: Request) -> dict[str, object]:
    # 与 identity/api._actor 同口径：M Cookie → 会话视图；restricted 裁剪在视图侧已完成
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise ServiceError(AUTH_REQUIRED, "未认证", status_code=401)
    view = identity_service.session_view(token)
    if view is None:
        raise ServiceError(AUTH_REQUIRED, "会话无效或已过期", status_code=401)
    return view


def _require_tenant_read(view: dict[str, object]) -> None:
    # menu.dashboard 种子绑定 tenant.read；workspace 两个端点同门，权限不足固定 403
    if "tenant.read" not in set(cast(list[str], view.get("permissions", []))):
        raise ServiceError(FORBIDDEN, "权限不足", status_code=403)


@router.get(
    "/dashboard",
    response_model=SingleEnvelope[DashboardView],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
)
def get_dashboard(request: Request) -> SingleEnvelope[DashboardView]:
    _require_tenant_read(_actor(request))
    # T10 前 metrics/recent_conversations/rankings 无数据源：显式 partial，不返回占位 KPI
    data = DashboardView(
        status="partial",
        metrics=None,
        recent_conversations=[],
        rankings=[],
        errors=[
            DashboardSourceError(source="metrics", code="SOURCE_NOT_READY"),
            DashboardSourceError(source="recent_conversations", code="SOURCE_NOT_READY"),
            DashboardSourceError(source="rankings", code="SOURCE_NOT_READY"),
        ],
    )
    return SingleEnvelope(data=data, trace_id=get_request_id())


@router.get(
    "/products",
    response_model=SingleEnvelope[list[ProductCatalogItem]],
    responses=cast(dict[int | str, dict[str, Any]], AUTH_ERROR_RESPONSES),
)
def list_products(request: Request) -> SingleEnvelope[list[ProductCatalogItem]]:
    _require_tenant_read(_actor(request))
    return SingleEnvelope(data=list(PRODUCT_CATALOG), trace_id=get_request_id())
