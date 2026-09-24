"""应用工厂：注入配置、统一异常封套、request_id 中间件与获批的租户 M 面、平台 P 面路由。"""

import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.contracts.routes import router as contracts_router
from app.contracts.schemas import API_VERSION, ErrorBody
from app.core.config import Settings
from app.core.errors import install_exception_handlers
from app.core.logging import configure_logging
from app.core.request_id import request_id_var, set_request_id
from app.modules.identity.api import org_router as identity_org_router
from app.modules.identity.api import router as identity_router
from app.modules.identity.platform_api import router as platform_router
from app.modules.identity.platform_tenants_api import (
    m_domains_router as identity_m_domains_router,
)
from app.modules.identity.platform_tenants_api import router as platform_tenants_router
from app.modules.identity.support_api import router as support_router


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging()
    app = FastAPI(
        title="WhatsApp Platform API",
        version=API_VERSION,
        responses={422: {"model": ErrorBody}},
    )
    app.state.settings = settings
    install_exception_handlers(app)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        supplied = request.headers.get("X-Request-ID")
        try:
            rid = str(uuid.UUID(supplied)) if supplied else str(uuid.uuid4())
        except ValueError:
            rid = str(uuid.uuid4())
        token = set_request_id(rid)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = rid
            return response
        finally:
            # 请求结束即回滚：request_id 只属于本次请求，不得泄漏给同 context 的后续任务
            request_id_var.reset(token)

    if settings.app_env != "production":
        # 非生产放开本地多端口三端调试；生产 CORS 由部署网关/TLS 决定
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_methods=["*"],
            allow_headers=["*"],
        )

    app.include_router(contracts_router)
    app.include_router(identity_router, prefix="/api/v1")
    # M 面组织域（API02）：与 /auth 同前缀、独立路径组
    app.include_router(identity_org_router, prefix="/api/v1")
    # P 面与 M 面同前缀、独立 Cookie/audience（API01 platform-auth 路由组）
    app.include_router(platform_router, prefix="/api/v1")
    # P 面租户/域名（API02）与 M 面 /domains：同前缀，P 走独立 Cookie 守卫
    app.include_router(platform_tenants_router, prefix="/api/v1")
    app.include_router(identity_m_domains_router, prefix="/api/v1")
    # S 面支持会话（API03）：独立 Cookie 守卫、非业务写例外与白名单读路由同前缀
    app.include_router(support_router, prefix="/api/v1")
    return app
