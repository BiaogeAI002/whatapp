"""应用工厂：注入配置、统一异常封套、request_id 中间件与 CORS。业务路由仅契约面。"""

import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.contracts.routes import router as contracts_router
from app.contracts.schemas import API_VERSION, ErrorEnvelope
from app.core.config import Settings
from app.core.errors import install_exception_handlers
from app.core.logging import configure_logging
from app.core.request_id import request_id_var, set_request_id


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging()
    app = FastAPI(
        title="WhatsApp Platform API",
        version=API_VERSION,
        responses={422: {"model": ErrorEnvelope}},
    )
    install_exception_handlers(app)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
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
    return app
